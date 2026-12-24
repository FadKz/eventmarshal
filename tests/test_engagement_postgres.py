"""Cross-connection engagement command serialization; disposable database only."""
from concurrent.futures import ThreadPoolExecutor
import os
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

import engagement_catalog as catalog
import server


@unittest.skipUnless(os.environ.get('EVENTMARSHAL_TEST_DATABASE_URL'), 'Disposable PostgreSQL URL required')
class PostgresRequestReads(unittest.TestCase):
    """One GET request keeps rows; the next one always sees what others changed."""

    def setUp(self):
        import database
        self.database = database
        with patch.dict(os.environ, {'EVENTMARSHAL_DB_BACKEND': 'postgres',
                                     'EVENTMARSHAL_DATABASE_URL': os.environ['EVENTMARSHAL_TEST_DATABASE_URL'],
                                     'EVENTMARSHAL_DB_SCHEMA_PREFIX': 'readtest_' + uuid4().hex[:12]}):
            self.db, self.other = [server.open_db('/tmp/engagement-test/judging.db') for _ in range(2)]
        self.addCleanup(self.db.close)
        self.addCleanup(self.other.close)

    def test_values_survive_client_side_quoting(self):
        text = "O'Brien \\ 100% ? :name %s \u00e9\n; DROP TABLE kv; --"
        self.db.execute('INSERT INTO kv(k,v) VALUES(?,?)', (text, text))
        self.assertEqual(self.db.execute('SELECT v FROM kv WHERE k=?', (text,)).fetchone()[0], text)
        self.db.executemany('INSERT INTO audit(ts,actor,detail) VALUES(?,?,?)', [(1766565591.123456, 'a', None), (-2.5, 'b', text)])
        rows = self.db.execute('SELECT ts,detail FROM audit WHERE actor IN (?,?) ORDER BY id', ('a', 'b')).fetchall()
        self.assertEqual([tuple(row) for row in rows], [(1766565591.123456, None), (-2.5, text)])
        self.assertEqual(self.db.execute('INSERT INTO sheets(kind,ai) VALUES(?,?)', ('round', -1)).lastrowid, 1)

    def test_a_failed_statement_changes_nothing_and_leaves_the_connection_usable(self):
        self.db.execute("INSERT INTO kv(k,v) VALUES('mode','1')")
        with self.assertRaises(self.database.integrity_errors()):
            self.db.execute("INSERT INTO kv(k,v) VALUES('mode','2')")
        self.assertEqual(self.db.execute("SELECT v FROM kv WHERE k='mode'").fetchone()[0], '1')

    def test_content_edits_are_picked_up_whatever_the_text_holds(self):
        with patch.object(server, 'DB', self.db), patch.object(server, 'CONTENT', server.load_content(self.db)):
            content = dict(server.CONTENT, content_version=2, note='nul \u0000 and half \ud83d')
            self.other.execute("INSERT INTO kv(k,v) VALUES('content_current',?)", (server.json.dumps(content),))
            self.assertEqual(server.refresh_content()['content_version'], 2)
            with patch.object(server, 'load_content', side_effect=AssertionError('read again without an edit')):
                self.assertEqual(server.refresh_content()['content_version'], 2)

    def test_upgrading_an_old_final_never_restores_an_earlier_copy(self):
        final = {'pairs': [1, 2], 'run_id': 'legacy-1', 'legacy': True, 'status': 'ready', 'current': 0}
        self.db.execute("INSERT INTO kv(k,v) VALUES('final',?)", (server.json.dumps(final),))
        with patch.object(server, 'DB', self.db), self.database.request_reads():
            server.kv_get('final')
            self.other.execute("UPDATE kv SET v=? WHERE k='final'", (server.json.dumps(dict(final, status='completed', current=1)),))
            server.final_event.get(server)
        stored = server.json.loads(self.other.execute("SELECT v FROM kv WHERE k='final'").fetchone()[0])
        self.assertEqual((stored['status'], stored['current'], stored['legacy_ballot_ids']), ('completed', 1, []))

    def test_a_long_request_does_not_put_an_old_event_size_back(self):
        with patch.object(server, 'DB', self.db), patch.object(server, 'CONTENT', server.bundled_content()), \
             patch.dict(server.CFG, {'pairs': 30, 'stations': 8, 'rounds': 4}):
            server.event_config.activate(server)
            with self.database.request_reads():
                server.event_config.config(server)
                server.CFG['pairs'] = 31
                server.event_config.config(server)
                self.assertEqual(server.CFG['pairs'], 31)

    def test_signing_someone_out_applies_to_their_next_request(self):
        token, now = 'T' * 43, server.time.time()
        self.db.execute("INSERT INTO access_credentials(id,label,role,lookup,password_hash,created,dataset) VALUES('c1','Olive','desk','l','h',?,'global')", (now,))
        server.event_roles.ensure_account(self.db, self.db.execute("SELECT * FROM access_credentials WHERE id='c1'").fetchone())
        self.db.execute("INSERT INTO role_sessions(digest,role,station,judge,expires,credential_id,dataset,legacy_gate) VALUES(?,'desk',0,'',?,'c1','global',0)",
                        (server.credential_digest(token), now + 600))
        headers = {'Cookie': 'pp_access=' + token}
        cfg = {'secret': 's', 'stations': 8, 'password': 'p'}

        def ask(warm):
            with self.database.request_reads():
                if warm:
                    server.event_access.warm(server, headers)
                found = server.event_access.root_session(server, headers)
                again = server.event_access.root_session(server, headers)
                self.assertEqual(found, again)
                return found

        with patch.dict(os.environ, {'EVENTMARSHAL_HOSTED': '1'}), patch.object(server, 'DB', self.db), \
             patch.object(server, 'AUTH_DB', self.db), patch.object(server, 'WORKSPACE', None), patch.object(server, 'CFG', cfg):
            cold, warm = ask(False), ask(True)
            self.assertEqual(cold['account_label'], 'Olive')
            self.assertEqual({g['role'] for g in cold['grants']}, {'organizer', 'scoring'})
            self.assertEqual(cold, warm)
            self.other.execute("DELETE FROM account_grants WHERE role='scoring'")
            self.assertEqual({g['role'] for g in ask(True)['grants']}, {'organizer'})
            self.other.execute("UPDATE access_credentials SET active=0 WHERE id='c1'")
            self.assertIsNone(ask(True))
            self.other.execute("UPDATE access_credentials SET active=1 WHERE id='c1'")
            self.assertIsNotNone(ask(True))
            self.other.execute("UPDATE role_sessions SET expires=?", (now - 1,))
            self.assertIsNone(ask(True))


