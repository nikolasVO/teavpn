"""Release mutation boundaries; no SSH, DB or system commands."""
import importlib.util
import io
from email.message import Message
from pathlib import Path
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location('router_deploy', ROOT / 'deploy/teavpn/deploy_router_release.py')
deployment = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(deployment)


class DeployTests(unittest.TestCase):
    def test_http_error_preserves_case_insensitive_cache_control_headers(self):
        for spelling in ('cache-control', 'Cache-Control', 'CACHE-CONTROL'):
            with self.subTest(spelling=spelling):
                headers = Message()
                headers[spelling] = 'no-store'
                response = urllib.error.HTTPError('https://example.test/api/router/v1/state', 401,
                                                  'Unauthorized', headers, io.BytesIO(b'{}'))
                with patch.object(deployment.urllib.request, 'urlopen', side_effect=response):
                    status, body, returned = deployment.request('https://example.test', '/api/router/v1/state')
                self.assertEqual(status, 401)
                self.assertEqual(body, b'{}')
                self.assertEqual(returned.get('Cache-Control'), 'no-store')

    def test_live_extra_router_registration_is_preserved(self):
        original = 'from .xray_domains import router as xray_domains_router\napi_router = APIRouter(prefix="/api")\napi_router.include_router(xray_domains_router)\n'
        patched = deployment.patch_routes(original)
        self.assertIn('from .xray_domains import router as xray_domains_router', patched)
        self.assertIn('api_router.include_router(xray_domains_router)', patched)
        self.assertIn('api_router.include_router(router_devices_router)', patched)
        with self.assertRaises(ValueError):
            deployment.patch_routes(patched)

    def test_startup_changes_only_one_audited_anchor(self):
        original = "async def startup_event():\n    await db.command('ping')\n    keep_existing_task()\n"
        patched = deployment.patch_startup(original)
        self.assertIn('    keep_existing_task()\n', patched)
        self.assertIn('    await ensure_router_indexes(db)\n', patched)
        with self.assertRaises(ValueError):
            deployment.patch_startup('unrecognized startup')

    def test_explicit_router_update_requires_exact_existing_registration(self):
        routes = deployment.patch_routes('api_router = APIRouter(prefix="/api")\n')
        startup = deployment.patch_startup("async def startup_event():\n    await db.command('ping')\n")
        self.assertEqual(deployment.patch_routes(routes, existing=True), routes)
        self.assertEqual(deployment.patch_startup(startup, existing=True), startup)
        for text in ('api_router = APIRouter(prefix="/api")\n', routes + '# router_devices_router\n'):
            with self.assertRaises(ValueError):
                deployment.patch_routes(text, existing=True)
        for text in ("    await db.command('ping')", startup + '# ensure_router_indexes\n'):
            with self.assertRaises(ValueError):
                deployment.patch_startup(text, existing=True)

    def test_unrelated_site_or_api_changes_are_rejected(self):
        old = {'web/assets/app.js': 'live-feature', 'api/server.py': 'old'}
        deployment.unchanged(old, {'web/assets/app.js': 'live-feature', 'api/server.py': 'patched'})
        with self.assertRaises(RuntimeError):
            deployment.unchanged(old, {'web/assets/app.js': 'lost-feature', 'api/server.py': 'patched'})

    def test_tree_digest_detects_existing_file_deletion_and_modification(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'feature.py').write_text('preserved')
            original = deployment.tree_hashes(root)
            (root / 'feature.py').write_text('changed')
            with self.assertRaises(RuntimeError):
                deployment.unchanged(original, deployment.tree_hashes(root))
            (root / 'feature.py').unlink()
            with self.assertRaises(RuntimeError):
                deployment.unchanged(original, deployment.tree_hashes(root))

    def test_tag_cannot_escape_private_rollback_directory(self):
        for tag in ('../../etc/shadow', '/root', '3.1.0-router-x/../y'):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                deployment.state_file(tag)


if __name__ == '__main__':
    unittest.main()
