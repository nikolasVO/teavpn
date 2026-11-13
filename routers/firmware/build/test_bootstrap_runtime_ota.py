"""Generic bootstrap preparation/inspection never writes a router or uses a pilot."""
import base64
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SOURCE = Path(__file__).with_name('bootstrap_runtime_ota.py')
SPEC = importlib.util.spec_from_file_location('bootstrap_ota', SOURCE)
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)
UUID = '922c3864-aab2-4c5c-b343-d62ddc157136'
PIN = 'SHA256:' + 'A' * 43


class BootstrapOTATests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.base = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.bundle = self.base / 'bundle'
        self.key = self.base / 'public.pub'
        self.key.write_bytes(b'untrusted comment: fixture public key\n' + base64.b64encode(b'Ed' + b'fixture1' + b'P' * 32) + b'\n')
        self.sources = []
        for index, target in enumerate(('/usr/libexec/teavpn-ota/updater.py', '/etc/init.d/teavpn-ota',
                '/etc/init.d/teavpn', '/usr/lib/teavpn/controller.uc', '/www/cgi-bin/teavpn', '/usr/libexec/teavpn-ota/launch')):
            source = self.base / ('source-' + str(index))
            source.write_bytes(b'# reviewed fixture\n')
            self.sources.append((target, source))
        self.stack.enter_context(patch.object(bootstrap, 'source_files', return_value=self.sources))

    def prepare(self):
        return bootstrap.prepare(self.bundle, self.key, 'test')

    def test_generic_bundle_has_public_key_recovery_ui_contract_and_no_identity(self):
        value = self.prepare()
        self.assertFalse(value['installation_supported'])
        self.assertEqual(value['kind'], 'trusted-baseline-review')
        text = (self.bundle / 'manifest.json').read_text()
        self.assertNotIn('bee945', text)
        self.assertNotIn('device_id', text)
        self.assertTrue(all(path.stat().st_mode & 0o077 == 0 for path in self.bundle.iterdir()))
        copied = (self.bundle / 'bootstrap_runtime_ota.py').read_text()
        self.assertIn('remote_preflight', copied)
        self.assertIn('LEGACY_BASELINE_MIGRATION_REQUIRED', (self.bundle / 'READ-ME.txt').read_text())
        self.assertEqual(bootstrap.load_bundle(self.bundle), value)
        self.assertEqual(next(record for record in value['files'] if record['target'] == '/usr/libexec/teavpn-ota/launch')['mode'], 0o755)

    def test_supervisor_cannot_be_omitted_from_review_kit(self):
        self.prepare()
        path = self.bundle / 'manifest.json'
        value = json.loads(path.read_text())
        value['files'] = [record for record in value['files'] if record['target'] != '/usr/libexec/teavpn-ota/launch']
        path.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, 'INCOMPLETE_BASELINE'):
            bootstrap.load_bundle(self.bundle)

    def test_private_key_and_invalid_public_key_are_rejected(self):
        for raw in (b'-----BEGIN PRIVATE KEY-----\nprivatefixture', b'untrusted comment: key\ninvalidbase64\n',
                    b'untrusted comment: key\n' + base64.b64encode(b'Ed' + b'P' * 40) + b'\nextra'):
            self.key.write_bytes(raw)
            with self.assertRaises(ValueError):
                self.prepare()

    def test_tampered_payload_manifest_paths_and_missing_recovery_are_rejected(self):
        self.prepare()
        first = self.bundle / 'payload-0'
        before = first.read_bytes()
        first.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            bootstrap.load_bundle(self.bundle)
        first.write_bytes(before)
        path = self.bundle / 'manifest.json'
        value = json.loads(path.read_text())
        value['files'][0]['target'] = '/etc/shadow'
        path.write_text(json.dumps(value))
        with self.assertRaises(ValueError):
            bootstrap.load_bundle(self.bundle)
        self.prepare()
        value = json.loads(path.read_text())
        value['files'] = value['files'][1:]
        path.write_text(json.dumps(value))
        with self.assertRaises(ValueError):
            bootstrap.load_bundle(self.bundle)

    def test_rejects_source_symlinks_and_unpaired_native(self):
        victim = self.base / 'victim'
        victim.write_bytes(b'keep')
        source = self.sources[0][1]
        source.unlink()
        source.symlink_to(victim)
        with self.assertRaises(ValueError):
            self.prepare()
        source.unlink()
        source.write_bytes(b'# fixture')
        self.sources.append(('/usr/sbin/teavpnd', source))
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertEqual(victim.read_bytes(), b'keep')

    def test_explicit_private_ipv4_fingerprint_and_uuid_are_required(self):
        for host in ('192.168.32.1', '10.0.0.1', '172.16.0.1'):
            bootstrap.validate_target(host, PIN, UUID)
        for host in ('8.8.8.8', '127.0.0.1', '169.254.1.2', 'router.local', '::1', '100.64.1.1'):
            with self.subTest(host=host), self.assertRaises(ValueError):
                bootstrap.validate_target(host, PIN, UUID)
        for fingerprint, device_id in (('unknown', UUID), (PIN, 'pilot'), (PIN, UUID.upper())):
            with self.assertRaises(ValueError):
                bootstrap.validate_target('192.168.32.1', fingerprint, device_id)

    def test_password_is_never_read_before_host_key_match(self):
        key = Mock()
        key.asbytes.return_value = b'wrong SSH key'
        transport = Mock()
        transport.get_remote_server_key.return_value = key
        paramiko = Mock()
        paramiko.Transport.return_value = transport
        with patch.dict(sys.modules, {'paramiko': paramiko}), patch.object(bootstrap.socket, 'create_connection'), \
                patch.object(bootstrap, 'password_from') as read_password:
            with self.assertRaisesRegex(ValueError, 'SSH_HOSTKEY_MISMATCH'):
                bootstrap.connect('192.168.32.1', PIN, UUID)
            read_password.assert_not_called()
            transport.auth_password.assert_not_called()
            transport.close.assert_called_once()

    def test_card_must_be_private_and_never_bundled(self):
        card = self.base / 'ACCESS.txt'
        card.write_text('Пароль панели / SSH: private-fixture-never-printed\n')
        card.chmod(0o644)
        with self.assertRaises(ValueError):
            bootstrap.password_from(card)
        card.chmod(0o600)
        self.assertEqual(bootstrap.password_from(card), 'private-fixture-never-printed')
        self.prepare()
        self.assertFalse(any(b'private-fixture-never-printed' in path.read_bytes() for path in self.bundle.iterdir()))

    def preflight(self, *, legacy=False, wrong_device=False, wrong_board=False, missing=False, modules=False):
        board = {'board_name': 'other-board' if wrong_board else 'xiaomi,mi-router-ax3000t',
                 'rootfs_type': 'squashfs', 'release': {'version': '25.12.6'}}
        files = {'/etc/teavpn/device.json': json.dumps({'id': 'other' if wrong_device else UUID, 'access_token': 'private-fixture'}),
                 '/etc/init.d/teavpn': 'old python daemon' if legacy else '/usr/bin/ucode -S controller.uc'}
        def read(path, *args, **kwargs):
            return files.get(str(path), '{}')
        def exists(path):
            return str(path) not in ('/etc/teavpn/fleet.json',) and not (legacy and str(path).endswith('controller.uc'))
        def command(argv, **kwargs):
            if argv[0] == 'ubus':
                return subprocess.CompletedProcess(argv, 0, json.dumps(board).encode(), b'')
            self.assertEqual(argv[0], 'ucode')
            return subprocess.CompletedProcess(argv, 1 if modules else 0, b'', b'')
        with patch.object(Path, 'read_text', read), patch.object(Path, 'is_file', exists), \
                patch.object(Path, 'exists', exists), patch.object(Path, 'is_symlink', return_value=False), \
                patch('shutil.which', side_effect=lambda name: None if missing and name == 'usign' else '/usr/bin/' + name), \
                patch('subprocess.run', side_effect=command) as calls:
            result = bootstrap.remote_preflight(UUID)
        self.assertTrue(all(call.args[0][0] in ('ubus', 'ucode') for call in calls.call_args_list))
        return result

    def test_legacy_investor_firmware_is_rejected_without_mutation(self):
        value = self.preflight(legacy=True)
        self.assertFalse(value['ready_for_ota_bootstrap'])
        self.assertEqual(value['code'], 'LEGACY_BASELINE_MIGRATION_REQUIRED')
        self.assertFalse(value['router_modified'])

    def test_supported_baseline_reports_separate_enrollment_requirement(self):
        value = self.preflight()
        self.assertEqual(value['code'], 'CURRENT_BASELINE_READY')
        self.assertTrue(value['ready_for_ota_bootstrap'])
        self.assertTrue(value['one_time_admin_enrollment_required'])
        self.assertFalse(value['automatic_installation_started'])

    def test_identity_board_and_missing_packages_fail_before_any_install(self):
        for arguments, code in (({'wrong_device': True}, 'DEVICE_ID_MISMATCH'),
                ({'wrong_board': True}, 'UNSUPPORTED_BOARD_OR_OPENWRT'),
                ({'missing': True}, 'BASELINE_PACKAGES_MISSING'), ({'modules': True}, 'BASELINE_UCODE_MODULES_MISSING')):
            with self.subTest(code=code):
                value = self.preflight(**arguments)
                self.assertEqual(value['code'], code)
                self.assertFalse(value['router_modified'])

    def test_cli_prepare_is_offline_and_apply_action_does_not_exist(self):
        with patch.object(bootstrap, 'connect', side_effect=AssertionError('Preparation must be offline')), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(bootstrap.main(['--prepare', '--bundle', str(self.bundle), '--public-key', str(self.key), '--key-id', 'test']), 0)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            bootstrap.main(['--apply', '--bundle', str(self.bundle)])


if __name__ == '__main__':
    unittest.main()
