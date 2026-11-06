"""Owner API release boundaries and rollback using only temporary files."""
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
SPEC = importlib.util.spec_from_file_location('owner_deployment', ROOT / 'deploy/teavpn/deploy_router_control_release.py')
deploy = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(deploy)


class OwnerDeploymentTests(unittest.TestCase):
    def setUp(self):
        self.stack=contextlib.ExitStack();self.addCleanup(self.stack.close)
        self.base=Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.previous=self.base/'releases/previous';self.previous.mkdir(parents=True)
        self.current=self.base/'current';self.current.symlink_to(self.previous)
        self.payload=self.base/'payload';self.payload.mkdir()
        self.put(self.previous,'api/routes/__init__.py','from .router_fleet import router as router_fleet_router\napi_router.include_router(router_fleet_router)\n# keep paid auth and xray\n')
        self.put(self.previous,'api/server.py','async def startup():\n    await ensure_fleet_indexes(db)\n    preserve_existing_jobs()\n')
        self.put(self.previous,'api/routes/auth.py','# existing login')
        self.put(self.previous,'web/index.html','<body>existing app</body>')
        self.put(self.previous,'web/assets/app.js','// existing /admin/xray')
        self.put(self.previous,'web/admin/routers/index.html','<body>existing fleet</body>')
        for name in deploy.REQUIRED:self.put(self.payload,name,'# synthetic owner API')
        self.config=self.base/'nginx';self.config.write_text('preserve fleet exact routes')
        self.stack.enter_context(patch.multiple(deploy,CURRENT=self.current,RELEASES=self.previous.parent,
            STATE=self.base/'state',PRESERVE_CONFIGS=(self.config,),ENVIRONMENT=str(self.base/'no-env')))
        self.stack.enter_context(patch.object(deploy,'run',return_value=subprocess.CompletedProcess([],0,'','')))
        self.stack.enter_context(patch.object(deploy.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'','')))
        self.stack.enter_context(patch.object(deploy,'check_api',return_value=20))
        self.stack.enter_context(patch.object(deploy,'check_admin_routes'))

    @staticmethod
    def put(root,name,text):
        path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text);return path

    def prepare(self):
        with contextlib.redirect_stdout(io.StringIO()):deploy.prepare(self.payload,self.previous)
        return json.loads(next((self.base/'state').glob('*.json')).read_text())

    def test_preparation_preserves_frontend_login_and_live_configuration(self):
        before=deploy.tree_hashes(self.previous);metadata=self.prepare();target=Path(metadata['target'])
        for name in ('web/index.html','web/assets/app.js','web/admin/routers/index.html','api/routes/auth.py'):
            self.assertEqual(deploy.sha(target/name),before[name])
        self.assertIn('preserve_existing_jobs()',(target/'api/server.py').read_text())
        self.assertEqual(self.current.resolve(),self.previous)
        self.assertEqual(self.config.read_text(),'preserve fleet exact routes')

    def test_web_or_auth_changes_are_rejected_from_owner_api_payload(self):
        for name in ('web/index.html','api/routes/auth.py'):
            path=self.put(self.payload,name,'unrelated replacement')
            with self.assertRaises(ValueError):deploy.validate_payload(self.payload)
            path.unlink()

    def test_symlink_payload_cannot_expose_private_file(self):
        victim=self.base/'private';victim.write_text('private fixture')
        path=self.payload/'api/services/router_control.py';path.unlink();path.symlink_to(victim)
        with self.assertRaises(ValueError):deploy.validate_payload(self.payload)

    def test_destination_symlink_cannot_overwrite_shared_code(self):
        victim=self.base/'shared.py';victim.write_text('preserve shared')
        link=self.previous/'api/services/router_control.py';link.parent.mkdir();link.symlink_to(victim)
        with self.assertRaises(ValueError):self.prepare()
        self.assertEqual(victim.read_text(),'preserve shared')

    def test_config_or_staged_code_change_after_checks_prevents_activation(self):
        metadata=self.prepare();self.config.write_text('changed externally')
        with self.assertRaises(RuntimeError):deploy.verify_state(metadata)
        self.config.write_text('preserve fleet exact routes')
        self.put(Path(metadata['target']),'api/services/router_control.py','changed after canary')
        with self.assertRaises(RuntimeError):deploy.verify_state(metadata)

    def test_failed_post_switch_check_restores_previous_api(self):
        metadata=self.prepare();switches=[]
        with patch.object(deploy,'switch',side_effect=lambda target:switches.append(target)), \
                patch.object(deploy,'request',side_effect=RuntimeError('synthetic public failure')), \
                patch.object(deploy,'wait_health') as health:
            with self.assertRaisesRegex(RuntimeError,'previous release restored'):deploy.activate(metadata['tag'])
        self.assertEqual(switches,[Path(metadata['target']),self.previous]);health.assert_called_once()
        self.assertEqual(json.loads(deploy.state_file(metadata['tag']).read_text())['status'],'rolled_back')

    def test_failed_rollback_health_is_explicit_and_can_retry_on_previous_release(self):
        metadata=self.prepare()
        with patch.object(deploy,'switch'),patch.object(deploy,'wait_health',side_effect=RuntimeError('unhealthy')):
            with self.assertRaisesRegex(RuntimeError,'NOT confirmed'):deploy.restore_previous(metadata)
        self.assertEqual(metadata['status'],'rollback_unconfirmed')
        with patch.object(deploy,'restore_previous') as restore,contextlib.redirect_stdout(io.StringIO()):deploy.rollback(metadata['tag'])
        restore.assert_called_once()


if __name__=='__main__':unittest.main()
