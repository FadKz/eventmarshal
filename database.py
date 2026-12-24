"""Database selection and a small DB-API compatibility layer for EventMarshal.

SQLite remains the zero-configuration default. PostgreSQL and Supabase share
the same PostgreSQL driver; Supabase is a deployment/provider choice rather
than a separate SQL dialect.
"""

from __future__ import annotations

from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
import base64
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time
from typing import Iterable, Mapping, MutableMapping, Sequence
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


@dataclass(frozen=True)
class BackendConfig:
    name: str
    url: str | None = None
    schema_prefix: str = "eventmarshal"

    @property
    def server(self) -> bool:
        return self.name in {"postgres", "supabase"}


def resolve_backend(environment: Mapping[str, str] | None = None) -> BackendConfig:
    values = os.environ if environment is None else environment
    name = str(values.get("EVENTMARSHAL_DB_BACKEND", "sqlite") or "sqlite").strip().lower()
    if name not in {"sqlite", "postgres", "supabase"}:
        raise ValueError("EVENTMARSHAL_DB_BACKEND must be sqlite, postgres or supabase.")
    prefix = str(values.get("EVENTMARSHAL_DB_SCHEMA_PREFIX", "eventmarshal") or "eventmarshal").strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", prefix):
        raise ValueError("EVENTMARSHAL_DB_SCHEMA_PREFIX must be a safe lowercase SQL identifier.")
    url = str(values.get("EVENTMARSHAL_DATABASE_URL") or values.get("POSTGRES_URL") or values.get("DATABASE_URL") or "").strip() or None
    if name == "sqlite":
        return BackendConfig(name=name, schema_prefix=prefix)
    if not url or not re.match(r"^postgres(?:ql)?://", url, re.I):
        raise ValueError("PostgreSQL and Supabase backends require a postgresql:// EVENTMARSHAL_DATABASE_URL, POSTGRES_URL or DATABASE_URL.")
    return BackendConfig(name=name, url=url, schema_prefix=prefix)


def postgres_client_url(url: str, schema: str) -> str:
    """Prepare a managed-provider URL for a schema-scoped libpq client.

    Vercel's Supabase Marketplace appends ``supa`` to identify the selected
    pooler.  The parameter belongs to the integration, not PostgreSQL, and
    psycopg correctly rejects it as an unknown libpq option.  The startup
    ``options`` value is required because transaction poolers do not preserve
    a session-level ``SET search_path`` between transactions.
    """
    parts = urlsplit(url)
    query_values = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True) if key not in {"supa", "options"}]
    query_values.append(("options", f"-csearch_path={schema}"))
    query = urlencode(query_values)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


def schema_for_path(path: str | os.PathLike[str], prefix: str) -> str:
    parts = {part.lower() for part in Path(path).parts}
    return prefix + ("_rehearsal" if "rehearsal" in parts else "_live")


def _replace_placeholders(statement: str) -> str:
    output: list[str] = []
    quote: str | None = None
    index = 0
    while index < len(statement):
        char = statement[index]
        if quote:
            output.append("%%" if char == "%" else char)
            if char == quote:
                if index + 1 < len(statement) and statement[index + 1] == quote:
                    output.append(statement[index + 1])
                    index += 1
                else:
                    quote = None
        elif char in {"'", '"'}:
            quote = char
            output.append(char)
        elif char == "?":
            output.append("%s")
        elif char == ":" and index + 1 < len(statement) and re.match(r"[A-Za-z_]", statement[index + 1]):
            match = re.match(r"[A-Za-z_][A-Za-z0-9_]*", statement[index + 1:])
            assert match is not None
            output.append("%(" + match.group(0) + ")s")
            index += len(match.group(0))
        else:
            output.append(char)
        index += 1
    return "".join(output)


