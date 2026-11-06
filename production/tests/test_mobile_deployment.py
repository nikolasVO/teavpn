"""Native account releases preserve existing production files and roll back."""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'deploy/teavpn'))
SPEC = importlib.util.spec_from_file_location('mobile_deployment', ROOT / 'deploy/teavpn/deploy_mobile_account_release.py')
deploy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(deploy)


class MobileDeploymentTests(unittest.TestCase):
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
                 'from .router_control import router as router_control_router\napi_router.include_router(router_control_router)\n# existing paid API\n')
        self.put(self.previous, 'api/server.py',
                 'async def startup():\n    await ensure_router_control_indexes(db)\n    preserve_existing_jobs()\n')
        self.dependencies = 'SETTING = "live"\nasync def get_current_user(credentials=None):\n    return "old"\n\ndef admin_auth():\n    return SETTING\n'
        self.put(self.previous, 'api/core/dependencies.py', self.dependencies)
        self.put(self.previous, 'api/routes/auth.py', '# existing email and Telegram authentication')
        self.put(self.previous, 'web/index.html', '<body>existing app</body>')
        self.put(self.previous, 'web/assets/app.js', '// existing /admin/xray')
        self.put(self.previous, 'web/admin/routers/index.html', '<body>existing fleet</body>')
        for name in deploy.REQUIRED:
            self.put(self.payload, name, '# synthetic native account API')
        # The source checkout may contain unrelated changes. Only the reviewed
        # current-user function is merged into the live dependency module.
        self.reviewed = self.dependencies.replace('"live"', '"unrelated local change"').replace('return "old"', 'return "session checked"')
        self.put(self.payload, 'api/core/dependencies.py', self.reviewed)
        script = '// isolated native bridge\n'
        self.bridge = 'web/mobile-auth/bridge-' + hashlib.sha256(script.encode()).hexdigest()[:16] + '.js'
        self.put(self.payload, self.bridge, script)
        self.config = self.base / 'nginx'
        self.config.write_text('preserve exact fleet routes')
        self.stack.enter_context(patch.multiple(deploy, CURRENT=self.current, RELEASES=self.previous.parent,
            STATE=self.base / 'state', PRESERVE_CONFIGS=(self.config,), ENVIRONMENT=str(self.base / 'no-env')))
        self.stack.enter_context(patch.object(deploy, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')))
        self.stack.enter_context(patch.object(deploy.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')))
        self.stack.enter_context(patch.object(deploy, 'check_api', return_value=24))
        self.stack.enter_context(patch.object(deploy, 'check_admin_routes'))

    @staticmethod
    def put(root, name, text):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def prepare(self):
        with contextlib.redirect_stdout(io.StringIO()):
            deploy.prepare(self.payload, self.previous)
        return json.loads(next((self.base / 'state').glob('*.json')).read_text())

    def test_preparation_is_additive_and_does_not_deploy_other_local_dependency_changes(self):
        before = deploy.tree_hashes(self.previous)
        metadata = self.prepare()
        target = Path(metadata['target'])
        for name in ('web/assets/app.js', 'web/admin/routers/index.html', 'api/routes/auth.py'):
            self.assertEqual(deploy.sha(target / name), before[name])
        dependency = (target / 'api/core/dependencies.py').read_text()
        self.assertIn('SETTING = "live"', dependency)
        self.assertIn('return "session checked"', dependency)
        self.assertNotIn('unrelated local change', dependency)
        self.assertIn('preserve_existing_jobs()', (target / 'api/server.py').read_text())
        self.assertEqual((target / 'web/index.html').read_text().count('data-teavpn-mobile-auth'), 1)
        self.assertEqual(self.current.resolve(), self.previous)
        self.assertEqual(self.config.read_text(), 'preserve exact fleet routes')

    def test_unrelated_frontend_billing_auth_or_extra_asset_payload_is_rejected(self):
        for name in ('web/index.html', 'api/routes/auth.py', 'api/services/subscriptions.py', 'web/mobile-auth/extra.js'):
            path = self.put(self.payload, name, 'unexpected replacement')
            with self.assertRaises(ValueError):
                deploy.validate_payload(self.payload)
            path.unlink()

    def test_asset_fingerprint_must_match_content(self):
        self.put(self.payload, self.bridge, '// modified after fingerprint')
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            deploy.validate_payload(self.payload)

    def test_symlinks_in_source_or_destination_are_rejected(self):
        private = self.base / 'private'
        private.write_text('private fixture')
        source = self.payload / 'api/services/mobile_account.py'
        source.unlink()
        source.symlink_to(private)
        with self.assertRaises(ValueError):
            deploy.validate_payload(self.payload)
        source.unlink()
        source.write_text('# synthetic native account API')
        destination = self.previous / 'api/services/mobile_account.py'
        destination.parent.mkdir()
        destination.symlink_to(private)
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertEqual(private.read_text(), 'private fixture')

    def test_missing_or_decorated_current_user_dependency_is_rejected(self):
        for value in ('def other(): pass\n', '@unexpected\nasync def get_current_user(): pass\n'):
            with self.assertRaises(ValueError):
                deploy.merge_dependencies(self.dependencies, value)

    def test_navigation_update_is_idempotent_and_malformed_existing_tag_is_rejected(self):
        first = deploy.patch_navigation('<body>old app</body>', self.bridge)
        self.assertEqual(first, deploy.patch_navigation(first, self.bridge))
        with self.assertRaises(ValueError):
            deploy.patch_navigation('<body data-teavpn-mobile-auth></body>', self.bridge)

    def test_active_release_change_prevents_preparation(self):
        other = self.base / 'different'
        other.mkdir()
        with self.assertRaisesRegex(RuntimeError, 'Active release changed'):
            deploy.prepare(self.payload, other)

    def test_config_or_candidate_change_prevents_activation(self):
        metadata = self.prepare()
        self.config.write_text('external change')
        with self.assertRaises(RuntimeError):
            deploy.verify_state(metadata)
        self.config.write_text('preserve exact fleet routes')
        self.put(Path(metadata['target']), self.bridge, '// changed after canary')
        with self.assertRaises(RuntimeError):
            deploy.verify_state(metadata)

    def test_post_switch_failure_rolls_back_to_previous_release(self):
        metadata = self.prepare()
        switches = []
        with patch.object(deploy, 'switch', side_effect=lambda target: switches.append(target)), \
                patch.object(deploy, 'request', side_effect=RuntimeError('synthetic public failure')), \
                patch.object(deploy, 'wait_health') as health:
            with self.assertRaisesRegex(RuntimeError, 'previous release restored'):
                deploy.activate(metadata['tag'])
        self.assertEqual(switches, [Path(metadata['target']), self.previous])
        health.assert_called_once()
        self.assertEqual(json.loads(deploy.state_file(metadata['tag']).read_text())['status'], 'rolled_back')

    def test_unhealthy_rollback_is_explicit(self):
        metadata = self.prepare()
        with patch.object(deploy, 'switch'), patch.object(deploy, 'wait_health', side_effect=RuntimeError('unhealthy')):
            with self.assertRaisesRegex(RuntimeError, 'NOT confirmed'):
                deploy.restore_previous(metadata)
        self.assertEqual(metadata['status'], 'rollback_unconfirmed')


if __name__ == '__main__':
    unittest.main()
