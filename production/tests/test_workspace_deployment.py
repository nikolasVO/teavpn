"""The workspace publisher preserves unknown live files and refuses drift."""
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
SPEC = importlib.util.spec_from_file_location('workspace_deployment', ROOT / 'deploy/teavpn/deploy_workspace_release.py')
deploy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(deploy)
CHECK_API = deploy.check_api


class WorkspaceDeploymentTests(unittest.TestCase):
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
        self.put(self.previous, 'api/routes/__init__.py', 'from fastapi import APIRouter\n'
            'from .auth import router as auth_router\napi_router = APIRouter(prefix="/api")\n'
            'api_router.include_router(auth_router)\n# preserve extra routes\n')
        self.put(self.previous, 'api/server.py', 'async def startup():\n'
            '    await ensure_router_indexes(db)\n    await ensure_router_provisioning_indexes(db)\n'
            '    await ensure_router_control_indexes(db)\n    await ensure_mobile_account_indexes(db)\n'
            '    preserve_existing_jobs()\n')
        dependency = 'SETTING = "live"\nasync def get_current_user(credentials=None):\n    return "old"\n\ndef admin_auth():\n    return SETTING\n'
        self.put(self.previous, 'api/core/dependencies.py', dependency)
        self.put(self.previous, 'api/routes/auth.py', '# preserve real authentication')
        self.put(self.previous, 'web/assets/app.js', '// live billing and xray screens')
        self.put(self.previous, 'api/unpublished_extra.py', '# preserve unknown live feature')
        for name in deploy.API_FILES:
            self.put(self.payload, name, '# synthetic reviewed module')
        self.put(self.payload, 'api/core/dependencies.py', dependency.replace('"live"', '"do not publish"').replace('"old"', '"session checked"'))
        for name in deploy.WEB_FIXED:
            self.put(self.payload, name, '<body>sidecar</body>')
        for directory, prefix in (('admin/routers', 'router-fleet'), ('router/activate', 'activation')):
            for suffix in ('css', 'js'):
                self.put(self.payload, f'web/{directory}/assets/{prefix}-abcdefgh.{suffix}', '// test asset')
        bridge = '// native bridge'
        self.bridge = 'web/mobile-auth/bridge-' + hashlib.sha256(bridge.encode()).hexdigest()[:16] + '.js'
        self.put(self.payload, self.bridge, bridge)
        navigation = '// fleet navigation'
        self.navigation = 'web/router-tools/fleet-navigation-' + hashlib.sha256(navigation.encode()).hexdigest()[:16] + '.js'
        self.put(self.payload, self.navigation, navigation)
        archive = b'credential-free synthetic archive'
        digest = hashlib.sha256(archive).hexdigest()
        self.archive = 'web/router-tools/teavpn-station-' + digest[:16] + '.zip'
        (self.payload / self.archive).write_bytes(archive)
        self.put(self.payload, 'web/router-tools/station-package.json', json.dumps({
            'filename': Path(self.archive).name, 'sha256': digest, 'size': len(archive),
            'url': '/' + self.archive.removeprefix('web/')}))
        self.put(self.previous, 'web/index.html', '<body>existing SPA<script src="/' + self.bridge.removeprefix('web/') + '"></script></body>')
        self.config = self.base / 'nginx'
        self.config.write_text('preserve configuration')
        self.environment = self.base / 'environment'
        self.environment.write_text('synthetic test settings')
        self.stack.enter_context(patch.multiple(deploy, CURRENT=self.current, RELEASES=self.previous.parent,
            STATE=self.base / 'state', PRESERVE_CONFIGS=(self.config,), ENVIRONMENT=str(self.environment)))
        self.stack.enter_context(patch.object(deploy, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')))
        self.stack.enter_context(patch.object(deploy.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')))
        self.stack.enter_context(patch.object(deploy, 'schema_paths', return_value={'/api/existing': ['get', 'post']}))
        self.stack.enter_context(patch.object(deploy, 'check_api', return_value=44))
        self.stack.enter_context(patch.object(deploy, 'check_admin_routes'))

    @staticmethod
    def put(root, name, value):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)
        return path

    def prepare(self):
        with contextlib.redirect_stdout(io.StringIO()):
            deploy.prepare(self.payload, self.previous)
        return json.loads(next((self.base / 'state').glob('*.json')).read_text())

    def test_additive_release_preserves_spa_auth_unknown_modules_jobs_and_configuration(self):
        before = deploy.tree_hashes(self.previous)
        metadata = self.prepare()
        target = Path(metadata['target'])
        for name in ('web/index.html', 'web/assets/app.js', 'api/routes/auth.py', 'api/unpublished_extra.py'):
            self.assertEqual(deploy.sha(target / name), before[name])
        dependency = (target / 'api/core/dependencies.py').read_text()
        self.assertIn('SETTING = "live"', dependency)
        self.assertIn('return "session checked"', dependency)
        self.assertNotIn('do not publish', dependency)
        startup = (target / 'api/server.py').read_text()
        self.assertIn('preserve_existing_jobs()', startup)
        self.assertEqual(startup.count('failover_samples.create_index'), 1)
        self.assertEqual(self.current.resolve(), self.previous)
        self.assertEqual(metadata['status'], 'candidate_passed')
        self.assertEqual(self.config.read_text(), 'preserve configuration')

    def test_payload_rejects_unrelated_modules_spa_secrets_and_arbitrary_sidecar_files(self):
        for name in ('api/server.py', 'api/routes/__init__.py', 'api/routes/auth.py', 'web/index.html',
                     'web/mobile-auth/extra.js', 'web/router-tools/ACCESS.txt', '.env'):
            value = self.put(self.payload, name, 'not reviewed')
            with self.assertRaises(ValueError):
                deploy.validate_payload(self.payload)
            value.unlink()

    def test_payload_requires_all_files_and_only_one_asset_per_role(self):
        value = self.put(self.payload, 'web/router/activate/assets/activation-12345678.js', '// duplicate')
        with self.assertRaises(ValueError):
            deploy.validate_payload(self.payload)
        value.unlink()
        (self.payload / 'api/node_health.py').unlink()
        with self.assertRaises(ValueError):
            deploy.validate_payload(self.payload)

    def test_source_symlink_and_payload_root_symlink_are_rejected(self):
        source = self.payload / 'api/node_health.py'
        source.unlink()
        source.symlink_to(self.config)
        with self.assertRaises(ValueError):
            deploy.validate_payload(self.payload)
        source.unlink()
        source.write_text('# module')
        alias = self.base / 'alias'
        alias.symlink_to(self.payload, target_is_directory=True)
        with self.assertRaises(ValueError):
            deploy.validate_payload(alias)

    def test_destination_symlink_cannot_overwrite_external_file(self):
        destination = self.previous / 'api/node_health.py'
        destination.symlink_to(self.config)
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertEqual(self.config.read_text(), 'preserve configuration')
        with self.assertRaises(ValueError):
            deploy.contained_destination(self.previous, '../escape')

    def test_station_manifest_and_bridge_fingerprint_are_enforced(self):
        (self.payload / self.archive).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'manifest'):
            deploy.validate_payload(self.payload)
        self.put(self.payload, self.bridge, '// changed')
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            deploy.validate_payload(self.payload)

    def test_route_and_startup_patches_are_idempotent_and_reject_ambiguous_registration(self):
        routes = (self.previous / 'api/routes/__init__.py').read_text()
        first = deploy.patch_routes(routes)
        self.assertEqual(deploy.patch_routes(first), first)
        with self.assertRaises(ValueError):
            deploy.patch_routes(first + 'api_router.include_router(mobile_account_router)\n')
        startup = (self.previous / 'api/server.py').read_text()
        first = deploy.patch_startup(startup)
        self.assertEqual(deploy.patch_startup(first), first)
        with self.assertRaises(ValueError):
            deploy.patch_startup(first.replace('expireAfterSeconds=0', 'expireAfterSeconds=999'))

    def test_missing_existing_native_bridge_does_not_rewrite_spa(self):
        self.put(self.previous, 'web/index.html', '<body>unexpected existing app</body>')
        with self.assertRaisesRegex(RuntimeError, 'SPA'):
            self.prepare()
        self.assertEqual((self.previous / 'web/index.html').read_text(), '<body>unexpected existing app</body>')

    def test_expected_current_guard_rejects_stale_operator_context(self):
        other = self.base / 'other'
        other.mkdir()
        with self.assertRaisesRegex(RuntimeError, 'Active release changed'):
            deploy.prepare(self.payload, other)

    def test_existing_and_previously_absent_configuration_drift_block_activation(self):
        self.environment.unlink()
        metadata = self.prepare()
        self.environment.write_text('new private configuration')
        with self.assertRaisesRegex(RuntimeError, 'configuration changed'):
            deploy.verify_state(metadata)
        self.environment.unlink()
        self.config.write_text('external nginx change')
        with self.assertRaisesRegex(RuntimeError, 'configuration changed'):
            deploy.verify_state(metadata)

    def test_source_or_candidate_drift_cannot_be_promoted(self):
        with patch.object(deploy, 'check_api', side_effect=lambda *args: self.put(self.payload, 'api/scheduler.py', '# changed during canary')):
            with self.assertRaisesRegex(RuntimeError, 'Source payload'):
                self.prepare()
        state = json.loads(next((self.base / 'state').glob('*.json')).read_text())
        self.assertEqual(state['status'], 'preparing')
        self.put(Path(state['target']), self.bridge, '// tampered candidate')
        with self.assertRaisesRegex(RuntimeError, 'candidate changed'):
            deploy.verify_state(state)

    def test_previous_release_drift_blocks_activation(self):
        metadata = self.prepare()
        self.put(self.previous, 'api/routes/auth.py', '# modified after preparation')
        with self.assertRaisesRegex(RuntimeError, 'Existing release file changed'):
            deploy.activate(metadata['tag'])

    def test_public_failure_restores_previous_release(self):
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

    def test_unconfirmed_rollback_is_explicit_and_retry_is_allowed(self):
        metadata = self.prepare()
        with patch.object(deploy, 'switch'), patch.object(deploy, 'wait_health', side_effect=RuntimeError('not healthy')):
            with self.assertRaisesRegex(RuntimeError, 'NOT confirmed'):
                deploy.restore_previous(metadata)
        self.assertEqual(metadata['status'], 'rollback_unconfirmed')
        with patch.object(deploy, 'switch'), patch.object(deploy, 'wait_health'), contextlib.redirect_stdout(io.StringIO()):
            deploy.rollback(metadata['tag'])
        self.assertEqual(json.loads(deploy.state_file(metadata['tag']).read_text())['status'], 'rolled_back')

    def test_canary_detects_lost_existing_http_method_and_unprotected_ingress(self):
        paths = {name: ['get'] for name in ('/api/admin/xray/domains/summary',
            '/api/infrastructure/status', '/api/infrastructure/probe-reports',
            '/api/mobile/v1/account', '/api/router/v1/account/routers', '/api/existing')}
        with patch.object(deploy, 'check_mobile_api', return_value=34), \
                patch.object(deploy, 'request', return_value=(401, b'', {})), \
                patch.object(deploy, 'schema_paths', return_value=paths):
            with self.assertRaisesRegex(RuntimeError, 'route disappeared'):
                CHECK_API('http://synthetic', {'/api/existing': ['get', 'post']})
            paths['/api/existing'].append('post')
            self.assertEqual(CHECK_API('http://synthetic', {'/api/existing': ['get', 'post']}), 44)
        with patch.object(deploy, 'check_mobile_api', return_value=34), \
                patch.object(deploy, 'request', return_value=(200, b'', {})):
            with self.assertRaisesRegex(RuntimeError, 'Authentication regression'):
                CHECK_API('http://synthetic', schema=False)


if __name__ == '__main__':
    unittest.main()