def postgres_sql(statement: str) -> str:
    sql = statement.strip().rstrip(";")
    if re.fullmatch(r"BEGIN\s+IMMEDIATE", sql, re.I):
        return "BEGIN"
    sql = re.sub(r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b", "BIGSERIAL PRIMARY KEY", sql, flags=re.I)
    sql = re.sub(r"\bBLOB\b", "BYTEA", sql, flags=re.I)
    if re.match(r"\s*(?:CREATE\s+(?:(?:GLOBAL|LOCAL)\s+)?(?:TEMP(?:ORARY)?\s+|UNLOGGED\s+)?|ALTER\s+)TABLE\b", sql, re.I):
        # SQLite REAL is an 8-byte float; PostgreSQL REAL has 4 bytes and rounds
        # epoch timestamps to 128-second steps. Quoted text and names are kept.
        pieces = re.split(r"('(?:[^']|'')*'|\"(?:[^\"]|\"\")*\")", sql)
        sql = "".join(piece if index % 2 else re.sub(r"\bREAL\b", "DOUBLE PRECISION", piece, flags=re.I)
                      for index, piece in enumerate(pieces))
    ignored = re.match(r"^(\s*)INSERT\s+OR\s+IGNORE\s+INTO\s+", sql, re.I)
    if ignored:
        sql = re.sub(r"^(\s*)INSERT\s+OR\s+IGNORE\s+INTO\s+", r"\1INSERT INTO ", sql, count=1, flags=re.I)
        sql += " ON CONFLICT DO NOTHING"
    return _replace_placeholders(sql)


class Row:
    """Mapping/sequence row compatible with the sqlite3.Row uses in EventMarshal."""

    def __init__(self, columns: Sequence[str], values: Sequence[object]):
        self._columns = tuple(columns)
        self._values = tuple(values)
        self._mapping = dict(zip(self._columns, self._values))

    def __getitem__(self, key):
        return self._values[key] if isinstance(key, int) else self._mapping[key]

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)

    def keys(self):
        return self._columns


# ── Reads shared within one GET request ──
#
# One screen asks for the same few rows many times: the event record, the roster,
# the signed-in account. On a server database each ask is a network round trip, so
# a GET request keeps the rows it has already read. The rules keep this safe:
#
# - Only the statements below are kept. A GET that changes one of these rows and
#   writes it back must call forget_reads() first (final_event.get does), so an
#   older copy cannot overwrite somebody's change. Quiz state is never kept.
# - Rows live for one request on one thread and are never shared with another.
# - Any write or transaction by the request drops every kept row, and nothing is
#   kept or answered from memory while its transaction is open.
# - POST requests never use it.
_READS = threading.local()

# Small settings read by almost every screen, fetched together in one statement.
_SETTING_KEYS = ('event_configuration', 'event_record', 'mode', 'clock', 'final', 'reveal', 'program',
                 'public', 'calib', 'attendees', 'event_logo')
_SETTING_FILTER = "k IN (%s) OR k LIKE 'sclock:%%'" % ",".join("'%s'" % key for key in _SETTING_KEYS)


def _shared_setting(key) -> bool:
    return key in _SETTING_KEYS or str(key).startswith('sclock:')


@dataclass(frozen=True)
class _Bulk:
    """Every row a lookup could ask for. The last ``keys`` columns hold the lookup's parameters."""
    statement: str
    keys: int
    accepts: object = None      # only these keys are covered by the statement
    first: bool = False         # load everything on the first lookup, not the second


_SHARED_READS: dict[str, _Bulk | None] = {
    "SELECT v FROM kv WHERE k=?":
        _Bulk("SELECT v,k FROM kv WHERE " + _SETTING_FILTER, 1, _shared_setting, True),
    "SELECT * FROM roster WHERE pair=?": _Bulk("SELECT r.*,r.pair FROM roster r", 1),
    "SELECT * FROM roster_members WHERE pair=?": _Bulk("SELECT r.*,r.pair FROM roster_members r", 1),
    "SELECT pair,station,round_no AS round,scenario FROM team_assignments WHERE pair=?":
        _Bulk("SELECT pair,station,round_no AS round,scenario,pair FROM team_assignments", 1),
    "SELECT pair FROM team_assignments WHERE round_no=? AND station=? ORDER BY pair":
        _Bulk("SELECT pair,round_no,station FROM team_assignments ORDER BY pair", 2),
    "SELECT * FROM access_credentials WHERE role='participant' AND active=1 AND pair=? AND member=? AND dataset=?":
        _Bulk("SELECT c.*,c.pair,c.member,c.dataset FROM access_credentials c WHERE role='participant' AND active=1", 3),
    "SELECT id,revision,active FROM person_accounts WHERE id=?":
        _Bulk("SELECT id,revision,active,id FROM person_accounts", 1),
    "SELECT * FROM role_sessions WHERE digest=?": None,
    "SELECT * FROM access_credentials WHERE id=? AND active=1": None,
    "SELECT 1 FROM person_accounts WHERE id=?": None,
    "SELECT * FROM person_accounts WHERE id=? AND active=1": None,
    "SELECT * FROM account_grants WHERE account_id=? AND dataset IN ('global',?)": None,
    "SELECT * FROM sheets WHERE kind=? AND voided=0 ORDER BY id": None,
    "SELECT md5(v) FROM kv WHERE k='content_current'": None,
}


