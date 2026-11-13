"""Transactional legacy migration against a synthetic router filesystem.

These test durable interruption at every write/link boundary, including recovery
itself; they don't pretend that successful init ACKs verify a live router.
"""
import base64
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('legacy_migration', Path(__file__).with_name('legacy_runtime_migration.py'))
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)
UUID = '24473a19-3996-42a6-879c-49eb2a01c0f2'

class PowerCut(BaseException):
    pass

class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.base = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.stack.enter_context(patch.object(m, 'ROOT', self.base))
        self.bundle = self.base / 'etc/teavpn/bootstrap-incoming-0123456789abcdef'
        self.bundle.mkdir(parents=True)
        self.rc = self.base / 'etc/rc.d'
        self.rc.mkdir(parents=True)
        self.config = self.base / 'etc/config'
        self.config.mkdir()
        for name in ('network', 'wireless', 'dhcp', 'firewall', 'uhttpd', 'custom'):
            (self.config / name).write_bytes(('private original ' + name).encode())
        (self.base / 'proc').mkdir()
        self.put('/etc/teavpn/device.json', json.dumps({'id': UUID, 'access_token': 'private-device-key'}).encode(), 0o600)
        self.put('/etc/teavpn/settings.json', b'{"enabled":true,"country":"de"}', 0o600)
        self.put('/etc/teavpn/defaults.json', b'{"website_url":"https://example.org"}', 0o600)
        self.put('/etc/shadow', b'private-password-hash', 0o600)
        self.put('/sys/class/net/br-lan/address', b'12:34:56:78:9a:bc\n')
        self.old_init = b'#!/bin/sh /etc/rc.common\n# original legacy Python service\n'
        self.put('/etc/init.d/teavpn', self.old_init, 0o755)
        self.put('/usr/lib/teavpn/engine.py', b'# original legacy engine\n')
        (self.rc / 'S18teavpn').symlink_to('../init.d/teavpn')
        (self.rc / 'K89teavpn').symlink_to('../init.d/teavpn')
        self.original_links = m.links()
        self.original = m.fingerprints(m.protected_paths())
        self.board = {'board_name': m.BOARD, 'rootfs_type': 'squashfs', 'release': {'version': m.OPENWRT}}
        self.command_calls = []
        def run(argv, **kwargs):
            self.command_calls.append(argv)
            output = json.dumps(self.board).encode() if argv == ['ubus', 'call', 'system', 'board'] else b''
            return subprocess.CompletedProcess(argv, 0, output, b'')
        self.stack.enter_context(patch.object(m, 'run', side_effect=run))
        self.stack.enter_context(patch.object(m.shutil, 'which', side_effect=lambda name: '/usr/bin/' + name))
        self.stack.enter_context(patch.object(m.shutil, 'disk_usage', return_value=type('Usage', (), {'free': 64 * 1024 * 1024})()))
        self.stack.enter_context(patch.object(m, 'local_health', return_value=True))
        targets = sorted(m.SUPPORT | {'/usr/lib/teavpn/' + name for name in m.LIB} |
            {'/etc/teavpn/ota-keys/stable.pub', '/www/teavpn/index.html', '/www/teavpn/assets/index-fixture.js'})
        records = []
        for index, target in enumerate(targets):
            raw = b'# reviewed candidate\n'
            if target.startswith('/etc/init.d/'):
                raw = b'#!/bin/sh /etc/rc.common\n# reviewed candidate\n'
            elif target.endswith('.uc'):
                raw = b'#!/usr/bin/ucode\n// reviewed candidate\n'
            elif target.endswith('.pub'):
                raw = b'untrusted comment: fixture public key\n' + base64.b64encode(b'Ed' + b'12345678' + b'p' * 32) + b'\n'
            elif target.endswith('index.html'):
                raw = b'<script src="./assets/index-fixture.js"></script>'
            mode = m.expected_mode(target)
            name = 'payload-' + str(index)
            (self.bundle / name).write_bytes(raw)
            records.append({'target': target, 'file': name, 'size': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(), 'mode': mode})
        self.manifest = {'format': 1, 'kind': 'trusted-baseline-review', 'board': m.BOARD, 'openwrt': m.OPENWRT,
            'key_id': 'stable', 'installation_supported': False, 'files': records}
        self.save_manifest()

    def save_manifest(self):
        (self.bundle / 'manifest.json').write_text(json.dumps(self.manifest))

    def put(self, name, data, mode=0o644):
        path = self.base / name.lstrip('/')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(mode)

    def apply(self):
        return m.apply(self.bundle, UUID)

    def assert_original(self):
        self.assertEqual(m.fingerprints(m.protected_paths()), self.original)
        self.assertEqual((self.base / 'etc/init.d/teavpn').read_bytes(), self.old_init)
        self.assertEqual((self.base / 'usr/lib/teavpn/engine.py').read_bytes(), b'# original legacy engine\n')
        self.assertFalse((self.base / 'usr/lib/teavpn/controller.uc').exists())
        self.assertEqual(m.links(), self.original_links)
        self.assertFalse((self.base / 'etc/teavpn/ota/maintenance').exists())

    def test_plan_verifies_identity_without_modifying_runtime_and_no_secrets(self):
        result = m.plan(self.bundle, UUID)
        self.assertEqual(result['state'], 'ready')
        self.assertEqual(result['mac'], '12:34:56:78:9a:bc')
        self.assertFalse(result['networkLayoutChanged'])
        self.assertNotIn('private-device-key', json.dumps(result))
        self.assertNotIn('private-password-hash', json.dumps(result))
        self.assertEqual((self.base / 'etc/init.d/teavpn').read_bytes(), self.old_init)
        self.assertFalse(m.directory().exists())
        self.assertTrue(all(call[0] in ('ubus', 'ucode', '/bin/ash') for call in self.command_calls))

    def test_happy_path_preserves_all_uci_and_credentials_and_enables_boot_services(self):
        result = self.apply()
        self.assertEqual(result['state'], 'healthy')
        self.assertEqual(m.fingerprints(m.protected_paths()), self.original)
        self.assertTrue((self.rc / 'S15teavpn-bootstrap-recovery').is_symlink())
        for service, start in m.STARTS.items():
            if service != 'teavpnd':
                self.assertTrue((self.rc / ('S%02d%s' % (start, service))).is_symlink())
        self.assertFalse(any('uci' in argv or 'wifi' in argv or 'sysupgrade' in argv for argv in self.command_calls))
        self.assertNotIn('/etc/uci-defaults/91-teavpn-portal', [argv[0] for argv in self.command_calls])
        self.assertFalse((self.base / 'etc/teavpn/ota/maintenance').exists())
        self.assertEqual(m.recover()['state'], 'healthy')
        self.assertEqual(self.apply()['state'], 'healthy')

    def test_wrong_uuid_board_version_packages_and_active_enrollment_fail_before_mutation(self):
        for board in ({**self.board, 'board_name': 'wrong'}, {**self.board, 'release': {'version': 'other'}}):
            self.board = board
            with self.assertRaises(m.MigrationError):
                self.apply()
            self.assert_original()
        self.board = {'board_name': m.BOARD, 'rootfs_type': 'squashfs', 'release': {'version': m.OPENWRT}}
        with self.assertRaises(m.MigrationError):
            m.apply(self.bundle, '922c3864-aab2-4c5c-b343-d62ddc157136')
        with patch.object(m.shutil, 'which', return_value=None), self.assertRaises(m.MigrationError):
            self.apply()
        self.put('/etc/teavpn/fleet.json', b'{"agent_token":"already-managed"}', 0o600)
        with self.assertRaisesRegex(m.MigrationError, 'EXISTING_MANAGEMENT'):
            self.apply()
        self.assertFalse((self.base / 'usr/lib/teavpn/controller.uc').exists())

    def test_tampered_payload_path_missing_dependencies_and_ui_references_rejected(self):
        item = self.manifest['files'][0]
        original = dict(item)
        (self.bundle / item['file']).write_bytes(b'tampered')
        with self.assertRaises(m.MigrationError):
            m.plan(self.bundle, UUID)
        item['target'] = '/etc/shadow'
        self.save_manifest()
        with self.assertRaises(m.MigrationError):
            m.load_bundle(self.bundle)
        item.update(original)
        (self.bundle / item['file']).write_bytes(b'# reviewed candidate\n')
        self.manifest['files'] = [x for x in self.manifest['files'] if x['target'] != '/usr/libexec/teavpn-ota/launch']
        self.save_manifest()
        with self.assertRaises(m.MigrationError):
            m.load_bundle(self.bundle)
        self.assert_original()

    def test_failed_health_restores_old_generation_modes_and_boot_links(self):
        with patch.object(m, 'local_health', return_value=False):
            self.assertEqual(self.apply()['state'], 'rolled_back')
        self.assert_original()
        self.assertEqual((self.base / 'etc/init.d/teavpn').stat().st_mode & 0o777, 0o755)
        self.assertEqual((self.base / 'etc/shadow').stat().st_mode & 0o777, 0o600)

    def test_unexpected_settings_mutation_is_restored_on_rollback(self):
        def health(*args):
            (self.base / 'etc/teavpn/settings.json').write_bytes(b'{"enabled":false}')
            return True
        with patch.object(m, 'local_health', side_effect=health):
            result = self.apply()
        self.assertEqual(result['state'], 'rolled_back')
        self.assertEqual(result['errorCode'], 'PROTECTED_SETTINGS_CHANGED')
        self.assert_original()

    def test_candidate_compilation_does_not_run_imported_code(self):
        m.plan(self.bundle, UUID)
        commands = [call for call in self.command_calls if call[0] == 'ucode']
        self.assertTrue(commands)
        self.assertTrue(all('-c' in argv for argv in commands))
        self.assertFalse((self.bundle / 'check/controller.uc').read_bytes().startswith(b'#!'))
        self.assertIn("from './state.uc'", (self.bundle / 'check/_verify.uc').read_text())

    def test_symlink_destination_and_unsafe_service_link_rejected(self):
        target = self.base / 'usr/lib/teavpn/engine.py'
        target.unlink()
        target.symlink_to(self.base / 'etc/shadow')
        with self.assertRaises(m.MigrationError):
            self.apply()
        self.assertEqual((self.base / 'etc/shadow').read_bytes(), b'private-password-hash')
        target.unlink()
        target.write_bytes(b'# original legacy engine\n')
        (self.rc / 'S18teavpn').unlink()
        (self.rc / 'S18teavpn').symlink_to('/etc/shadow')
        with self.assertRaises(m.MigrationError):
            self.apply()

    def test_boot_recovery_precedes_first_live_write(self):
        labels = []
        with patch.object(m, 'boundary', side_effect=labels.append):
            self.apply()
        self.assertLess(labels.index('boot-link:durable'), labels.index('journal-installing:durable'))
        self.assertLess(labels.index('journal-installing:durable'), next(i for i, x in enumerate(labels) if x.startswith('install-')))
        self.assertIn(b'START=15', m.BOOT_HOOK)
        self.assertNotIn(b'network', m.BOOT_HOOK)

    def test_power_loss_after_replacement_recovers_idempotently_on_boot(self):
        def cut(label):
            if label == 'install-4:durable':
                raise PowerCut()
        with patch.object(m, 'boundary', side_effect=cut), self.assertRaises(PowerCut):
            self.apply()
        self.assertEqual(m.status()['state'], 'installing')
        self.assertEqual(m.recover()['state'], 'rolled_back')
        self.assert_original()
        self.assertEqual(m.recover()['state'], 'rolled_back')

    def test_cut_during_recovery_can_be_recovered_again(self):
        with patch.object(m, 'local_health', side_effect=PowerCut()), self.assertRaises(PowerCut):
            self.apply()
        def cut(label):
            if label == 'restore-3:durable':
                raise PowerCut()
        with patch.object(m, 'boundary', side_effect=cut), self.assertRaises(PowerCut):
            m.recover()
        self.assertEqual(m.recover()['state'], 'rolled_back')
        self.assert_original()

    def test_corrupt_backup_blocks_recovery_before_any_live_write(self):
        with patch.object(m, 'local_health', side_effect=PowerCut()), self.assertRaises(PowerCut):
            self.apply()
        journal = m.json_read(m.directory() / 'journal.json')
        index = next(i for i, item in enumerate(journal['prior']) if item['exists'])
        (m.directory() / 'backups' / str(index)).write_bytes(b'corrupted')
        before = (self.base / 'etc/init.d/teavpn').read_bytes()
        with self.assertRaises(m.MigrationError):
            m.recover()
        self.assertEqual((self.base / 'etc/init.d/teavpn').read_bytes(), before)
        self.assertTrue((m.directory() / 'pending').is_file())
        self.assertIn(m.INIT_GUARD, before)

    def test_init_guard_refuses_failed_recovery_and_allows_own_health_start(self):
        pending = m.directory() / 'pending'
        pending.parent.mkdir(parents=True, exist_ok=True)
        pending.write_bytes(b'bootstrap\n')
        guard = m.INIT_GUARD.decode().replace('/etc/teavpn/bootstrap-migration/pending', str(pending))
        guard = guard.replace('/usr/bin/python3 /etc/teavpn/bootstrap-migration/migration.py recover --restart', '/bin/false')
        script = guard + '\nprintf reached-start\n'
        denied = subprocess.run(['/bin/sh', '-c', script], capture_output=True, env={})
        self.assertEqual(denied.returncode, 1)
        self.assertEqual(denied.stdout, b'')
        allowed = subprocess.run(['/bin/sh', '-c', script], capture_output=True, env={'TEAVPN_BOOTSTRAP_HEALTH': '1'})
        self.assertEqual(allowed.returncode, 0)
        self.assertEqual(allowed.stdout, b'reached-start')

    def test_recovery_never_clears_another_runtime_update_barrier(self):
        self.apply()
        marker = self.base / 'etc/teavpn/ota/maintenance'
        marker.write_bytes(b'active-runtime-update\n')
        self.assertEqual(m.recover()['state'], 'healthy')
        self.assertEqual(marker.read_bytes(), b'active-runtime-update\n')

    def test_kernel_identity_symlink_is_read_but_mutable_target_symlink_is_not(self):
        actual = self.base / 'sys/devices/virtual/net/br-lan'
        actual.mkdir(parents=True)
        (actual / 'address').write_bytes(b'12:34:56:78:9a:bc\n')
        iface = self.base / 'sys/class/net/br-lan'
        (iface / 'address').unlink()
        iface.rmdir()
        iface.symlink_to(actual)
        self.assertEqual(m.identity(UUID)['mac'], '12:34:56:78:9a:bc')

    def test_memory_pressure_defers_before_compilation(self):
        self.put('/proc/meminfo', b'MemAvailable:       4096 kB\n')
        with self.assertRaisesRegex(m.MigrationError, 'INSUFFICIENT_FREE_RAM'):
            m.plan(self.bundle, UUID)
        self.assertFalse((self.bundle / 'check').exists())

    def test_native_binary_requires_matching_architecture_metadata_and_boot_health(self):
        binary = bytearray(64)
        binary[:6] = b'\x7fELF\x02\x01'
        binary[18:20] = b'\xb7\x00'
        metadata = {'protocol': 1, 'platform': {'openwrt': m.OPENWRT},
            'binarySha256': hashlib.sha256(binary).hexdigest()}
        for target, raw in (('/usr/sbin/teavpnd', bytes(binary)),
                ('/usr/share/teavpn/native.json', json.dumps(metadata).encode())):
            name = 'payload-' + str(len(self.manifest['files']))
            (self.bundle / name).write_bytes(raw)
            self.manifest['files'].append({'target': target, 'file': name, 'size': len(raw),
                'sha256': hashlib.sha256(raw).hexdigest(), 'mode': m.expected_mode(target)})
        self.save_manifest()
        self.assertEqual(self.apply()['state'], 'healthy')
        self.assertTrue((self.rc / 'S17teavpnd').is_symlink())
        self.assertTrue(m.local_health.call_args.args[2])

    def test_power_cut_at_each_durable_recovery_boundary_can_be_restored_again(self):
        with patch.object(m, 'local_health', side_effect=PowerCut()), self.assertRaises(PowerCut):
            self.apply()
        labels = []
        with patch.object(m, 'boundary', side_effect=labels.append):
            m.recover()
        durable = list(dict.fromkeys(label for label in labels if label.endswith(':durable')))
        self.assertGreater(len(durable), 35)
        for label in durable:
            with self.subTest(boundary=label):
                case = MigrationTests()
                case.setUp()
                try:
                    with patch.object(m, 'local_health', side_effect=PowerCut()), self.assertRaises(PowerCut):
                        case.apply()
                    def cut(current):
                        if current == label:
                            raise PowerCut()
                    with patch.object(m, 'boundary', side_effect=cut), self.assertRaises(PowerCut):
                        m.recover()
                    self.assertEqual(m.recover()['state'], 'rolled_back')
                    case.assert_original()
                finally:
                    case.doCleanups()

    def test_power_cut_at_every_durable_apply_boundary_leaves_old_or_committed_generation(self):
        labels = []
        with patch.object(m, 'boundary', side_effect=labels.append):
            self.apply()
        durable = list(dict.fromkeys(label for label in labels if label.endswith(':durable')))
        self.assertGreater(len(durable), 60)
        for label in durable:
            with self.subTest(boundary=label):
                case = MigrationTests()
                case.setUp()
                try:
                    def cut(current):
                        if current == label:
                            raise PowerCut()
                    with patch.object(m, 'boundary', side_effect=cut), self.assertRaises(PowerCut):
                        case.apply()
                    state = m.recover()['state']
                    if label == 'journal-healthy:durable':
                        self.assertEqual(state, 'healthy')
                        self.assertEqual(m.fingerprints(m.protected_paths()), case.original)
                    else:
                        self.assertIn(state, ('ready', 'rolled_back'))
                        case.assert_original()
                finally:
                    case.doCleanups()

if __name__ == '__main__':
    unittest.main()
