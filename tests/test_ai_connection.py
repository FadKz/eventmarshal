"""One AI connection: who may set it, where the key can go, and how different servers are handled."""
import http.server
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import uuid

import ai_connection as C
import event_assistant
import test_workspace_routes as W

S = W.S
KEY = 'synthetic-key-1234567890'


class Server:
    """A small OpenAI-compatible server on this computer."""
    def __init__(self, reply='ready'):
        self.reply, self.calls, self.refuse = reply, [], []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def answer(self, body):
                outer.calls.append({'path': self.path, 'key': self.headers.get('Authorization'), 'body': body})
                status, value = 200, {'data': [{'id': 'small'}, {'id': 'large'}]}
                if body is not None:
                    status, value = next((r(body) for r in outer.refuse if r(body)), None) or (
                        200, {'choices': [{'message': {'content': outer.reply(body) if callable(outer.reply) else outer.reply}, 'finish_reason': 'stop'}]})
                raw = json.dumps(value).encode()
                self.send_response(status)
                if status == 302: self.send_header('Location', 'http://127.0.0.1:1/stolen')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            def do_GET(self): self.answer(None)
            def do_POST(self): self.answer(json.loads(self.rfile.read(int(self.headers['Content-Length']))))

        self.http = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.http.daemon_threads = True
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.base = 'http://127.0.0.1:%d/v1' % self.http.server_port

    def close(self):
        self.http.shutdown()
        self.http.server_close()