@contextmanager
def request_reads():
    """Keep repeated reads for the length of one GET request on this thread."""
    _READS.rows, _READS.paused = {}, 0
    try:
        yield
    finally:
        _READS.rows = None


def forget_reads() -> None:
    """The next read of this request goes to the database."""
    if getattr(_READS, 'rows', None) is not None:
        _READS.rows = {}


def first_use(name: str) -> bool:
    """True for work to do once per kept read, and always when rows are not kept."""
    rows = getattr(_READS, 'rows', None)
    if rows is None or getattr(_READS, 'paused', 0):
        return True
    if name in rows:
        return False
    rows[name] = True
    return True


def _pause_reads() -> None:
    forget_reads()
    _READS.paused = getattr(_READS, 'paused', 0) + 1


def _resume_reads() -> None:
    forget_reads()
    _READS.paused = max(0, getattr(_READS, 'paused', 0) - 1)


class PostgresCursor:
    def __init__(self, cursor, prefetched: Sequence[object] | None = None, lastrowid=None):
        self._cursor = cursor
        self._prefetched = prefetched
        self.lastrowid = lastrowid

    @property
    def rowcount(self):
        return self._cursor.rowcount

    def _row(self, values):
        if values is None:
            return None
        columns = [column.name for column in (self._cursor.description or ())]
        return Row(columns, values)

    def fetchone(self):
        if self._prefetched is not None:
            values, self._prefetched = self._prefetched, None
            return self._row(values)
        return self._row(self._cursor.fetchone())

    def fetchall(self):
        values = []
        if self._prefetched is not None:
            values.append(self._prefetched)
            self._prefetched = None
        values.extend(self._cursor.fetchall())
        return [self._row(row) for row in values]

    def __iter__(self):
        while True:
            row = self.fetchone()
            if row is None:
                return
            yield row


