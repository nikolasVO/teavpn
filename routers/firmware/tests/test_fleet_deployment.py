"""Fleet release preservation and rollback, only local temp files/mock services."""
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
sys.path.insert(0, str(ROOT / "deploy/teavpn"))
SPEC = importlib.util.spec_from_file_location("fleet_deployment", ROOT / "deploy/teavpn/deploy_fleet_release.py")
deploy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(deploy)


class FleetDeploymentTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.base = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.previous = self.base / "releases/previous"
        self.previous.mkdir(parents=True)
        self.current = self.base / "current"; self.current.symlink_to(self.previous)
        self.payload = self.base / "payload"; self.payload.mkdir()
        self.put(self.previous, "api/routes/__init__.py", 'from .router_devices import router as router_devices_router\napi_router.include_router(router_devices_router)\n# live-extra-xray\n')
        self.put(self.previous, "api/server.py", 'async def startup():\n    await ensure_router_indexes(db)\n    keep_live_worker()\n')
        self.put(self.previous, "web/index.html", '<body><script src="/assets/existing.js"></script></body>')
        self.put(self.previous, "web/assets/existing.js", '// preserve live /admin/xray and all user routes')
        for relative in ("api/routes/router_fleet.py", "api/services/router_fleet.py", "api/services/router_support.py", "api/services/router_installation.py", "web/admin/routers/index.html"):
            self.put(self.payload, relative, '# synthetic fleet payload')
        self.put(self.payload, "web/admin/routers/assets/router-fleet-fixture.js", '// fixture')
        tools = self.payload / 'web/router-tools'; tools.mkdir(parents=True)
        archive = tools / 'temporary.zip'; archive.write_bytes(b'generic-test-station-archive')
        digest = deploy.sha(archive); filename = 'teavpn-station-' + digest[:16] + '.zip'; archive.rename(tools / filename)
        self.put(self.payload, 'web/router-tools/station-package.json', json.dumps({'filename': filename, 'url': '/router-tools/' + filename, 'sha256': digest, 'size': (tools / filename).stat().st_size}))
        navigation = b'// generic static navigation'
        import hashlib
        self.put(self.payload, 'web/router-tools/fleet-navigation-' + hashlib.sha256(navigation).hexdigest()[:16] + '.js', navigation.decode())
        self.config = self.base / 'service-config'
        self.config.write_text('server {\n    listen 127.0.0.1:8443 ssl;\n    root /opt/teavpn/current/web;\n    index index.html;\n    location /api { proxy_pass http://127.0.0.1:8001; }\n    location / { try_files $uri $uri/ /index.html; }\n}\n')
        self.stack.enter_context(patch.multiple(deploy, CURRENT=self.current, RELEASES=self.previous.parent,
            STATE=self.base / 'state', PRESERVE_CONFIGS=(self.config,), NGINX=self.config, ENVIRONMENT=str(self.base / 'no-env')))
        self.run = self.stack.enter_context(patch.object(deploy, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')))
        self.stack.enter_context(patch.object(deploy.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')))
        self.stack.enter_context(patch.object(deploy, 'check_api', return_value=15))

    @staticmethod
    def put(root, name, value):
        path = root / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_text(value); return path

    def prepare(self):
        with contextlib.redirect_stdout(io.StringIO()):
            deploy.prepare(self.payload, self.previous)
        return json.loads(next((self.base / 'state').glob('*.json')).read_text())

    def test_existing_spa_and_live_extra_routes_are_preserved(self):
        before = (self.previous / 'web/assets/existing.js').read_bytes()
        metadata = self.prepare(); target = Path(metadata['target'])
        self.assertEqual((target / 'web/assets/existing.js').read_bytes(), before)
        self.assertIn('live-extra-xray', (target / 'api/routes/__init__.py').read_text())
        self.assertIn('keep_live_worker()', (target / 'api/server.py').read_text())
        self.assertEqual(self.current.resolve(), self.previous)
        self.assertEqual(metadata['status'], 'candidate_passed')

    def test_current_ha_admin_routes_and_public_spa_are_preserved(self):
        text = '''server {
    root /opt/teavpn/current/web;
    location = /admin { root /opt/teavpn/current/web; try_files /legacy/index.html =404; }
    location = /admin/ { root /opt/teavpn/current/web; try_files /legacy/index.html =404; }
    location = /admin/routers { root /opt/teavpn/current/web; try_files /admin/routers/index.html =404; }
}
'''
        self.config.write_text(text)
        self.put(self.previous, 'web/legacy/index.html', '<body><script src="/legacy/assets/admin.js"></script></body>')
        public_before = (self.previous/'web/index.html').read_bytes()
        metadata = self.prepare(); target = Path(metadata['target'])
        self.assertEqual((target/'web/index.html').read_bytes(), public_before)
        self.assertIn('data-teavpn-fleet-navigation', (target/'web/legacy/index.html').read_text())
        self.assertEqual(self.config.read_text(), text)
        self.assertEqual(deploy.patch_nginx(text), text)
        def request(_base, url):
            self.assertNotEqual(url, '/', 'The independently deployed public site is not an API asset')
            relative = 'web/admin/routers/index.html' if url == '/admin/routers/' else 'web' + url
            return 200, (target/relative).read_bytes(), {}
        with patch.object(deploy, 'request', side_effect=request):
            deploy.check_web(target)
        with self.assertRaises(ValueError):
            deploy.patch_nginx(text.replace('try_files /legacy/index.html', 'try_files /unexpected.html', 1))

    def test_personal_images_or_unrelated_api_files_cannot_enter_payload(self):
        self.put(self.payload, 'api/routes/auth.py', '# unrelated auth replacement')
        with self.assertRaises(ValueError): self.prepare()
        self.assertEqual(self.current.resolve(), self.previous)

    def test_existing_destination_symlink_cannot_escape_candidate(self):
        victim = self.base / 'shared.py'; victim.write_text('keep secret shared file')
        target = self.previous / 'api/services/router_fleet.py'; target.parent.mkdir(parents=True)
        target.symlink_to(victim)
        with self.assertRaises(ValueError): self.prepare()
        self.assertEqual(victim.read_text(), 'keep secret shared file')

    def test_changed_station_archive_is_rejected(self):
        archive = next((self.payload / 'web/router-tools').glob('*.zip')); archive.write_bytes(b'changed')
        with self.assertRaises(ValueError): self.prepare()

    def test_staged_code_and_live_service_config_cannot_change_after_checks(self):
        metadata = self.prepare()
        (Path(metadata['target']) / 'api/server.py').write_text('# changed after audit')
        with self.assertRaises(RuntimeError): deploy.verify_state(metadata)
        self.config.write_text('different service')
        with self.assertRaises(RuntimeError): deploy.verify_state(metadata)

    def test_bootstrap_patch_is_bounded_and_does_not_duplicate(self):
        original = '<body><script src="/assets/existing.js"></script></body>'
        filename = 'fleet-navigation-' + 'a' * 16 + '.js'
        first = deploy.patch_navigation(original, filename)
        self.assertEqual(deploy.patch_navigation(first, filename), first)
        self.assertEqual(first.count('data-teavpn-fleet-navigation'), 1)
        with self.assertRaises(ValueError): deploy.patch_navigation(original, '../bad.js')
        with self.assertRaises(ValueError): deploy.patch_navigation('<body></body></body>', filename)

    def test_exact_nginx_routes_preserve_api_and_spa_and_are_idempotent(self):
        original = self.config.read_text()
        patched = deploy.patch_nginx(original)
        self.assertEqual(patched.replace(deploy.ROUTING, ''), original)
        self.assertEqual(deploy.patch_nginx(patched), patched)
        self.assertEqual(patched.count('location = '), 3)
        with self.assertRaises(ValueError): deploy.patch_nginx(original.replace('8443', '9443'))
        with self.assertRaises(ValueError): deploy.patch_nginx(original + '\nlocation = /admin {}')

    def test_route_patch_has_a_private_backup_and_can_restore_exact_bytes(self):
        metadata = self.prepare(); original = self.config.read_bytes()
        deploy.install_routes(metadata)
        self.assertIn(deploy.ROUTING, self.config.read_text())
        self.assertEqual(metadata['configs'][str(self.config)], deploy.sha(self.config))
        self.assertEqual(Path(metadata['routing']['backup']).stat().st_mode & 0o777, 0o600)
        deploy.restore_routes(metadata)
        self.assertEqual(self.config.read_bytes(), original)
        self.assertTrue(metadata['routing']['restored'])

    def test_invalid_nginx_candidate_restores_original_without_touching_release(self):
        metadata = self.prepare(); original = self.config.read_bytes()
        with patch.object(deploy, 'run', side_effect=[RuntimeError('synthetic nginx -t failure'), None, None]):
            with self.assertRaises(RuntimeError): deploy.install_routes(metadata)
        self.assertEqual(self.config.read_bytes(), original)
        self.assertEqual(self.current.resolve(), self.previous)

    def test_failed_restore_reload_can_be_retried_when_original_file_is_already_restored(self):
        metadata = self.prepare(); original = self.config.read_bytes()
        deploy.install_routes(metadata)
        with patch.object(deploy, 'run', side_effect=RuntimeError('synthetic reload failure')):
            with self.assertRaises(RuntimeError): deploy.restore_routes(metadata)
        self.assertEqual(self.config.read_bytes(), original)
        self.assertFalse(metadata['routing']['restored'])
        deploy.restore_routes(metadata)
        self.assertTrue(metadata['routing']['restored'])

    def test_nginx_recovery_error_never_prevents_previous_api_release_switch(self):
        metadata = self.prepare(); switches=[]
        with patch.object(deploy, 'restore_routes', side_effect=RuntimeError('synthetic reload failure')), \
                patch.object(deploy, 'switch', side_effect=lambda target: switches.append(target)), \
                patch.object(deploy, 'wait_health'):
            with self.assertRaisesRegex(RuntimeError, 'not fully confirmed'): deploy.restore_previous(metadata)
        self.assertEqual(switches, [Path(metadata['previous'])])
        self.assertEqual(metadata['status'], 'rollback_unconfirmed')

    def test_incomplete_rollback_can_retry_after_previous_api_has_already_been_restored(self):
        metadata = self.prepare(); metadata['status']='rollback_unconfirmed'
        deploy.write_json(deploy.state_file(metadata['tag']), metadata)
        with patch.object(deploy, 'restore_previous') as restore, contextlib.redirect_stdout(io.StringIO()):
            deploy.rollback(metadata['tag'])
        restore.assert_called_once()

    def test_repeated_repair_health_failure_never_removes_existing_working_routes(self):
        metadata = self.prepare(); deploy.install_routes(metadata)
        metadata['status']='active'; deploy.write_json(deploy.state_file(metadata['tag']), metadata)
        self.current.unlink();self.current.symlink_to(metadata['target'])
        with patch.object(deploy, 'check_admin_routes', side_effect=RuntimeError('transient network failure')), \
                patch.object(deploy, 'restore_routes') as restore:
            with self.assertRaises(RuntimeError): deploy.repair_routes(metadata['tag'])
        restore.assert_not_called()
        self.assertIn(deploy.ROUTING, self.config.read_text())

    def test_failed_config_promotion_removes_only_its_own_temporary_file(self):
        original=self.config.read_bytes()
        stale=self.config.with_name(self.config.name+'.fleet-new');stale.write_text('stale unrelated attempt')
        with patch.object(deploy.os, 'replace', side_effect=OSError('synthetic atomic promotion error')):
            with self.assertRaises(OSError):deploy.replace_config(self.config,'candidate')
        self.assertEqual(self.config.read_bytes(),original)
        self.assertTrue(stale.exists())
        self.assertEqual(list(self.config.parent.glob('.'+self.config.name+'.fleet-*')),[])

    def test_admin_entry_checks_include_both_legacy_directory_paths_and_fleet_without_slash(self):
        metadata = self.prepare(); target = Path(metadata['target'])
        seen=[]
        class Response:
            status=200
            def __init__(self, value): self.value=value
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, limit): return self.value
        def request(request, **kwargs):
            path=request.full_url.removeprefix(deploy.PUBLIC)
            seen.append(path)
            source=target / ('web/admin/routers/index.html' if path=='/admin/routers' else 'web/index.html')
            return Response(source.read_bytes())
        from unittest.mock import Mock
        opener=Mock();opener.open.side_effect=request
        with patch.object(deploy.urllib.request, 'build_opener', return_value=opener): deploy.check_admin_routes(target)
        self.assertEqual(seen, ['/admin', '/admin/', '/admin/routers'])

    def test_admin_directory_redirect_is_retried_but_never_accepted(self):
        metadata = self.prepare()
        from unittest.mock import Mock
        from urllib.error import HTTPError
        opener=Mock()
        opener.open.side_effect=HTTPError(deploy.PUBLIC+'/admin', 301, 'Moved', {'Location':deploy.PUBLIC+':8443/admin/'}, None)
        with patch.object(deploy.urllib.request, 'build_opener', return_value=opener), patch.object(deploy.time, 'sleep'):
            with self.assertRaisesRegex(RuntimeError, 'Admin entry route failed: /admin'):
                deploy.check_admin_routes(Path(metadata['target']))
        self.assertEqual(opener.open.call_count, 10)

    def test_failed_activation_restores_previous_and_verifies_it(self):
        metadata = self.prepare(); switches = []
        with patch.object(deploy, 'switch', side_effect=lambda target: switches.append(target)), \
                patch.object(deploy, 'check_web', side_effect=RuntimeError('synthetic asset failure')), \
                patch.object(deploy, 'wait_health') as health:
            with self.assertRaisesRegex(RuntimeError, 'previous release restored'):
                deploy.activate(metadata['tag'])
        self.assertEqual(switches, [Path(metadata['target']), self.previous])
        health.assert_called_once()
        self.assertEqual(json.loads(deploy.state_file(metadata['tag']).read_text())['status'], 'rolled_back')

    def test_rollback_failure_is_never_reported_restored(self):
        metadata = self.prepare()
        with patch.object(deploy, 'switch'), patch.object(deploy, 'check_web', side_effect=RuntimeError('asset failure')), \
                patch.object(deploy, 'wait_health', side_effect=RuntimeError('rollback unavailable')):
            with self.assertRaisesRegex(RuntimeError, 'NOT confirmed'): deploy.activate(metadata['tag'])
        self.assertEqual(json.loads(deploy.state_file(metadata['tag']).read_text())['status'], 'rollback_unconfirmed')


if __name__ == '__main__': unittest.main()
