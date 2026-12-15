#!/usr/bin/env python3
"""Start RoomMarshal in a Vercel container without persisting secrets.

ROOMMARSHAL_VERCEL_MODE selects what the container runs:

- ``demo`` (default): the public synthetic demonstration. Always Rehearsal,
  role-named passwords, mail and single sign-on off. See docs/VERCEL-DEMO.md.
- ``event``: a real event. Needs its own https:// domain and a PostgreSQL or
  Supabase database, keeps Live mode across cold starts, and passes mail and
  single sign-on secrets through. See docs/VERCEL-EVENT.md.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from typing import MutableMapping


SECRET_NAMES = (
    "ROOMMARSHAL_PASSWORD",
    "ROOMMARSHAL_GUEST_PASSWORD",
    "ROOMMARSHAL_VIEW_KEY",
    "ROOMMARSHAL_SESSION_SECRET",
)

# Secret files a real event may use. Each one is projected only when it is set.
OPTIONAL_EVENT_SECRETS = (
    "ROOMMARSHAL_SMTP_PASSWORD",
    "ROOMMARSHAL_OIDC_GOOGLE_CLIENT_SECRET",
    "ROOMMARSHAL_OIDC_ENTRA_CLIENT_SECRET",
    "ROOMMARSHAL_OIDC_AUTHENTIK_CLIENT_SECRET",
)

# Demo-only switches that must never reach a real event.
DEMO_ONLY = ("ROOMMARSHAL_DEMO_ROLE_PASSWORDS", "ROOMMARSHAL_STABLE_DEMO_CONTEXT")

# Settings that only make sense for a real event. The demo refuses to start with
# them, so a real event that forgot ROOMMARSHAL_VERCEL_MODE=event never runs as a demo.
EVENT_ONLY = ("ROOMMARSHAL_ADMIN_EMAIL", "ROOMMARSHAL_ADMIN_RECOVERY")

# Values the application never reads from its environment. Vercel integrations
# (Supabase) and unused optional features may still inject them.
NEVER_IN_ENVIRONMENT = (
    "ROOMMARSHAL_AI_API_KEY",
    "ROOMMARSHAL_WEB_PUSH_VAPID_PRIVATE_KEY",
    "ROOMMARSHAL_ASSISTANT_CALLER_TOKEN",
    "SUPABASE_SERVICE_ROLE_KEY",
    "SUPABASE_SECRET_KEY",
    "SUPABASE_JWT_SECRET",
    "POSTGRES_PASSWORD",
    "POSTGRES_PRISMA_URL",
    "POSTGRES_URL_NON_POOLING",
)

MODES = ("demo", "event")


def _https(value: str) -> str:
    value = value.strip()
    return value if value.startswith("https://") else "https://" + value.removeprefix("http://")


def public_url(environment: MutableMapping[str, str], mode: str) -> str:
    """The address passkeys and sign-in links are bound to.

    Previews always use their own deployment address. Production uses the
    explicit ROOMMARSHAL_PUBLIC_URL, then Vercel's stable production domain. The
    per-deployment VERCEL_URL changes on every deploy, so production never uses
    it while a stable name is available.
    """
    explicit = (environment.get("ROOMMARSHAL_PUBLIC_URL") or "").strip()
    if mode == "event":
        parts = urlsplit(explicit)
        if (parts.scheme != "https" or not parts.hostname or parts.path not in ("", "/")
                or parts.query or parts.fragment):
            raise RuntimeError(
                "Event mode needs ROOMMARSHAL_PUBLIC_URL set to the event's own https:// domain with no path "
                "(for example https://event.example.org). Passkeys and sign-in links are tied to it.")
        return explicit.rstrip("/")
    if environment.get("VERCEL_ENV") == "preview":
        host = environment.get("VERCEL_URL") or environment.get("VERCEL_BRANCH_URL")
    else:
        host = explicit or environment.get("VERCEL_PROJECT_PRODUCTION_URL") or environment.get("VERCEL_URL")
    return _https(host).rstrip("/") if host else ""


def _check_demo(environment: MutableMapping[str, str]) -> None:
    present = [name for name in EVENT_ONLY if (environment.get(name) or "").strip()]
    present += sorted(name for name, value in environment.items() if name.startswith("ROOMMARSHAL_OIDC_") and value)
    if environment.get("ROOMMARSHAL_SMTP_ENABLED") == "1":
        present.append("ROOMMARSHAL_SMTP_ENABLED")
    if present:
        raise RuntimeError(
            "This looks like a real event (%s is set) but ROOMMARSHAL_VERCEL_MODE is not event. "
            "Set ROOMMARSHAL_VERCEL_MODE=event (docs/VERCEL-EVENT.md); the demo never uses these settings."
            % ", ".join(present))


def _check_event(environment: MutableMapping[str, str]) -> None:
    if not (environment.get("ROOMMARSHAL_ADMIN_EMAIL") or "").strip():
        raise RuntimeError(
            "Event mode needs ROOMMARSHAL_ADMIN_EMAIL, the first Admin's address. "
            "It issues the setup link and retires the owner password once an Admin has a passkey.")
    if environment.get("VERCEL_ENV") == "preview":
        raise RuntimeError(
            "Event mode runs on Production only. Turn off Preview deployments for this project "
            "or leave ROOMMARSHAL_VERCEL_MODE unset on Preview.")
    backend = (environment.get("ROOMMARSHAL_DB_BACKEND") or "sqlite").strip().lower()
    if backend not in ("postgres", "supabase"):
        raise RuntimeError(
            "Event mode needs ROOMMARSHAL_DB_BACKEND=postgres or supabase. "
            "Vercel containers lose local files, so SQLite would lose the event.")
    if environment.get("ROOMMARSHAL_SMTP_ENABLED") == "1":
        transport = (environment.get("ROOMMARSHAL_SMTP_TRANSPORT") or "relay").strip().lower()
        if transport != "smtp":
            raise RuntimeError(
                "On Vercel, mail needs ROOMMARSHAL_SMTP_TRANSPORT=smtp; the relay sidecar is not available.")


def prepare(environment: MutableMapping[str, str], scratch: Path = Path("/tmp/roommarshal")) -> list[str]:
    mode = (environment.pop("ROOMMARSHAL_VERCEL_MODE", "") or "demo").strip().lower()
    if mode not in MODES:
        raise RuntimeError("ROOMMARSHAL_VERCEL_MODE must be demo or event.")

    missing = [name for name in SECRET_NAMES if not environment.get(name)]
    if missing:
        raise RuntimeError("Missing required Vercel %s secret(s): %s" % (mode, ", ".join(missing)))

    if mode == "event":
        _check_event(environment)
    else:
        _check_demo(environment)
    if mode == "demo" and environment.get('VERCEL_ENV') == 'preview':
        commit = environment.get('VERCEL_GIT_COMMIT_SHA', '')
        if not re.fullmatch(r'[0-9a-fA-F]{40}', commit):
            raise RuntimeError('Preview requires a full VERCEL_GIT_COMMIT_SHA for database isolation.')
        environment['ROOMMARSHAL_DB_SCHEMA_PREFIX'] = 'roommarshal_preview_' + commit[:24].lower()

    address = public_url(environment, mode)

    root = Path(__file__).resolve().parents[1]
    secret_dir = scratch / "secrets"
    data_dir = scratch / "data"
    secret_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    data_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    secret_dir.chmod(0o700)
    data_dir.chmod(0o700)

    projected = SECRET_NAMES + (OPTIONAL_EVENT_SECRETS if mode == "event" else ())
    for name in NEVER_IN_ENVIRONMENT + (() if mode == "event" else OPTIONAL_EVENT_SECRETS):
        environment.pop(name, None)
    for name in projected:
        value = environment.pop(name, "")
        if not value:
            continue
        path = secret_dir / name
        path.write_text(value, encoding="utf-8")
        path.chmod(0o600)

    environment.update(
        ROOMMARSHAL_HOSTED="1",
        # Sidecars and long-running background work are not available on Vercel.
        ROOMMARSHAL_GATEWAY_ENABLED="0",
        ROOMMARSHAL_ASSISTANT_ENABLED="0",
        ROOMMARSHAL_PUSH_ENABLED="0",
        # Vercel overwrites X-Forwarded-For with the visitor's address.
        ROOMMARSHAL_CLIENT_IP_HEADER="X-Forwarded-For",
        ROOMMARSHAL_DATA=str(data_dir),
        ROOMMARSHAL_SECRETS_DIR=str(secret_dir),
        ROOMMARSHAL_PORT=environment.get("PORT", "8080"),
        ROOMMARSHAL_SERVER_SOURCE=str(root / "server.py"),
        TZ="UTC",
    )
    if address:
        environment["ROOMMARSHAL_PUBLIC_URL"] = address
    command = [sys.executable, str(root / "database_guard.py")]

    if mode == "demo":
        environment.update(
            ROOMMARSHAL_SMTP_ENABLED="0",
            ROOMMARSHAL_DEMO_ROLE_PASSWORDS="1",
            ROOMMARSHAL_STABLE_DEMO_CONTEXT="1",
        )
        return command + ["--rehearsal"]

    for name in DEMO_ONLY:
        environment.pop(name, None)
    # No --rehearsal: every cold start would otherwise switch a Live event back to Rehearsal.
    return command


def main() -> None:
    scratch = Path(os.environ.pop("ROOMMARSHAL_DEMO_SCRATCH", "/tmp/roommarshal"))
    command = prepare(os.environ, scratch)
    os.execv(command[0], command)


if __name__ == "__main__":
    main()