class PostgresConnection:
    backend = "postgres"

    def __init__(self, connection, schema: str, provider: str):
        self._connection = connection
        self.schema = schema
        self.provider = provider
        self._lock = threading.RLock()
        self._manual_transaction = False
        self._context_depth = 0
        self._path_set = False

    def _run(self, cursor, sql: str, values):
        """Send one statement in a single round trip, always inside this schema.

        A transaction pooler may hand every transaction to another server
        session, so the schema is selected once per transaction. It travels in
        the same message as the statement: PostgreSQL runs both in one implicit
        transaction when none is open, so a lone statement needs no separate
        BEGIN, SET and COMMIT messages (each costs a network round trip).
        Parameters are quoted by psycopg's client-side cursor, because the
        extended protocol cannot carry two statements.
        """
        from psycopg.pq import TransactionStatus
        in_transaction = self._connection.info.transaction_status == TransactionStatus.INTRANS
        if in_transaction and self._path_set:
            cursor.execute(sql, values)
            return
        cursor.execute('SET LOCAL search_path TO "' + self.schema + '"; ' + sql, values)
        while cursor.nextset():
            pass
        self._path_set = in_transaction

    def _begin(self):
        self._path_set = False
        self._connection.execute("BEGIN")

    def execute(self, statement: str, parameters: Sequence[object] = ()):
        rows = getattr(_READS, 'rows', None)
        if rows is not None:
            if not getattr(_READS, 'paused', 0) and statement in _SHARED_READS and not isinstance(parameters, Mapping):
                kept = self._shared_read(rows, statement, tuple(parameters))
                if kept is not None:
                    return MemoryCursor(kept)
            elif not re.match(r"\s*SELECT\b", statement, re.I):
                forget_reads()
        return self._execute(statement, parameters)

    def _shared_read(self, rows: dict, statement: str, values: tuple):
        """Rows for a lookup in _SHARED_READS, or None when it must be asked as written."""
        bulk = _SHARED_READS[statement]
        if bulk and bulk.accepts and not (len(values) == 1 and bulk.accepts(values[0])):
            return None
        everything = rows.get((id(self), statement))
        if everything is not None:
            return everything.get(values, ())
        key = (id(self), statement, values)
        if key in rows:
            return rows[key]
        seen = (id(self), statement, 'seen')
        if bulk and (bulk.first or seen in rows):
            everything = self._by_key(bulk, self._execute(bulk.statement).fetchall())
            rows[(id(self), statement)] = everything
            return everything.get(values, ())
        rows[seen] = True
        rows[key] = self._execute(statement, values).fetchall()
        return rows[key]

    def prefetch(self, lookups) -> None:
        """Keep the rows of several _SHARED_READS lookups, all read in one round trip.

        Each lookup is ``(statement, parameters, sql, sql_parameters)``: ``sql`` finds the
        rows and ``parameters`` is what the application will ask with, or a function
        that takes the row lists read so far and returns it (None to keep nothing).
        ``parameters`` of ``...`` keeps every row of the statement's bulk form.
        """
        rows = getattr(_READS, 'rows', None)
        if rows is None or getattr(_READS, 'paused', 0):
            return
        text, values = [], []
        for statement, _, sql, sql_parameters in lookups:
            text.append(postgres_sql(sql or _SHARED_READS[statement].statement))
            values.extend(sql_parameters)
        found = []
        with self._lock:
            cursor = self._connection.cursor()
            cursor.execute('SET LOCAL search_path TO "' + self.schema + '"; ' + "; ".join(text), tuple(values))
            while cursor.nextset():
                columns = tuple(column.name for column in cursor.description)
                found.append([Row(columns, row) for row in cursor.fetchall()])
        for (statement, parameters, _, _), result in zip(lookups, found):
            if parameters is ...:
                rows[(id(self), statement)] = self._by_key(_SHARED_READS[statement], result)
                continue
            asked = parameters(found) if callable(parameters) else parameters
            if asked is not None:
                rows[(id(self), statement, tuple(asked))] = result

    @staticmethod
    def _by_key(bulk: _Bulk, found) -> dict:
        everything: dict = {}
        for row in found:
            data = tuple(row)
            everything.setdefault(data[-bulk.keys:], []).append(Row(row.keys()[:-bulk.keys], data[:-bulk.keys]))
        return everything

    def _execute(self, statement: str, parameters: Sequence[object] = ()):
        pragma = re.fullmatch(r"\s*PRAGMA\s+table_info\(([^)]+)\)\s*;?", statement, re.I)
        if pragma:
            table = pragma.group(1).strip().strip('"')
            statement = "SELECT column_name AS name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name=%s ORDER BY ordinal_position"
            parameters = (table,)
        elif re.fullmatch(r"\s*PRAGMA\s+journal_mode\s*=\s*WAL\s*;?", statement, re.I):
            return MemoryCursor([Row(("journal_mode",), ("wal",))])
        elif re.fullmatch(r"\s*PRAGMA\s+quick_check\s*;?", statement, re.I):
            return MemoryCursor([Row(("quick_check",), ("ok",))])

        sql = postgres_sql(statement)
        with self._lock:
            if sql == "BEGIN":
                from psycopg.pq import TransactionStatus
                if self._connection.info.transaction_status != TransactionStatus.IDLE:
                    return MemoryCursor([])
                self.begin()
                return MemoryCursor([])
            returning = bool(re.match(r"^\s*INSERT\s+INTO\s+sheets\b", sql, re.I)) and " returning " not in sql.lower()
            if returning:
                sql += " RETURNING id"
            cursor = self._connection.cursor()
            values = parameters if isinstance(parameters, Mapping) else tuple(parameters)
            standalone = self._context_depth == 0 and not self._manual_transaction
            self._run(cursor, sql, values)
            if standalone:
                columns = tuple(column.name for column in (cursor.description or ()))
                rows = [Row(columns, row) for row in cursor.fetchall()] if columns else []
                return MemoryCursor(rows, rowcount=cursor.rowcount, lastrowid=rows[0][0] if returning and rows else None)
            if returning:
                values = cursor.fetchone()
                return PostgresCursor(cursor, lastrowid=values[0] if values else None)
            return PostgresCursor(cursor)

    def executemany(self, statement: str, rows: Iterable[Sequence[object]]):
        sql = postgres_sql(statement)
        forget_reads()          # executemany only ever writes
        with self._lock:
            cursor = self._connection.cursor()
            standalone = self._context_depth == 0 and not self._manual_transaction
            if standalone:
                self._begin()
            try:
                cursor.execute('SET LOCAL search_path TO "' + self.schema + '"')
                cursor.executemany(sql, list(rows))
                rowcount = cursor.rowcount
                if standalone:
                    self._connection.commit()
                    return MemoryCursor([], rowcount=rowcount)
                return PostgresCursor(cursor)
            except BaseException:
                if standalone:
                    self._connection.rollback()
                raise

    def executescript(self, script: str):
        cursor = None
        for statement in (part.strip() for part in script.split(";")):
            if statement:
                cursor = self.execute(statement)
        return cursor or MemoryCursor([])

    def commit(self):
        with self._lock:
            if self._context_depth:
                return
            self._connection.commit()
            if self._manual_transaction:
                self._manual_transaction = False
                _resume_reads()
                self._lock.release()

    def rollback(self):
        with self._lock:
            self._connection.rollback()
            if self._manual_transaction:
                self._manual_transaction = False
                _resume_reads()
                self._lock.release()

    def close(self):
        with self._lock:
            self._connection.close()

    def __enter__(self):
        self._lock.acquire()
        try:
            if self._context_depth == 0:
                self._begin()
        except BaseException:
            self._lock.release()
            raise
        self._context_depth += 1
        _pause_reads()
        return self

    def __exit__(self, kind, value, traceback):
        self._context_depth -= 1
        _resume_reads()
        try:
            if self._context_depth == 0:
                if kind is None:
                    self._connection.commit()
                else:
                    self._connection.rollback()
        finally:
            # A lost server must not leave the connection locked for every other thread.
            self._lock.release()
        return False

    def begin(self):
        self._lock.acquire()
        try:
            if self._context_depth or self._manual_transaction:
                # This thread already owns the open block or transaction. It holds
                # the lock and will release it once, so do not acquire it again.
                self._lock.release()
                return
            from psycopg.pq import TransactionStatus
            if self._connection.info.transaction_status == TransactionStatus.IDLE:
                self._begin()
            self._manual_transaction = True
            _pause_reads()
        except BaseException:
            self._lock.release()
            raise


