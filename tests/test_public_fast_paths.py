"""Public liveness must remain available without database work."""
import os
import re
import unittest
from unittest.mock import Mock, patch
import test_event_access as access


class PublicFastPaths(unittest.TestCase):
    def test_readiness_detects_database_outage(self):
        db = Mock()
        db.execute.side_effect = RuntimeError('database unavailable')
        with patch.object(access.S, 'WORKSPACE', None), patch.object(access.S, 'DB', db):
            status, body, headers = access.request('GET', '/api/health')
        self.assertEqual((status, body), (503, {'ok': False}))
        self.assertEqual(headers['cache-control'], ['no-store'])

    def test_readiness_checks_database(self):
        db = Mock()
        with patch.object(access.S, 'WORKSPACE', None), patch.object(access.S, 'DB', db):
            status, body, _ = access.request('GET', '/api/health')
        self.assertEqual((status, body), (200, {'ok': True}))
        db.execute.assert_called_once_with('SELECT 1')

    def test_readiness_fails_when_live_database_or_recovery_guard_fails(self):
        db = Mock()
        workspace = Mock()
        workspace.guard.blocked = False
        workspace.live.execute.side_effect = RuntimeError('live database unavailable')
        with patch.object(access.S, 'WORKSPACE', workspace), patch.object(access.S, 'DB', db):
            self.assertEqual(access.request('GET', '/api/health')[0], 503)
            workspace.guard.blocked = True
            self.assertEqual(access.request('GET', '/api/health')[0], 503)

    def test_liveness_does_not_sync_or_query_sessions(self):
        workspace = Mock()
        workspace.sync.side_effect = AssertionError('liveness accessed workspace')
        with patch.object(access.S, 'WORKSPACE', workspace), \
             patch.object(access.S.event_access, 'session', side_effect=AssertionError('liveness accessed session')):
            status, body, headers = access.request('GET', '/healthz')
        self.assertEqual((status, body), (200, {'ok': True}))
        self.assertEqual(headers['cache-control'], ['no-store'])
        self.assertNotIn('set-cookie', headers)

    def test_public_asset_is_cacheable_without_workspace_or_session(self):
        workspace = Mock()
        workspace.sync.side_effect = AssertionError('asset accessed workspace')
        with patch.object(access.S, 'WORKSPACE', workspace), \
             patch.object(access.S.event_access, 'session', side_effect=AssertionError('asset accessed session')):
            status, body, headers = access.request('GET', '/static/app.css', headers={'Host': 'localhost'})
        self.assertEqual(status, 200)
        self.assertTrue(body)
        self.assertIn('public', headers['cache-control'][0])
        self.assertNotIn('set-cookie', headers)
        self.assertNotIn('x-event-context', headers)

    def test_pages_ask_for_versioned_assets_that_browsers_keep(self):
        version = access.S.ASSET_VERSION
        with patch.dict(os.environ, {'EVENTMARSHAL_HOSTED': '1'}):
            _, _, headers = access.request('GET', '/static/app.css?v=' + version, headers={'Host': 'localhost'})
            self.assertIn('immutable', headers['cache-control'][0])
            # A page from another release must not pin this release's file to its own address.
            _, _, headers = access.request('GET', '/static/app.css?v=older', headers={'Host': 'localhost'})
            self.assertNotIn('immutable', headers['cache-control'][0])
        # Without hosting, an edited file shows up on the next load.
        _, _, headers = access.request('GET', '/static/app.css?v=' + version, headers={'Host': 'localhost'})
        self.assertNotIn('immutable', headers['cache-control'][0])

    def test_every_shared_file_a_page_names_carries_the_version(self):
        for name in os.listdir(access.S.STATIC):
            if name.endswith(('.html', '.js', '.css')):
                with open(os.path.join(access.S.STATIC, name), 'rb') as source:
                    served = access.S.version_assets(source.read()).decode('utf-8')
                for asset, rest in re.findall(r'/static/((?:fonts/)?[A-Za-z0-9._-]+)(\??)', served):
                    if asset in access.S.PUBLIC_ASSETS:
                        with self.subTest(file=name, asset=asset):
                            self.assertEqual(rest, '?')

    def test_unchanged_asset_is_not_sent_again(self):
        _, _, headers = access.request('GET', '/static/app.css', headers={'Host': 'localhost'})
        tag = headers['etag'][0]
        for value in (tag, 'W/' + tag, '"other", ' + tag):
            with self.subTest(value=value):
                status, body, _ = access.request('GET', '/static/app.css', headers={'Host': 'localhost', 'If-None-Match': value})
                self.assertEqual((status, bool(body)), (304, False))
        status, body, _ = access.request('GET', '/static/app.css', headers={'Host': 'localhost', 'If-None-Match': '"other"'})
        self.assertEqual((status, bool(body)), (200, True))

    def test_unlisted_asset_is_not_exposed(self):
        status, _, _ = access.request('GET', '/static/../server.py')
        self.assertNotEqual(status, 200)

    def test_assets_are_available_during_initialization(self):
        with patch.object(access.S, 'STARTING', True), \
             patch.object(access.S, 'READY') as ready:
            status, body, _ = access.request('GET', '/static/app.css', headers={'Host': 'localhost'})
        self.assertEqual(status, 200)
        self.assertTrue(body)
        ready.wait.assert_not_called()

    def test_every_static_file_pages_load_is_served(self):
        # A page that loads /static/x.js only works if x.js is in PUBLIC_ASSETS; a missing
        # entry 404s silently (passkeys.js and welcome.js once broke sign-in this way).
        static = access.S.STATIC
        wanted = set()
        for name in os.listdir(static):
            if name.endswith(('.html', '.js', '.css')):
                with open(os.path.join(static, name), encoding='utf-8') as source:
                    wanted.update(re.findall(r'/static/([A-Za-z0-9._/-]+)', source.read()))
        self.assertIn('passkeys.js', wanted)
        self.assertIn('welcome.js', wanted)
        for name in sorted(wanted):
            with self.subTest(asset=name):
                self.assertIn(name, access.S.PUBLIC_ASSETS)
                status, body, _ = access.request('GET', '/static/' + name, headers={'Host': 'localhost'})
                self.assertEqual(status, 200)
                self.assertTrue(body)


if __name__ == '__main__':
    unittest.main()