@unittest.skipUnless(os.environ.get('EVENTMARSHAL_TEST_DATABASE_URL'), 'Disposable PostgreSQL URL required')
class PostgresConcurrency(unittest.TestCase):
    def test_two_instances_opening_the_same_question_are_serialized(self):
        environment = {'EVENTMARSHAL_DB_BACKEND':'postgres', 'EVENTMARSHAL_DATABASE_URL':os.environ['EVENTMARSHAL_TEST_DATABASE_URL'],
                       'EVENTMARSHAL_DB_SCHEMA_PREFIX':'engtest_' + uuid4().hex[:12]}
        with patch.dict(os.environ, environment):
            connections = [server.open_db('/tmp/engagement-test/judging.db') for _ in range(2)]
        for db in connections: self.addCleanup(db.close)
        services = [SimpleNamespace(DB=db, LOCK=threading.RLock()) for db in connections]
        organizer, admin = {'role':'organizer','credential_id':'operator'}, {'role':'admin','credential_id':'admin'}
        draft = catalog.execute(services[0], 'save', {'title':'Quiz','kind':'quiz','questions':[
            {'type':'single','prompt':'Question?','options':['A','B'],'correct':[0]}]},
            expected_revision=0, request_id='1'*32, identity=organizer)
        catalog.execute(services[0], 'publish', {'activity_id':draft['id']}, expected_revision=1,
                        request_id='2'*32, identity=organizer)
        run = catalog.execute(services[0], 'open_run', {'activity_id':draft['id'],'version':1}, expected_revision=2,
                              request_id='3'*32, identity=organizer)
        barrier = threading.Barrier(2)
        def attempt(index, action, payload, actor):
            barrier.wait(timeout=10)
            try:
                catalog.execute(services[index], action, payload, expected_revision=3,
                                request_id=str(index+4)*32, identity=actor)
                return 'accepted'
            except catalog.Conflict:
                return 'conflict'
        with patch.dict(os.environ, {'EVENTMARSHAL_ENGAGEMENT_V2':'1'}), ThreadPoolExecutor(max_workers=2) as pool:
            opening = pool.submit(attempt, 0, 'open_question', {'run_id':run['id'],
                'question_id':run['snapshot']['questions'][0]['id'], 'duration':None}, organizer)
            second = pool.submit(attempt, 1, 'open_question', {'run_id':run['id'],
                'question_id':run['snapshot']['questions'][0]['id'], 'duration':None}, admin)
            self.assertCountEqual([opening.result(), second.result()], ['accepted','conflict'])
        state = catalog._read(connections[0], catalog.KEY, catalog.empty())
        self.assertEqual(state['revision'], 4)
        self.assertEqual(len(state['runs'][0].get('deliveries', [])), 0)

    def test_one_hundred_attendees_record_distinct_answers(self):
        environment = {'EVENTMARSHAL_DB_BACKEND': 'postgres',
                       'EVENTMARSHAL_DATABASE_URL': os.environ['EVENTMARSHAL_TEST_DATABASE_URL'],
                       'EVENTMARSHAL_DB_SCHEMA_PREFIX': 'engtest_' + uuid4().hex[:12]}
        with patch.dict(os.environ, environment):
            connections = [server.open_db('/tmp/engagement-test/judging.db') for _ in range(10)]
        for db in connections:
            self.addCleanup(db.close)
        services = [SimpleNamespace(DB=db, LOCK=threading.RLock()) for db in connections]
        operator = {'role':'organizer', 'credential_id':'operator'}
        draft = catalog.execute(services[0], 'save', {'title':'Poll', 'kind':'poll', 'questions':[
            {'type':'single','prompt':'Question?','options':['A','B']}]},
            expected_revision=0, request_id='1'*32, identity=operator)
        catalog.execute(services[0], 'publish', {'activity_id':draft['id']},
                        expected_revision=1, request_id='2'*32, identity=operator)
        run = catalog.execute(services[0], 'open_run', {'activity_id':draft['id'], 'version':1},
                              expected_revision=2, request_id='3'*32, identity=operator)
        run = catalog.execute(services[0], 'open_question', {'run_id':run['id'],
            'question_id':run['snapshot']['questions'][0]['id'], 'duration':None},
            expected_revision=3, request_id='4'*32, identity=operator)
        def respond(index):
            return catalog.answer(services[index % len(services)], run['id'], run['delivery']['id'], index % 2,
                                  identity={'role':'participant','credential_id':f'participant-{index}'})
        with ThreadPoolExecutor(max_workers=30) as pool:
            receipts = list(pool.map(respond, range(100)))
        self.assertEqual(len({item['id'] for item in receipts}), 100)
        saved = catalog._read(connections[0], catalog.KEY, catalog.empty())
        self.assertEqual(len(saved['runs'][0]['responses'][run['delivery']['id']]), 100)

    def test_fifteen_simultaneous_answers_are_all_recorded_once(self):
        environment = {'EVENTMARSHAL_DB_BACKEND': 'postgres',
                       'EVENTMARSHAL_DATABASE_URL': os.environ['EVENTMARSHAL_TEST_DATABASE_URL'],
                       'EVENTMARSHAL_DB_SCHEMA_PREFIX': 'engtest_' + uuid4().hex[:12]}
        with patch.dict(os.environ, environment):
            connections = [server.open_db('/tmp/engagement-test/judging.db') for _ in range(15)]
        for db in connections:
            self.addCleanup(db.close)
        services = [SimpleNamespace(DB=db, LOCK=threading.RLock()) for db in connections]
        operator = {'role': 'organizer', 'credential_id': 'operator'}
        draft = catalog.execute(services[0], 'save', {'title': 'Poll', 'kind': 'poll', 'questions': [
            {'type': 'single', 'prompt': 'Question?', 'options': ['A', 'B']},
        ]}, expected_revision=0, request_id='1' * 32, identity=operator)
        catalog.execute(services[0], 'publish', {'activity_id': draft['id']}, expected_revision=1,
                        request_id='2' * 32, identity=operator)
        run = catalog.execute(services[0], 'open_run', {'activity_id': draft['id'], 'version': 1},
                              expected_revision=2, request_id='3' * 32, identity=operator)
        run = catalog.execute(services[0], 'open_question', {'run_id': run['id'],
                              'question_id': run['snapshot']['questions'][0]['id'], 'duration':None}, expected_revision=3,
                              request_id='4' * 32, identity=operator)
        barrier = threading.Barrier(15)
        def respond(index):
            barrier.wait(timeout=15)
            return catalog.answer(services[index], run['id'], run['delivery']['id'], index % 2,
                                  identity={'role':'participant', 'credential_id':f'participant-{index}'})
        with ThreadPoolExecutor(max_workers=15) as pool:
            receipts = list(pool.map(respond, range(15)))
        self.assertEqual(len({item['id'] for item in receipts}), 15)
        saved = catalog._read(connections[0], catalog.KEY, catalog.empty())
        self.assertEqual(len(saved['runs'][0]['responses'][run['delivery']['id']]), 15)

    def test_answer_and_close_are_serialized_across_connections(self):
        environment = {'EVENTMARSHAL_DB_BACKEND': 'postgres',
                       'EVENTMARSHAL_DATABASE_URL': os.environ['EVENTMARSHAL_TEST_DATABASE_URL'],
                       'EVENTMARSHAL_DB_SCHEMA_PREFIX': 'engtest_' + uuid4().hex[:12]}
        with patch.dict(os.environ, environment):
            connections = [server.open_db('/tmp/engagement-test/judging.db') for _ in range(2)]
        for db in connections:
            self.addCleanup(db.close)
        services = [SimpleNamespace(DB=db, LOCK=threading.RLock()) for db in connections]
        operator = {'role': 'organizer', 'credential_id': 'operator'}
        draft = catalog.execute(services[0], 'save', {'title': 'Quiz', 'kind': 'quiz', 'questions': [
            {'type': 'single', 'prompt': 'Question?', 'options': ['A', 'B'], 'correct': [1]},
        ]}, expected_revision=0, request_id='1' * 32, identity=operator)
        catalog.execute(services[0], 'publish', {'activity_id': draft['id']}, expected_revision=1,
                        request_id='2' * 32, identity=operator)
        run = catalog.execute(services[0], 'open_run', {'activity_id': draft['id'], 'version': 1},
                              expected_revision=2, request_id='3' * 32, identity=operator)
        run = catalog.execute(services[0], 'open_question', {'run_id': run['id'],
                              'question_id': run['snapshot']['questions'][0]['id']}, expected_revision=3,
                              request_id='4' * 32, identity=operator)
        barrier = threading.Barrier(2)
        def respond():
            barrier.wait(timeout=10)
            try:
                catalog.answer(services[0], run['id'], run['delivery']['id'], 1,
                               identity={'role': 'participant', 'credential_id': 'participant-1'})
                return 'accepted'
            except catalog.Conflict:
                return 'closed'
        def close():
            barrier.wait(timeout=10)
            catalog.execute(services[1], 'close_question', {'run_id': run['id']},
                            expected_revision=4, request_id='5' * 32, identity=operator)
            return 'closed'
        with ThreadPoolExecutor(max_workers=2) as pool:
            answer_future, close_future = pool.submit(respond), pool.submit(close)
            outcome = answer_future.result()
            self.assertEqual(close_future.result(), 'closed')
        state = catalog._read(connections[0], catalog.KEY, catalog.empty())
        saved = state['runs'][0]
        self.assertEqual(saved['delivery']['status'], 'closed')
        self.assertEqual(bool(saved.get('responses')), outcome == 'accepted')

    def test_same_request_retries_once_across_two_connections(self):
        environment = {'EVENTMARSHAL_DB_BACKEND': 'postgres',
                       'EVENTMARSHAL_DATABASE_URL': os.environ['EVENTMARSHAL_TEST_DATABASE_URL'],
                       'EVENTMARSHAL_DB_SCHEMA_PREFIX': 'engtest_' + uuid4().hex[:12]}
        with patch.dict(os.environ, environment):
            connections = [server.open_db('/tmp/engagement-test/judging.db') for _ in range(2)]
        for db in connections:
            self.addCleanup(db.close)
        services = [SimpleNamespace(DB=db, LOCK=threading.RLock()) for db in connections]
        barrier = threading.Barrier(2)
        identity = {'role': 'organizer', 'credential_id': 'synthetic-operator'}
        payload = {'title': 'Parallel poll', 'kind': 'poll', 'questions': [
            {'type': 'single', 'prompt': 'Choose', 'options': ['A', 'B']}
        ]}
        def run(index):
            barrier.wait(timeout=10)
            return catalog.execute(services[index], 'save', payload, expected_revision=0,
                                   request_id='f' * 32, identity=identity)
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(run, range(2)))
        self.assertEqual(outcomes[0], outcomes[1])
        self.assertEqual(connections[0].execute("SELECT count(*) FROM audit WHERE action='engagement-save'").fetchone()[0], 1)

    def test_two_connections_cannot_both_write_same_revision(self):
        environment = {'EVENTMARSHAL_DB_BACKEND': 'postgres',
                       'EVENTMARSHAL_DATABASE_URL': os.environ['EVENTMARSHAL_TEST_DATABASE_URL'],
                       'EVENTMARSHAL_DB_SCHEMA_PREFIX': 'engtest_' + uuid4().hex[:12]}
        with patch.dict(os.environ, environment):
            connections = [server.open_db('/tmp/engagement-test/judging.db') for _ in range(2)]
        for db in connections:
            self.addCleanup(db.close)
        services = [SimpleNamespace(DB=db, LOCK=threading.RLock()) for db in connections]
        barrier = threading.Barrier(2)
        identity = {'role': 'organizer', 'credential_id': 'synthetic-operator'}
        payload = {'title': 'Parallel poll', 'kind': 'poll', 'questions': [
            {'type': 'single', 'prompt': 'Choose', 'options': ['A', 'B']}
        ]}
        def run(index):
            barrier.wait(timeout=10)
            try:
                catalog.execute(services[index], 'save', payload, expected_revision=0,
                                request_id=str(index + 1) * 32, identity=identity)
                return 'saved'
            except catalog.Conflict:
                return 'conflict'
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(run, range(2)))
        self.assertCountEqual(outcomes, ['saved', 'conflict'])
        self.assertEqual(connections[0].execute("SELECT count(*) FROM audit WHERE action='engagement-save'").fetchone()[0], 1)


if __name__ == '__main__':
    unittest.main()