class MemoryCursor:
    def __init__(self, rows: Sequence[Row], rowcount: int | None = None, lastrowid=None):
        self._rows = list(rows)
        self.rowcount = len(self._rows) if rowcount is None else rowcount
        self.lastrowid = lastrowid

    def fetchone(self):
        return self._rows.pop(0) if self._rows else None

    def fetchall(self):
        rows, self._rows = self._rows, []
        return rows

    def __iter__(self):
        return iter(self.fetchall())


def connect(path: str | os.PathLike[str], config: BackendConfig | None = None):
    selected = config or resolve_backend()
    if not selected.server:
        connection = sqlite3.connect(path, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        return connection

    try:
        import psycopg
        from psycopg import sql
    except ImportError as error:
        raise RuntimeError("Install psycopg[binary] to use PostgreSQL or Supabase.") from error

    schema = schema_for_path(path, selected.schema_prefix)
    raw = psycopg.connect(postgres_client_url(selected.url, schema), prepare_threshold=None, connect_timeout=10, autocommit=True,
                          cursor_factory=psycopg.ClientCursor)
    with raw.transaction(), raw.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("eventmarshal:schema:" + schema,))
        try:
            cursor.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
        except BaseException:
            raw.close()
            raise
    return PostgresConnection(raw, schema, selected.name)


def is_server(connection) -> bool:
    return isinstance(connection, PostgresConnection)