class AIConnection(unittest.TestCase):
    request = W.WorkspaceRoutes.request
    post = W.WorkspaceRoutes.post
    get = W.WorkspaceRoutes.get
    login = W.WorkspaceRoutes.login
    write_roster = W.WorkspaceRoutes.write_roster
    issue = W.WorkspaceRoutes.issue
    switch = W.WorkspaceRoutes.switch

    def setUp(self):
        W.WorkspaceRoutes.setUp(self)
        self.env(EVENTMARSHAL_SECRETS_DIR=self.enterContext(tempfile.TemporaryDirectory()))
        os.environ.pop('EVENTMARSHAL_GATEWAY_ENABLED')      # restored by the fixture
        C._CACHE['db'] = None
        C._QUIRKS.clear()
        self.addCleanup(C._CACHE.update, db=None)
        self.server = Server()
        self.addCleanup(self.server.close)

    def env(self, **values):
        self.enterContext(patch.dict(os.environ, values))

    def save(self, status=200, **values):
        body = {'action': 'save', 'revision': C.describe(S)['revision'], 'base_url': self.server.base, 'api_key': KEY, 'model': 'small', **values}
        return self.post(C.PATH, body, cookie=self.admin, status=status)[0]

    def test_only_admin_reaches_the_settings_and_the_key_never_comes_back(self):
        staff = self.login(self.issue('desk'))
        for cookie, status in ((staff, 403), ('', 401)):
            self.assertEqual(self.request('GET', C.PATH, cookie=cookie)[0], status)
            self.assertEqual(self.request('POST', C.PATH, {'action': 'test', 'base_url': self.server.base}, cookie=cookie)[0], status)
        self.assertEqual(self.server.calls, [])
        saved = self.save()
        self.assertEqual((saved['managed_by'], saved['connected'], saved['model'], saved['has_key']), ('admin', True, 'small', True))
        row = S.AUTH_DB.execute('SELECT v FROM kv WHERE k=?', (C.KEY,)).fetchone()['v']
        audit = json.dumps([dict(r) for r in S.DB.execute('SELECT * FROM audit')])
        backup, _ = self.get('/api/desk/backup.json', cookie=self.admin)
        self.assertNotIn(C.KEY, [item['k'] for item in backup['kv']])
        for text in (json.dumps(saved), json.dumps(self.get(C.PATH, cookie=self.admin)[0]), row, audit):
            self.assertNotIn(KEY, text)
        self.assertEqual(self.get('/api/desk/state', cookie=self.admin)[0]['model'], 'small')

    def test_a_saved_key_is_never_sent_to_a_different_address(self):
        self.save()
        other = Server()
        self.addCleanup(other.close)
        for action in ('test', 'save'):
            self.assertIn('address changed', self.save(action=action, base_url=other.base, api_key='', status=400)['error'])
        self.assertEqual(other.calls, [])
        self.assertTrue(self.save(api_key='')['has_key'])
        self.assertEqual(C.current(S).key, KEY)
        self.assertFalse(self.save(api_key='', clear_key=True, base_url=other.base)['has_key'])
        self.assertEqual(C.current(S).key, '')
        # A copied row does not open with another address or another server secret.
        stored = json.loads(S.AUTH_DB.execute('SELECT v FROM kv WHERE k=?', (C.KEY,)).fetchone()['v'])
        stored['key'] = C._seal(S, KEY, 'https://first.example/v1')
        self.assertIsNone(C._unseal(S, stored))

    def test_a_stale_page_cannot_overwrite_and_bad_values_are_refused(self):
        self.save()
        self.assertEqual(self.save(revision=0, status=409)['code'], 'ai_changed')
        for bad in ({'base_url': 'ftp://host/v1'}, {'base_url': 'https://user:pass@host/v1'}, {'base_url': 'https://host/v1?key=1'},
                    {'base_url': ''}, {'base_url': None}, {'model': ''}, {'api_key': 'two words'}, {'api_key': 'line\nbreak'},
                    {'features': {'other': True}}, {'features': {'design': 1}}, {'action': 'publish'}, {'revision': None}):
            with self.subTest(bad=bad):
                self.save(status=400, **bad)

    def test_addresses(self):
        for given, base in (('http://localhost:11434', 'http://localhost:11434/v1'), (' https://api.example.com/v1/ ', 'https://api.example.com/v1'),
                            ('https://api.example.com/v1/chat/completions', 'https://api.example.com/v1'),
                            ('https://openrouter.example/api/v1', 'https://openrouter.example/api/v1'), ('http://[::1]:8080/v1', 'http://[::1]:8080/v1')):
            self.assertEqual(C.normalize(given), base)
        def resolve(address):
            return patch.object(C.socket, 'getaddrinfo', return_value=[(2, 1, 6, '', (address, 80))])
        for address, secure, allowed in (('127.0.0.1', False, True), ('192.168.1.9', False, True), ('100.100.4.4', False, True), ('8.8.8.8', True, True),
                                         ('8.8.8.8', False, False), ('169.254.169.254', False, False), ('169.254.169.254', True, False),
                                         ('::ffff:169.254.169.254', True, False), ('fd00:ec2::254', False, False), ('0.0.0.0', False, False)):
            with self.subTest(address=address, secure=secure), resolve(address):
                if allowed:
                    C._addresses('ai.example', 80, secure)
                else:
                    self.assertRaises(C.AIError, C._addresses, 'ai.example', 80, secure)

    def test_finding_models_and_testing_saves_nothing(self):
        found = self.save(action='test', model='')
        self.assertEqual((found['ok'], found['models']), (True, ['large', 'small']))
        self.assertTrue(self.save(action='test')['ok'])
        self.assertEqual({call['key'] for call in self.server.calls}, {'Bearer ' + KEY})
        self.assertFalse(C.describe(S)['connected'])
        self.server.refuse.append(lambda body: (401, {'error': 'secret provider detail ' + KEY}))
        failed = self.save(action='test')
        self.assertFalse(failed['ok'])
        self.assertIn('refused the API key', failed['message'])
        self.assertNotIn('provider detail', json.dumps(failed))

    def test_a_redirect_is_not_followed(self):
        self.server.refuse.append(lambda body: (302, {}))
        self.assertIn('redirect', self.save(action='test')['message'])

    def test_servers_with_other_options_are_learned_once(self):
        self.server.refuse += [
            lambda body: 'max_tokens' in body and (400, {'error': {'message': "Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens' instead."}}),
            lambda body: body.get('reasoning_effort') == 'none' and (400, {'error': {'message': "Unsupported value: 'reasoning_effort' does not support 'none'."}}),
            lambda body: 'temperature' in body and (400, {'error': {'message': "Unsupported value: 'temperature'"}})]
        self.server.reply = '<think>hidden</think>\nready'
        connection = C.Connection(self.server.base, '', 'small', 'admin', '')
        ask = lambda: C.chat(connection, [{'role': 'user', 'content': 'hi'}], max_tokens=100)
        self.assertEqual(ask(), 'ready')
        self.assertEqual(len(self.server.calls), 4)
        self.assertEqual(ask(), 'ready')
        self.assertEqual(len(self.server.calls), 5)
        last = self.server.calls[-1]
        self.assertIsNone(last['key'])
        self.assertEqual((last['body']['reasoning_effort'], last['body']['max_completion_tokens']), ('low', 4100))
        self.server.refuse.append(lambda body: (400, {'error': 'something else'}))
        self.assertRaises(C.AIError, ask)

    def test_the_environment_wins_and_admin_cannot_change_it(self):
        self.save()
        Path(os.environ['EVENTMARSHAL_SECRETS_DIR'], 'EVENTMARSHAL_AI_API_KEY').write_text('file-key\n')
        self.env(EVENTMARSHAL_AI_BASE_URL='http://localhost:9/v1', EVENTMARSHAL_AI_MODEL='from-env', EVENTMARSHAL_AI_API_KEY='variable-key')
        self.assertEqual(C.current(S), ('http://localhost:9/v1', 'file-key', 'from-env', 'environment', ''))
        shown = self.save(model='other', features={'design': False})
        self.assertEqual((shown['managed_by'], shown['model'], C.feature(S, 'design'), C.feature(S, 'questions')), ('environment', 'from-env', False, True))
        self.env(EVENTMARSHAL_DESIGN_AI_ENABLED='1', EVENTMARSHAL_ENGAGEMENT_AI_ENABLED='0')
        self.assertEqual((C.feature(S, 'design'), C.feature(S, 'questions')), (True, False))
        self.env(EVENTMARSHAL_AI_MODEL='')
        self.assertIsNone(C.current(S))         # a half-set environment is off, not the saved connection
        self.assertIn('EVENTMARSHAL_AI_MODEL', C.describe(S)['problem'])
        os.environ.pop('EVENTMARSHAL_AI_BASE_URL')
        self.assertEqual(C.current(S).model, 'small')

    def test_older_gateway_settings_keep_working(self):
        self.env(TM_LLM_GATEWAY_URL='https://gateway.example.test/v1', TM_LLM_GATEWAY_KEY='older')
        self.assertEqual(C.current(S)[:3], ('https://gateway.example.test/v1', 'older', 'tier/mid'))
        self.env(EVENTMARSHAL_AI_BASE_URL='https://relay.example.test', EVENTMARSHAL_AI_SOCKET='/run/ai.sock')
        self.assertEqual((C.current(S).model, C.current(S).socket), ('tier/mid', '/run/ai.sock'))

    def test_ai_can_be_switched_off_and_the_shared_demo_never_has_it(self):
        self.save()
        for name, value in (('EVENTMARSHAL_GATEWAY_ENABLED', '0'), ('EVENTMARSHAL_DEMO_ROLE_PASSWORDS', '1')):
            with patch.dict(os.environ, {name: value}):
                self.assertEqual((C.current(S), C.describe(S)['managed_by'], C.describe(S)['base_url']), (None, 'off', ''))
                self.save(status=409)

    def test_the_connection_survives_a_reset_and_a_switch_to_rehearsal(self):
        self.save()
        self.post('/api/desk/reset', {'confirm': 'RESET'}, cookie=self.admin)
        C._CACHE['db'] = None
        self.assertEqual(C.current(S).model, 'small')
        self.switch('rehearsal')
        self.assertEqual(C.current(S).model, 'small')
        removed = self.post(C.PATH, {'action': 'remove', 'revision': C.describe(S)['revision']}, cookie=self.admin)[0]
        self.assertEqual((removed['connected'], removed['has_key'], removed['base_url']), (False, False, ''))

    def test_pages_do_not_wait_for_a_dead_server(self):
        self.save(base_url='http://127.0.0.1:1/v1')
        self.assertTrue(C.ready(S))
        for _ in range(100):
            if not C.ready(S): break
            time.sleep(.02)
        self.assertFalse(C.ready(S))

    def test_a_slow_model_holds_nobody_up(self):
        wrote = threading.Event()
        def reply(body):
            def write():
                with S.WORKSPACE.write(): wrote.set()
            threading.Thread(target=write, daemon=True).start()
            return 'done' if wrote.wait(5) else 'blocked'
        self.server.reply = reply
        self.save()
        with S.WORKSPACE.read():
            self.assertEqual(S.ai_chat('system', 'user'), 'done')

    # ── the assistant on the shared connection ──

    def ask(self, message, wait=True):
        value, _ = self.post('/api/assistant/message', {'message': message, 'operation_id': str(uuid.uuid4())}, cookie=self.admin)
        for _ in range(200 if wait else 0):
            value, _ = self.get('/api/assistant', cookie=self.admin)
            if value['thread']['messages'][-1]['status'] in event_assistant.TERMINAL: break
            time.sleep(.02)
        return value['thread']['messages'][-1]

    def test_the_assistant_proposes_and_a_person_applies(self):
        self.assertFalse(self.get('/api/assistant', cookie=self.admin)[0]['enabled'])
        self.save()
        self.assertTrue(self.get('/api/assistant', cookie=self.admin)[0]['enabled'])
        action = {'name': 'program.announce', 'arguments': {'text': 'Doors open', 'command': 'program.announce'}}
        self.server.reply = '```json\n' + json.dumps({'answer': 'This shows a message.', 'proposed_action': action}) + '\n```'
        message = self.ask('Put Doors open on the screen')
        self.assertEqual((message['status'], message['proposal']['command'], message['proposal']['status']), ('completed', 'program.announce', 'pending'))
        self.assertNotEqual(S.kv_get('announcement', ''), 'Doors open')
        self.assertNotIn(KEY, json.dumps(self.server.calls[-1]['body']))
        self.post('/api/assistant/confirm', {'proposal_id': message['proposal']['id']}, cookie=self.admin)
        self.assertIn('Doors open', json.dumps([dict(r) for r in S.DB.execute('SELECT * FROM kv')]))
        self.server.reply = json.dumps({'answer': 'I have moved lunch.', 'proposed_action': None})
        self.assertIn('No change was prepared', self.ask('Move lunch by ten minutes')['text'])
        self.server.reply = '{"answer": "cut off'
        self.assertEqual(self.ask('Tell me something')['status'], 'failed')

    def test_a_cancelled_question_ends_at_once_and_its_late_answer_is_dropped(self):
        self.save()
        go = threading.Event()
        self.server.reply = lambda body: (go.wait(5), json.dumps({'answer': 'late', 'proposed_action': None}))[1]
        jid = self.ask('A slow question', wait=False)['job_id']
        for _ in range(200):
            if self.server.calls: break
            time.sleep(.02)
        value, _ = self.post('/api/assistant/cancel', {'job_id': jid}, cookie=self.admin)
        self.assertEqual(value['thread']['messages'][-1]['status'], 'cancelled')
        go.set()
        for _ in range(200):
            if jid not in event_assistant.ACTIVE: break
            time.sleep(.02)
        self.assertNotIn('late', json.dumps(self.get('/api/assistant', cookie=self.admin)[0]))


if __name__ == '__main__':
    unittest.main()
