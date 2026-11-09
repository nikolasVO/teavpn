"""Audited identity patches cannot replace unrelated or changed live code."""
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'deploy/teavpn'))
SPEC = importlib.util.spec_from_file_location('identity_deployment', ROOT / 'deploy/teavpn/deploy_customer_identity_release.py')
deploy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(deploy)


class CustomerIdentityDeploymentTests(unittest.TestCase):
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
        for name in deploy.REQUIRED:
            if name != deploy.NEW:
                self.put(self.previous, name, '# existing audited code for ' + name + '\n')
            self.put(self.payload, name, '# reviewed code for ' + name + '\n')
        self.put(self.previous, 'web/index.html', '<body>existing production SPA</body>')
        self.put(self.previous, 'api/services/billing.py', '# existing payment behavior\n')
        (self.previous / 'web/home.html').symlink_to('index.html')
        self.config = self.put(self.base, 'nginx', 'existing private config')
        self.manifest = {
            'schema': 1,
            'baseline': {name: None if name == deploy.NEW else deploy.sha(self.previous / name)
                         for name in deploy.REQUIRED},
            'payload': {name: deploy.sha(self.payload / name) for name in deploy.REQUIRED},
        }
        self.write_manifest()
        self.stack.enter_context(patch.multiple(deploy, CURRENT=self.current, RELEASES=self.previous.parent,
            STATE=self.base / 'state', PRESERVE_CONFIGS=(self.config,), ENVIRONMENT=str(self.base / 'no-env')))
        self.stack.enter_context(patch.object(deploy, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')))
        self.stack.enter_context(patch.object(deploy.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')))
        self.stack.enter_context(patch.object(deploy, 'check_api', return_value=24))
        self.stack.enter_context(patch.object(deploy.socket, 'socket'))

    @staticmethod
    def put(root, name, value):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)
        return path

    def write_manifest(self):
        self.put(self.payload, 'manifest.json', json.dumps(self.manifest))

    def prepare(self):
        with contextlib.redirect_stdout(io.StringIO()):
            deploy.prepare(self.payload, self.previous)
        return json.loads(next((self.base / 'state').glob('*.json')).read_text())

    def test_prepare_preserves_unrelated_live_files_and_symlinks_without_activation(self):
        before = deploy.tree_hashes(self.previous)
        metadata = self.prepare()
        target = Path(metadata['target'])
        for name in ('web/index.html', 'api/services/billing.py'):
            self.assertEqual(deploy.sha(target / name), before[name])
        self.assertEqual(deploy.symlinks(target), {'web/home.html': 'index.html'})
        self.assertEqual(deploy.tree_hashes(self.previous), before)
        self.assertEqual(self.current.resolve(), self.previous)
        self.assertFalse((target / 'manifest.json').exists())
        self.assertEqual(metadata['payload_files'], self.manifest['payload'])
        self.assertEqual(metadata['status'], 'candidate_passed')

    def test_changed_live_file_or_existing_helper_prevents_preparation(self):
        path = self.previous / 'api/routes/auth.py'
        original = path.read_text()
        path.write_text('# changed since audit')
        with self.assertRaisesRegex(RuntimeError, 'audited baseline'):
            self.prepare()
        path.write_text(original)
        self.put(self.previous, deploy.NEW, '# unexpectedly installed helper')
        with self.assertRaisesRegex(RuntimeError, 'already exists'):
            self.prepare()
        self.assertEqual(list(self.previous.parent.iterdir()), [self.previous])

    def test_payload_must_match_reviewed_digest_and_exact_allowlist(self):
        extra = self.put(self.payload, 'api/server.py', '# outside scope')
        with self.assertRaisesRegex(ValueError, 'payload files'):
            deploy.validate_payload(self.payload)
        extra.unlink()
        self.put(self.payload, 'api/routes/auth.py', '# changed since review')
        with self.assertRaisesRegex(ValueError, 'reviewed manifest'):
            deploy.validate_payload(self.payload)

    def test_manifest_cannot_omit_baseline_or_claim_existing_helper(self):
        digest = self.manifest['baseline'].pop('api/routes/auth.py')
        self.write_manifest()
        with self.assertRaises(ValueError):
            deploy.validate_payload(self.payload)
        self.manifest['baseline']['api/routes/auth.py'] = digest
        self.manifest['baseline'][deploy.NEW] = 'a' * 64
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, 'must be absent'):
            deploy.validate_payload(self.payload)

    def test_source_and_destination_symlinks_are_rejected(self):
        private = self.put(self.base, 'private', '# private fixture')
        source = self.payload / 'api/routes/auth.py'
        source.unlink()
        source.symlink_to(private)
        with self.assertRaisesRegex(ValueError, 'symlink'):
            deploy.validate_payload(self.payload)
        source.unlink()
        source.write_text('# reviewed code for api/routes/auth.py\n')
        destination = self.previous / 'api/routes/auth.py'
        destination.unlink()
        destination.symlink_to(private)
        with self.assertRaisesRegex(ValueError, 'symlink'):
            self.prepare()
        self.assertEqual(private.read_text(), '# private fixture')

    def test_changed_live_config_candidate_or_original_symlink_prevents_activation(self):
        metadata = self.prepare()
        self.config.write_text('external config change')
        with self.assertRaisesRegex(RuntimeError, 'configuration changed'):
            deploy.activate(metadata['tag'])
        self.config.write_text('existing private config')
        target = Path(metadata['target'])
        self.put(target, 'web/index.html', 'candidate changed')
        with self.assertRaisesRegex(RuntimeError, 'candidate changed'):
            deploy.activate(metadata['tag'])
        self.put(target, 'web/index.html', '<body>existing production SPA</body>')
        link = self.previous / 'web/home.html'
        link.unlink()
        link.symlink_to('different.html')
        with self.assertRaisesRegex(RuntimeError, 'Previous release changed'):
            deploy.activate(metadata['tag'])

    def test_public_auth_failure_rolls_back_and_records_result(self):
        metadata = self.prepare()
        switches = []
        with patch.object(deploy, 'switch', side_effect=lambda target: switches.append(target)), \
                patch.object(deploy, 'check_api', side_effect=[24, RuntimeError('public auth regression')]), \
                patch.object(deploy, 'wait_health') as health:
            with self.assertRaisesRegex(RuntimeError, 'previous release restored'):
                deploy.activate(metadata['tag'])
        self.assertEqual(switches, [Path(metadata['target']), self.previous])
        health.assert_called_once_with('http://127.0.0.1:8001')
        self.assertEqual(json.loads(deploy.state_file(metadata['tag']).read_text())['status'], 'rolled_back')

    def test_failed_rollback_health_is_explicit(self):
        metadata = self.prepare()
        with patch.object(deploy, 'switch'), patch.object(deploy, 'wait_health', side_effect=RuntimeError('offline')):
            with self.assertRaisesRegex(RuntimeError, 'NOT confirmed'):
                deploy.restore_previous(metadata)
        self.assertEqual(json.loads(deploy.state_file(metadata['tag']).read_text())['status'], 'rollback_unconfirmed')

    def test_modified_rollback_release_is_never_activated(self):
        metadata = self.prepare()
        self.put(self.previous, 'api/services/billing.py', '# modified after snapshot')
        with patch.object(deploy, 'switch') as switch:
            with self.assertRaisesRegex(RuntimeError, 'NOT confirmed'):
                deploy.restore_previous(metadata)
        switch.assert_not_called()
        self.assertEqual(json.loads(deploy.state_file(metadata['tag']).read_text())['status'], 'rollback_unconfirmed')

    def test_candidate_failure_stops_candidate_and_does_not_mark_passed(self):
        with patch.object(deploy, 'check_api', side_effect=RuntimeError('candidate auth regression')), \
                patch.object(deploy.subprocess, 'run') as stop:
            with self.assertRaisesRegex(RuntimeError, 'candidate auth regression'):
                self.prepare()
        self.assertEqual(self.current.resolve(), self.previous)
        stop.assert_called_once()
        metadata = json.loads(next((self.base / 'state').glob('*.json')).read_text())
        self.assertEqual(metadata['status'], 'preparing')
        with self.assertRaisesRegex(RuntimeError, 'Candidate or active release changed'):
            deploy.activate(metadata['tag'])


if __name__ == '__main__':
    unittest.main()