def table_exists(connection, name: str) -> bool:
    if is_server(connection):
        return bool(connection.execute(
            "SELECT 1 FROM information_schema.tables WHERE table_schema=current_schema() AND table_name=?",
            (name,),
        ).fetchone())
    return bool(connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def list_tables(connection) -> set[str]:
    if is_server(connection):
        return {row[0] for row in connection.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema=current_schema() AND table_type='BASE TABLE'"
        )}
    return {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def clear_schema(connection) -> None:
    """Remove all server-workspace records inside the caller's transaction."""
    if not is_server(connection):
        raise ValueError("clear_schema is only available for server databases.")
    tables = sorted(list_tables(connection))
    if not tables:
        return
    quoted = ",".join('"' + name.replace('"', '""') + '"' for name in tables)
    connection.execute("TRUNCATE " + quoted + " RESTART IDENTITY CASCADE")


@contextmanager
def migration_lock(connection):
    if not is_server(connection):
        with nullcontext():
            yield
        return
    with connection:
        connection.execute("SELECT pg_advisory_xact_lock(hashtext(?))", ("eventmarshal:migrate:" + connection.schema,))
        yield


@contextmanager
def named_lock(connection, name: str):
    """Serialize a short cross-process operation on server databases."""
    if not is_server(connection):
        with nullcontext():
            yield
        return
    lock_name = f"eventmarshal:{connection.schema}:{name}"
    with connection:
        connection.execute("SELECT pg_advisory_xact_lock(hashtext(?))", (lock_name,))
        yield


def widen_real_columns(connection, lock_timeout_ms: int = 2000) -> int:
    """Give timestamp columns created by releases up to 1.2.0 full precision.

    Those releases created PostgreSQL REAL (4-byte) columns. Each table is
    converted in its own short transaction, so the conversion never holds two
    table locks at once, and it waits at most ``lock_timeout_ms`` for a table
    that requests are using. A table that cannot be converted now is left for
    the next start, and the whole pass gives up after three such waits' worth
    of time, so busy tables cannot hold start-up back. Only a lost connection
    is raised. Returns the number of columns converted. Stored values keep the
    precision they were written with.
    """
    if not is_server(connection):
        return 0
    import psycopg

    tables: dict[str, list[str]] = {}
    for table, column in connection.execute(
        "SELECT c.relname, a.attname FROM pg_attribute a "
        "JOIN pg_class c ON c.oid=a.attrelid "
        "JOIN pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname=current_schema() AND c.relkind='r' AND a.attnum>0 AND NOT a.attisdropped "
        "AND a.atttypid=CAST('float4' AS regtype) ORDER BY c.relname, a.attnum"
    ).fetchall():
        tables.setdefault(table, []).append(column)
    converted = 0
    deadline = time.monotonic() + 3 * int(lock_timeout_ms) / 1000
    for table, columns in tables.items():
        if time.monotonic() > deadline:
            print("Startup timestamp-conversion postponed: time budget spent", file=sys.stderr)
            break
        changes = ", ".join('ALTER COLUMN "%s" TYPE DOUBLE PRECISION' % column.replace('"', '""') for column in columns)
        try:
            with connection:
                # Bound every wait in this transaction, including the wait for another instance.
                connection.execute("SET LOCAL lock_timeout = '%dms'" % int(lock_timeout_ms))
                connection.execute("SELECT pg_advisory_xact_lock(hashtext(?))", ("eventmarshal:migrate:" + connection.schema,))
                connection.execute('ALTER TABLE "%s" %s' % (table.replace('"', '""'), changes))
        except psycopg.Error as error:
            print("Startup timestamp-conversion postponed for %s: %s" % (table, type(error).__name__), file=sys.stderr)
            if connection._connection.closed:
                raise
            continue
        converted += len(columns)
    return converted


def begin_immediate(connection) -> None:
    if is_server(connection):
        connection.begin()
    else:
        connection.execute("BEGIN IMMEDIATE")


def integrity_errors():
    errors: tuple[type[BaseException], ...] = (sqlite3.IntegrityError,)
    try:
        import psycopg
        errors += (psycopg.IntegrityError,)
    except ImportError:
        pass
    return errors


def export_snapshot(connection, target: Path) -> None:
    """Write a verified, provider-neutral private backup for operator recovery."""
    payload = {"backend": getattr(connection, "provider", "sqlite"), "schema": getattr(connection, "schema", None), "tables": {}}
    for table in sorted(list_tables(connection)):
        rows = []
        safe = table.replace('"', '""')
        for row in connection.execute(f'SELECT * FROM "{safe}"'):
            values = {}
            for key in row.keys():
                value = row[key]
                values[key] = {"base64": base64.b64encode(value).decode()} if isinstance(value, bytes) else value
            rows.append(values)
        payload["tables"][table] = rows
    target.write_text(json.dumps(payload, sort_keys=True, separators=(",", ":")), encoding="utf-8")
