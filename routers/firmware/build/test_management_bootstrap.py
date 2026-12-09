"""Management-only upgrade: real files, failure recovery and identity boundary."""
import base64
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('management_bootstrap', Path(__file__).with_name('management_bootstrap.py'))
upgrade = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(upgrade)
DEVICE = '151a39f2-de4a-4f0a-a240-4b7381e0d7f6'


class ManagementBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.patch = patch.object(upgrade, 'ROOT', self.root)
        self.patch.start(); self.addCleanup(self.patch.stop)
        for name in ['etc/config', 'etc/rc.d', 'etc/init.d', 'etc/teavpn', 'usr/lib/teavpn', 'tmp', 'overlay']:
            (self.root / name).mkdir(parents=True, exist_ok=True)
        for name, raw in [('/etc/teavpn/device.json', json.dumps({'id': DEVICE, 'access_token': 'fixture-secret'}).encode()),
                          ('/etc/teavpn/defaults.json', b'{"website_url":"https://teavpn.cc"}'),
                          ('/etc/config/network', b'fixture LAN4 WAN and LAN addresses'),
                          ('/etc/config/wireless', b'fixture-private-wifi'),
                          ('/etc/init.d/teavpn', b'/usr/bin/ucode controller.uc'),
                          ('/usr/lib/teavpn/controller.uc', b'fixture controller')]:
            upgrade.write(name, raw)
        for name in upgrade.TARGETS[2:]:
            upgrade.write(name, b'previous-' + Path(name).name.encode(), 0o755)
        (self.root/'etc/rc.d/S99teavpn-fleet').symlink_to('../init.d/teavpn-fleet')
        self.old_links = upgrade.links()
        self.previous = {n: upgrade.read(n) for n in upgrade.TARGETS}
        self.protected = upgrade.protected()
        values = {}
        for name in upgrade.TARGETS:
            raw = b'# fixture\n'
            if name.endswith('fleet_agent.py'):
                raw += b'if not independent and independent_available():\n    pass\n'
            values[name] = {'data': base64.b64encode(raw).decode(), 'sha256': upgrade.digest(raw),
                            'mode': 0o755 if name.startswith('/etc/init.d/') else 0o644}
        self.payload_patch = patch.object(upgrade, 'PAYLOAD', values)
        self.payload_patch.start(); self.addCleanup(self.payload_patch.stop)
        self.files = upgrade.payload()
        self.calls = []

    def fake_run(self, args, **kwargs):
        self.calls.append(args)
        if args == ['ubus', 'call', 'system', 'board']:
            return json.dumps({'board_name':'xiaomi,mi-router-ax3000t', 'rootfs_type':'squashfs',
                               'release':{'version':'25.12.6'}}).encode()
        return b''

    def test_preflight_is_read_only_and_checks_real_device(self):
        before = upgrade.protected()
        with patch.object(upgrade, 'run', side_effect=self.fake_run):
            self.assertTrue(upgrade.preflight(DEVICE, self.files)['compatible'])
        self.assertEqual(upgrade.protected(), before)
        self.assertIsNone(upgrade.state())
        self.assertEqual(upgrade.links(), self.old_links)
        self.assertFalse(any('restart' in call or 'enable' in call for call in self.calls))

    def test_wrong_customer_device_cannot_change_files(self):
        with patch.object(upgrade, 'run', side_effect=self.fake_run):
            with self.assertRaisesRegex(upgrade.UpgradeError, 'CUSTOMER_DEVICE_MISMATCH'):
                upgrade.apply('d27f1a41-03f3-47c9-8bb0-dc48f4501179', self.files)
        self.assertIsNone(upgrade.state())
        self.assertEqual({n: upgrade.read(n) for n in upgrade.TARGETS}, self.previous)

    def test_apply_only_installs_four_management_files(self):
        with patch.object(upgrade, 'run', side_effect=self.fake_run), patch.object(upgrade, 'service_ready', return_value=True):
            result = upgrade.apply(DEVICE, self.files)
        self.assertTrue(result['installed'])
        self.assertTrue(result['enrollment_required'])
        self.assertEqual(upgrade.protected(), self.protected)
        self.assertEqual(upgrade.state()['phase'], 'installed')
        changed = [c for c in self.calls if c[-1] in ('enable', 'restart', 'stop')]
        self.assertEqual([c[-1] for c in changed], ['enable', 'restart'])
        self.assertTrue(all(c[0] == str(self.root/'etc/init.d/teavpn-fleet') for c in changed))
        self.assertEqual(upgrade.path(upgrade.state()['backup']).stat().st_mode & 0o777, 0o600)

    def test_failure_after_every_payload_boundary_restores_previous_bytes(self):
        original = upgrade.write
        for target in upgrade.TARGETS:
            with self.subTest(target=target):
                fired = False
                def failing(name, raw, mode=0o600):
                    nonlocal fired
                    original(name, raw, mode)
                    if name == target and not fired:
                        fired = True
                        raise upgrade.UpgradeError('INJECTED_WRITE_FAILURE')
                with patch.object(upgrade, 'run', side_effect=self.fake_run), patch.object(upgrade, 'write', side_effect=failing):
                    with self.assertRaisesRegex(upgrade.UpgradeError, 'INJECTED_WRITE_FAILURE'):
                        upgrade.apply(DEVICE, self.files)
                self.assertEqual({n: upgrade.read(n) for n in upgrade.TARGETS}, self.previous)
                self.assertEqual(upgrade.links(), self.old_links)
                self.assertEqual(upgrade.protected(), self.protected)
                self.assertEqual(upgrade.state()['phase'], 'rolled_back')

    def test_failed_service_rolls_back_without_stopping_the_vpn(self):
        def fail_start(args, **kwargs):
            self.calls.append(args)
            if args[-1] == 'restart':
                raise upgrade.UpgradeError('START_FAILED')
            return self.fake_run(args, **kwargs)
        with patch.object(upgrade, 'run', side_effect=fail_start):
            with self.assertRaisesRegex(upgrade.UpgradeError, 'START_FAILED'):
                upgrade.apply(DEVICE, self.files)
        self.assertEqual({n: upgrade.read(n) for n in upgrade.TARGETS}, self.previous)
        self.assertEqual(upgrade.protected(), self.protected)
        stops = [c for c in self.calls if c[-1] == 'stop']
        self.assertTrue(stops)
        self.assertTrue(all(c[0].endswith('/teavpn-fleet') for c in stops))

    def test_repeated_apply_does_not_replace_the_original_backup(self):
        with patch.object(upgrade, 'run', side_effect=self.fake_run), patch.object(upgrade, 'service_ready', return_value=True):
            upgrade.apply(DEVICE, self.files)
            backup = upgrade.state()['backup']
            result = upgrade.apply(DEVICE, self.files)
        self.assertTrue(result['already_current'])
        self.assertEqual(upgrade.state()['backup'], backup)

    def test_stop_failure_still_restores_all_previous_files(self):
        def fail_service(args, **kwargs):
            if args[-1] in ('restart', 'stop'):
                raise upgrade.UpgradeError('SERVICE_MANAGER_UNAVAILABLE')
            return self.fake_run(args, **kwargs)
        with patch.object(upgrade, 'run', side_effect=fail_service):
            with self.assertRaisesRegex(upgrade.UpgradeError, 'FILES_RESTORED_SERVICE_STOP_UNCONFIRMED'):
                upgrade.apply(DEVICE, self.files)
        self.assertEqual({n: upgrade.read(n) for n in upgrade.TARGETS}, self.previous)
        self.assertEqual(upgrade.protected(), self.protected)
        self.assertFalse(upgrade.state()['service_stop_confirmed'])

    def test_interrupted_transaction_is_recovered_before_retry(self):
        with patch.object(upgrade, 'run', side_effect=self.fake_run), patch.object(upgrade, 'service_ready', return_value=True):
            upgrade.apply(DEVICE, self.files)
            record = upgrade.state(); record['phase'] = 'installing'; upgrade.state(record)
            upgrade.write(upgrade.TARGETS[0], b'interrupted file')
            upgrade.apply(DEVICE, self.files)
        self.assertEqual(upgrade.state()['phase'], 'installed')
        self.assertEqual(upgrade.protected(), self.protected)

    def test_symlink_target_cannot_be_followed(self):
        target = upgrade.path(upgrade.TARGETS[2]); target.unlink()
        target.symlink_to(self.root/'etc/teavpn/device.json')
        with patch.object(upgrade, 'run', side_effect=self.fake_run):
            with self.assertRaisesRegex(upgrade.UpgradeError, 'SYMLINK_FORBIDDEN'):
                upgrade.apply(DEVICE, self.files)
        self.assertEqual(upgrade.protected(), self.protected)

    def test_payload_digest_is_verified_before_installation(self):
        upgrade.PAYLOAD[upgrade.TARGETS[0]]['sha256'] = '0'*64
        with self.assertRaisesRegex(upgrade.UpgradeError, 'PAYLOAD_CHECKSUM_INVALID'):
            upgrade.payload()

    def test_build_is_public_and_has_exactly_four_allowed_modules(self):
        output = self.root/'public'
        result = upgrade.build(output)
        raw = (output/result['filename']).read_bytes()
        self.assertEqual(upgrade.digest(raw), result['sha256'])
        self.assertEqual(set(result['files']), set(upgrade.TARGETS))
        self.assertNotIn(b'fixture-secret', raw)
        self.assertNotIn(b'fixture-private-wifi', raw)
        compile(raw, '<standalone>', 'exec')


if __name__ == '__main__':
    unittest.main()
