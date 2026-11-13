"""OTA API deployer preserves live code/config and reports rollback honestly."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'deploy/teavpn'))
SPEC = importlib.util.spec_from_file_location('ota_deployment', ROOT / 'deploy/teavpn/deploy_router_ota_release.py')
deploy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(deploy)
REAL_CHECK_API = deploy.check_api


class OtaDeploymentTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.base = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.previous = self.base / 'releases/previous'
        self.previous.mkdir(parents=True)
        self.current = self.base / 'current'
        self.current.symlink_to(self.previous)
        self.payload = self.base / 'payload'
        self.payload.mkdir()
        self.put(self.previous, 'api/routes/__init__.py',
                 'from .router_fleet import router as router_fleet_router\napi_router.include_router(router_fleet_router)\n# preserve extra routes\n')
        self.put(self.previous, 'api/server.py',
                 'async def startup():\n    from services.router_fleet import ensure_indexes as ensure_fleet_indexes\n    await ensure_fleet_indexes(db)\n    other_worker()\n')
        self.put(self.previous, 'web/index.html', '<body>existing SPA</body>')
        self.put(self.previous, 'api/services/live_extra.py', '# live unrelated extra')
        for relative in deploy.PAYLOAD_FILES:
            self.put(self.payload, relative, '# synthetic OTA payload\n')
        self.config = self.put(self.base, 'service.conf', 'preserve systemd nginx environment')
        self.stack.enter_context(patch.multiple(deploy, CURRENT=self.current, RELEASES=self.previous.parent,
            STATE=self.base / 'state', PRESERVE_CONFIGS=(self.config,), ENVIRONMENT=str(self.base / 'no-env')))
        self.run = self.stack.enter_context(patch.object(deploy, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')))
        self.stop = self.stack.enter_context(patch.object(deploy.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')))
        self.check = self.stack.enter_context(patch.object(deploy, 'check_api', return_value=15))

    @staticmethod
    def put(root, relative, text):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def prepare(self):
        with contextlib.redirect_stdout(io.StringIO()):
            deploy.prepare(self.payload, self.previous)
        return json.loads(next((self.base / 'state').glob('*.json')).read_text())

    def test_candidate_preserves_existing_site_registration_and_extras(self):
        original = deploy.tree_hashes(self.previous)
        metadata = self.prepare()
        target = Path(metadata['target'])
        deploy.unchanged(original, deploy.tree_hashes(target), allowed=set())
        self.assertEqual(self.current.resolve(), self.previous)
        self.assertEqual(metadata['status'], 'candidate_passed')
        self.assertEqual(self.config.read_text(), 'preserve systemd nginx environment')
        candidate = self.run.call_args_list[-1].args[0]
        self.assertIn('--host', candidate)
        self.assertIn('127.0.0.1', candidate)
        self.assertIn('--setenv=TEAVPN_BACKGROUND_JOBS=false', candidate)
        self.assertIn('--property=User=teavpn-api', candidate)

    def test_incomplete_or_unrelated_payload_rejected(self):
        (self.payload / 'api/services/router_ota.py').unlink()
        with self.assertRaises(ValueError):
            self.prepare()
        self.put(self.payload, 'api/services/router_ota.py', '# fixture')
        self.put(self.payload, 'api/routes/auth.py', '# forbidden')
        with self.assertRaises(ValueError):
            self.prepare()

    def test_personal_images_and_keys_cannot_enter_api_payload(self):
        self.put(self.payload, 'web/firmware/private.bin', 'fixture')
        self.put(self.payload, 'etc/teavpn/signing.key', 'fixture key')
        with self.assertRaises(ValueError):
            self.prepare()

    def test_missing_existing_fleet_registration_rejected(self):
        self.put(self.previous, 'api/routes/__init__.py', '# unknown registration')
        with self.assertRaises(ValueError):
            self.prepare()

    def test_payload_and_destination_symlinks_rejected(self):
        victim = self.put(self.base, 'external.py', 'private external fixture')
        payload = self.payload / 'api/services/router_ota.py'
        payload.unlink()
        payload.symlink_to(victim)
        with self.assertRaises(ValueError):
            self.prepare()
        payload.unlink()
        payload.write_text('# allowed')
        destination = self.previous / 'api/services/router_ota.py'
        destination.symlink_to(victim)
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertEqual(victim.read_text(), 'private external fixture')

    def test_existing_unrelated_symlink_preserved_and_guarded(self):
        link = self.previous / 'web/existing-link'
        link.symlink_to('index.html')
        metadata = self.prepare()
        target = Path(metadata['target']) / 'web/existing-link'
        self.assertEqual(target.readlink(), Path('index.html'))
        target.unlink()
        target.symlink_to('../api/server.py')
        with self.assertRaises(RuntimeError):
            deploy.verify_state(metadata)

    def test_current_previous_candidate_and_config_changes_block_activation(self):
        metadata = self.prepare()
        self.put(self.previous, 'api/services/live_extra.py', '# changed meanwhile')
        with self.assertRaisesRegex(RuntimeError, 'Previous release changed'):
            deploy.activate(metadata['tag'])
        self.put(self.previous, 'api/services/live_extra.py', '# live unrelated extra')
        self.config.write_text('changed config')
        with self.assertRaisesRegex(RuntimeError, 'environment/systemd/nginx'):
            deploy.activate(metadata['tag'])
        self.config.write_text('preserve systemd nginx environment')
        self.put(Path(metadata['target']), 'api/services/router_ota.py', '# changed staged code')
        with self.assertRaisesRegex(RuntimeError, 'Staged files'):
            deploy.activate(metadata['tag'])
        self.assertEqual(self.current.resolve(), self.previous)

    def test_candidate_failure_stops_service_and_leaves_current_unchanged(self):
        self.check.side_effect = RuntimeError('synthetic candidate auth regression')
        with self.assertRaises(RuntimeError):
            self.prepare()
        self.stop.assert_called_once()
        self.assertEqual(self.current.resolve(), self.previous)
        metadata = json.loads(next((self.base / 'state').glob('*.json')).read_text())
        self.assertEqual(metadata['status'], 'preparing')

    def test_activation_switches_only_after_checks_and_preserves_original(self):
        original = deploy.tree_hashes(self.previous)
        metadata = self.prepare()
        with contextlib.redirect_stdout(io.StringIO()):
            deploy.activate(metadata['tag'])
        self.assertEqual(self.current.resolve(), Path(metadata['target']))
        self.assertEqual(deploy.tree_hashes(self.previous), original)
        self.assertEqual(json.loads(deploy.state_file(metadata['tag']).read_text())['status'], 'active')

    def test_failed_activation_restores_previous_and_checks_health(self):
        metadata = self.prepare()
        self.check.side_effect = RuntimeError('synthetic auth regression')
        with patch.object(deploy, 'wait_health') as health:
            with self.assertRaisesRegex(RuntimeError, 'previous release restored'):
                deploy.activate(metadata['tag'])
        health.assert_called_once_with('http://127.0.0.1:8001')
        self.assertEqual(self.current.resolve(), self.previous)
        self.assertEqual(json.loads(deploy.state_file(metadata['tag']).read_text())['status'], 'rolled_back')

    def test_unconfirmed_rollback_is_reported_and_can_retry(self):
        metadata = self.prepare()
        self.check.side_effect = RuntimeError('synthetic public health error')
        with patch.object(deploy, 'wait_health', side_effect=RuntimeError('synthetic recovery error')):
            with self.assertRaisesRegex(RuntimeError, 'NOT confirmed'):
                deploy.activate(metadata['tag'])
        self.assertEqual(self.current.resolve(), self.previous)
        self.assertEqual(json.loads(deploy.state_file(metadata['tag']).read_text())['status'], 'rollback_unconfirmed')
        with patch.object(deploy, 'wait_health'), contextlib.redirect_stdout(io.StringIO()):
            deploy.rollback(metadata['tag'])
        self.assertEqual(json.loads(deploy.state_file(metadata['tag']).read_text())['status'], 'rolled_back')

    def test_rollback_refuses_different_current_release(self):
        metadata = self.prepare()
        with self.assertRaises(RuntimeError):
            deploy.rollback(metadata['tag'])

    def test_state_is_private_and_failed_rename_does_not_touch_existing_state(self):
        path = self.base / 'state/test.json'
        deploy.write_json(path, {'version': 1})
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        with patch.object(deploy.os, 'replace', side_effect=OSError('synthetic rename error')):
            with self.assertRaises(OSError):
                deploy.write_json(path, {'version': 2})
        self.assertEqual(json.loads(path.read_text()), {'version': 1})
        self.assertEqual(list(path.parent.glob('.test.json-*')), [])

    def test_tag_validation_rejects_path_and_other_deployment_families(self):
        for tag in ('../../other', '3.1.0-fleet-20261110T120000Z-abcd', '3.1.0-router-ota-invalid'):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                deploy.state_file(tag)

    def web_payload(self):
        root = self.base / 'web-payload'
        self.put(root, 'web/admin/routers/index.html', '<link href="/admin/routers/assets/router-fleet-NEW123.css"><script src="/admin/routers/assets/router-fleet-NEW123.js"></script>')
        self.put(root, 'web/admin/routers/assets/router-fleet-NEW123.css', '/* new css */')
        self.put(root, 'web/admin/routers/assets/router-fleet-NEW123.js', '// new JS')
        return root

    def test_optional_web_sidecar_retains_old_assets_and_main_spa(self):
        web = self.web_payload()
        self.put(self.previous, 'web/admin/routers/assets/router-fleet-OLD123.js', '// retained cache asset')
        self.put(self.previous, 'web/admin/routers/index.html', 'old fleet page')
        with contextlib.redirect_stdout(io.StringIO()):
            deploy.prepare(self.payload, self.previous, web)
        metadata = json.loads(next((self.base / 'state').glob('*.json')).read_text())
        target = Path(metadata['target'])
        self.assertEqual((target / 'web/index.html').read_text(), '<body>existing SPA</body>')
        self.assertEqual((target / 'web/admin/routers/assets/router-fleet-OLD123.js').read_text(), '// retained cache asset')
        self.assertIn('NEW123', (target / 'web/admin/routers/index.html').read_text())
        deploy.verify_state(metadata)

    def test_web_payload_cannot_replace_main_spa_or_existing_asset_bytes(self):
        web = self.web_payload()
        self.put(web, 'web/index.html', 'forbidden main SPA')
        with self.assertRaises(ValueError):
            deploy.prepare(self.payload, self.previous, web)
        (web / 'web/index.html').unlink()
        self.put(self.previous, 'web/admin/routers/assets/router-fleet-NEW123.js', '// different bytes under same name')
        with self.assertRaisesRegex(ValueError, 'cannot be overwritten'):
            deploy.prepare(self.payload, self.previous, web)

    def test_web_payload_requires_complete_local_hashed_assets(self):
        web = self.web_payload()
        self.put(web, 'web/admin/routers/index.html', '<script src="https://other.invalid/external.js"></script>')
        with self.assertRaises(ValueError):
            deploy.validate_web_payload(web)

    def test_public_web_health_failure_rolls_api_back(self):
        web = self.web_payload()
        with contextlib.redirect_stdout(io.StringIO()):
            deploy.prepare(self.payload, self.previous, web)
        metadata = json.loads(next((self.base / 'state').glob('*.json')).read_text())
        with patch.object(deploy, 'check_web', side_effect=RuntimeError('synthetic bad web asset')), patch.object(deploy, 'wait_health'):
            with self.assertRaisesRegex(RuntimeError, 'previous release restored'):
                deploy.activate(metadata['tag'])
        self.assertEqual(self.current.resolve(), self.previous)

    def test_auth_probes_include_ota_lists_offer_and_no_store(self):
        seen = []
        def request(base, path, method='GET', body=None):
            seen.append((path, method))
            return 401, b'{}', {'Cache-Control': 'no-store'}
        with patch.object(deploy, 'check_existing_api', return_value=9), patch.object(deploy, 'request', side_effect=request):
            self.assertEqual(REAL_CHECK_API('http://candidate'), 18)
        self.assertIn(('/api/router/fleet/v1/agent/ota/offer', 'GET'), seen)
        self.assertIn(('/api/router/fleet/v1/agent/ota/releases/probe-release/files/0', 'GET'), seen)
        with patch.object(deploy, 'check_existing_api', return_value=9), patch.object(deploy, 'request', return_value=(401, b'{}', {})):
            with self.assertRaisesRegex(RuntimeError, 'authentication regression'):
                REAL_CHECK_API('http://candidate')


if __name__ == '__main__':
    unittest.main()
