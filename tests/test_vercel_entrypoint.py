import importlib.util
import re
import stat
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_entrypoint():
    path = ROOT / "tools" / "vercel_entrypoint.py"
    spec = importlib.util.spec_from_file_location("vercel_entrypoint", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class VercelEntrypointTests(unittest.TestCase):
    def test_preview_uses_commit_specific_schema(self):
        entrypoint = load_entrypoint()
        environment = dict.fromkeys(entrypoint.SECRET_NAMES, 'synthetic-value')
        environment.update(VERCEL_ENV='preview', VERCEL_GIT_COMMIT_SHA='a' * 40,
                           ROOMMARSHAL_DB_SCHEMA_PREFIX='production_prefix')
        with tempfile.TemporaryDirectory() as folder:
            entrypoint.prepare(environment, Path(folder))
        self.assertEqual(environment['ROOMMARSHAL_DB_SCHEMA_PREFIX'], 'roommarshal_preview_' + 'a' * 24)

    def test_preview_without_commit_fails_before_secret_files(self):
        entrypoint = load_entrypoint()
        environment = dict.fromkeys(entrypoint.SECRET_NAMES, 'synthetic-value')
        environment['VERCEL_ENV'] = 'preview'
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(RuntimeError, 'VERCEL_GIT_COMMIT_SHA'):
                entrypoint.prepare(environment, Path(folder))
            self.assertFalse((Path(folder) / 'secrets').exists())

    def test_prepares_disposable_hosted_rehearsal_without_leaving_secrets_in_environment(self):
        entrypoint = load_entrypoint()
        environment = {
            "PORT": "4321",
            "VERCEL_PROJECT_PRODUCTION_URL": "roommarshal-demo.example.vercel.app",
            "ROOMMARSHAL_PASSWORD": "owner-password-for-demo",
            "ROOMMARSHAL_GUEST_PASSWORD": "guest-password-for-demo",
            "ROOMMARSHAL_VIEW_KEY": "demo-view-key",
            "ROOMMARSHAL_SESSION_SECRET": "demo-session-secret",
        }

        with tempfile.TemporaryDirectory() as folder:
            command = entrypoint.prepare(environment, Path(folder))
            secret_dir = Path(environment["ROOMMARSHAL_SECRETS_DIR"])

            self.assertEqual(environment["ROOMMARSHAL_HOSTED"], "1")
            self.assertEqual(environment["ROOMMARSHAL_PORT"], "4321")
            self.assertEqual(environment["ROOMMARSHAL_DATA"], str(Path(folder) / "data"))
            self.assertEqual(environment["ROOMMARSHAL_PUBLIC_URL"], "https://roommarshal-demo.example.vercel.app")
            self.assertEqual(environment["ROOMMARSHAL_DEMO_ROLE_PASSWORDS"], "1")
            self.assertEqual(environment["ROOMMARSHAL_STABLE_DEMO_CONTEXT"], "1")
            self.assertEqual(command[-1], "--rehearsal")
            self.assertTrue(command[-2].endswith("database_guard.py"))

            expected = {
                "ROOMMARSHAL_PASSWORD": "owner-password-for-demo",
                "ROOMMARSHAL_GUEST_PASSWORD": "guest-password-for-demo",
                "ROOMMARSHAL_VIEW_KEY": "demo-view-key",
                "ROOMMARSHAL_SESSION_SECRET": "demo-session-secret",
            }
            for name, value in expected.items():
                self.assertNotIn(name, environment)
                path = secret_dir / name
                self.assertEqual(path.read_text(encoding="utf-8"), value)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_missing_demo_secret_fails_before_writing_files(self):
        entrypoint = load_entrypoint()
        environment = {
            "ROOMMARSHAL_PASSWORD": "owner-password-for-demo",
            "ROOMMARSHAL_GUEST_PASSWORD": "guest-password-for-demo",
            "ROOMMARSHAL_VIEW_KEY": "demo-view-key",
        }

        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(RuntimeError, "ROOMMARSHAL_SESSION_SECRET"):
                entrypoint.prepare(environment, Path(folder))
            self.assertFalse((Path(folder) / "secrets").exists())

    def test_demo_production_prefers_stable_domain_over_deployment_url(self):
        entrypoint = load_entrypoint()
        environment = dict.fromkeys(entrypoint.SECRET_NAMES, 'synthetic-value')
        environment.update(VERCEL_ENV='production', VERCEL_URL='roommarshal-abc123.vercel.app',
                           VERCEL_PROJECT_PRODUCTION_URL='demo.example.org')
        with tempfile.TemporaryDirectory() as folder:
            entrypoint.prepare(environment, Path(folder))
        self.assertEqual(environment['ROOMMARSHAL_PUBLIC_URL'], 'https://demo.example.org')

    def test_demo_production_uses_explicit_public_url(self):
        entrypoint = load_entrypoint()
        environment = dict.fromkeys(entrypoint.SECRET_NAMES, 'synthetic-value')
        environment.update(VERCEL_ENV='production', VERCEL_URL='roommarshal-abc123.vercel.app',
                           VERCEL_PROJECT_PRODUCTION_URL='roommarshal-demo.vercel.app',
                           ROOMMARSHAL_PUBLIC_URL='https://demo.example.org/')
        with tempfile.TemporaryDirectory() as folder:
            entrypoint.prepare(environment, Path(folder))
        self.assertEqual(environment['ROOMMARSHAL_PUBLIC_URL'], 'https://demo.example.org')

    def test_demo_preview_keeps_its_own_address(self):
        entrypoint = load_entrypoint()
        environment = dict.fromkeys(entrypoint.SECRET_NAMES, 'synthetic-value')
        environment.update(VERCEL_ENV='preview', VERCEL_GIT_COMMIT_SHA='b' * 40,
                           VERCEL_URL='roommarshal-preview.vercel.app',
                           ROOMMARSHAL_PUBLIC_URL='https://demo.example.org')
        with tempfile.TemporaryDirectory() as folder:
            entrypoint.prepare(environment, Path(folder))
        self.assertEqual(environment['ROOMMARSHAL_PUBLIC_URL'], 'https://roommarshal-preview.vercel.app')

    def event_environment(self, entrypoint, **extra):
        environment = dict.fromkeys(entrypoint.SECRET_NAMES, 'synthetic-value')
        environment.update(ROOMMARSHAL_VERCEL_MODE='event', VERCEL_ENV='production', PORT='4321',
                           VERCEL_URL='roommarshal-abc123.vercel.app',
                           ROOMMARSHAL_PUBLIC_URL='https://event.example.org',
                           ROOMMARSHAL_DB_BACKEND='supabase', ROOMMARSHAL_ADMIN_EMAIL='owner@example.org',
                           ROOMMARSHAL_DEMO_ROLE_PASSWORDS='1', ROOMMARSHAL_STABLE_DEMO_CONTEXT='1')
        environment.update(extra)
        return environment

    def test_event_mode_runs_live_capable_without_demo_switches(self):
        entrypoint = load_entrypoint()
        environment = self.event_environment(
            entrypoint, ROOMMARSHAL_SMTP_ENABLED='1', ROOMMARSHAL_SMTP_TRANSPORT='smtp',
            ROOMMARSHAL_SMTP_PASSWORD='mail-secret', ROOMMARSHAL_OIDC_GOOGLE_CLIENT_SECRET='google-secret',
            SUPABASE_SERVICE_ROLE_KEY='service-role', POSTGRES_URL='postgresql://db.example.org/postgres')
        with tempfile.TemporaryDirectory() as folder:
            command = entrypoint.prepare(environment, Path(folder))
            secret_dir = Path(environment['ROOMMARSHAL_SECRETS_DIR'])
            self.assertNotIn('--rehearsal', command)
            self.assertTrue(command[-1].endswith('database_guard.py'))
            self.assertEqual(environment['ROOMMARSHAL_PUBLIC_URL'], 'https://event.example.org')
            self.assertEqual(environment['ROOMMARSHAL_SMTP_ENABLED'], '1')
            self.assertEqual(environment['ROOMMARSHAL_ADMIN_EMAIL'], 'owner@example.org')
            self.assertNotIn('ROOMMARSHAL_DEMO_ROLE_PASSWORDS', environment)
            self.assertNotIn('ROOMMARSHAL_STABLE_DEMO_CONTEXT', environment)
            self.assertNotIn('ROOMMARSHAL_VERCEL_MODE', environment)
            for name, value in (('ROOMMARSHAL_SMTP_PASSWORD', 'mail-secret'),
                                ('ROOMMARSHAL_OIDC_GOOGLE_CLIENT_SECRET', 'google-secret')):
                self.assertNotIn(name, environment)
                self.assertEqual((secret_dir / name).read_text(encoding='utf-8'), value)
                self.assertEqual(stat.S_IMODE((secret_dir / name).stat().st_mode), 0o600)
            self.assertFalse((secret_dir / 'ROOMMARSHAL_OIDC_ENTRA_CLIENT_SECRET').exists())
            self.assertNotIn('SUPABASE_SERVICE_ROLE_KEY', environment)
            self.assertEqual(environment['POSTGRES_URL'], 'postgresql://db.example.org/postgres')

    def test_event_mode_refusals_happen_before_secret_files(self):
        entrypoint = load_entrypoint()
        cases = {
            'ROOMMARSHAL_PUBLIC_URL': {'ROOMMARSHAL_PUBLIC_URL': ''},
            'https://': {'ROOMMARSHAL_PUBLIC_URL': 'http://event.example.org'},
            'no path': {'ROOMMARSHAL_PUBLIC_URL': 'https://event.example.org/roommarshal'},
            'ROOMMARSHAL_ADMIN_EMAIL': {'ROOMMARSHAL_ADMIN_EMAIL': ''},
            'Production only': {'VERCEL_ENV': 'preview', 'VERCEL_GIT_COMMIT_SHA': 'c' * 40},
            'ROOMMARSHAL_DB_BACKEND': {'ROOMMARSHAL_DB_BACKEND': 'sqlite'},
            'ROOMMARSHAL_SMTP_TRANSPORT=smtp': {'ROOMMARSHAL_SMTP_ENABLED': '1'},
        }
        for message, change in cases.items():
            with self.subTest(message), tempfile.TemporaryDirectory() as folder:
                environment = self.event_environment(entrypoint, **change)
                with self.assertRaisesRegex(RuntimeError, re.escape(message)):
                    entrypoint.prepare(environment, Path(folder))
                self.assertFalse((Path(folder) / 'secrets').exists())

    def test_demo_refuses_real_event_settings(self):
        entrypoint = load_entrypoint()
        for change in ({'ROOMMARSHAL_ADMIN_EMAIL': 'owner@example.org'}, {'ROOMMARSHAL_ADMIN_RECOVERY': 'x' * 20},
                       {'ROOMMARSHAL_SMTP_ENABLED': '1'}, {'ROOMMARSHAL_OIDC_GOOGLE_CLIENT_ID': 'client'}):
            with self.subTest(change), tempfile.TemporaryDirectory() as folder:
                environment = dict.fromkeys(entrypoint.SECRET_NAMES, 'synthetic-value')
                environment.update(change)
                with self.assertRaisesRegex(RuntimeError, 'ROOMMARSHAL_VERCEL_MODE=event'):
                    entrypoint.prepare(environment, Path(folder))
                self.assertFalse((Path(folder) / 'secrets').exists())

    def test_demo_drops_event_secrets_from_the_environment(self):
        entrypoint = load_entrypoint()
        environment = dict.fromkeys(entrypoint.SECRET_NAMES, 'synthetic-value')
        environment.update(ROOMMARSHAL_SMTP_PASSWORD='mail-secret', SUPABASE_JWT_SECRET='jwt')
        with tempfile.TemporaryDirectory() as folder:
            entrypoint.prepare(environment, Path(folder))
            self.assertFalse((Path(environment['ROOMMARSHAL_SECRETS_DIR']) / 'ROOMMARSHAL_SMTP_PASSWORD').exists())
        self.assertNotIn('ROOMMARSHAL_SMTP_PASSWORD', environment)
        self.assertNotIn('SUPABASE_JWT_SECRET', environment)

    def test_unknown_mode_is_refused(self):
        entrypoint = load_entrypoint()
        environment = dict.fromkeys(entrypoint.SECRET_NAMES, 'synthetic-value')
        environment['ROOMMARSHAL_VERCEL_MODE'] = 'live'
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(RuntimeError, 'demo or event'):
            entrypoint.prepare(environment, Path(folder))


if __name__ == "__main__":
    unittest.main()
