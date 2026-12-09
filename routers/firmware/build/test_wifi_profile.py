import copy
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import wifi_profile


FAKE_HASH = '$6$rounds=100000$testsalt$' + 'A' * 86


class PrivateProfileTests(unittest.TestCase):
    def setUp(self):
        self.old_umask = os.umask(0o077)
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name).resolve()
        self.hasher = Mock(return_value=FAKE_HASH)
        with patch('sys.stdout', new=io.StringIO()) as output:
            self.directory, self.manifest = wifi_profile.create_profile(
                self.root / 'private-profiles', hasher=self.hasher)
        self.assertEqual(output.getvalue(), '')
        self.profile = json.loads((self.directory / 'profile.json').read_text())

    def tearDown(self):
        self.temporary.cleanup()
        os.umask(self.old_umask)

    def test_profile_is_private_and_admin_plaintext_never_enters_firmware_overlay(self):
        password = self.hasher.call_args.args[0]
        self.assertEqual(len(password), 32)
        self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.directory.parent.stat().st_mode), 0o700)
        for name in ('profile.json', 'ACCESS.txt', 'bootstrap-manifest.json'):
            self.assertEqual(stat.S_IMODE((self.directory / name).stat().st_mode), 0o600)
        self.assertIn(password, (self.directory / 'ACCESS.txt').read_text())
        self.assertNotEqual(self.profile['psk'], password)
        for path in (self.directory / 'bootstrap-overlay').rglob('*'):
            if path.is_file():
                self.assertNotIn(password.encode(), path.read_bytes())
            else:
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o755)
        self.assertEqual(self.profile['root_password_hash'], FAKE_HASH)
        wifi_profile.validate_overlay(self.directory)

    def test_validation_and_merge_reuse_the_exact_profile_without_regenerating_credentials(self):
        before = {name: (self.directory / name).read_bytes()
                  for name in ('profile.json', 'ACCESS.txt', 'bootstrap-manifest.json')}
        destination = self.root / 'runtime'
        runtime = destination / 'usr/lib/teavpn/core.py'
        runtime.parent.mkdir(parents=True)
        runtime.write_text('# existing runtime\n')
        runtime.chmod(0o644)
        profile, manifest = wifi_profile.merge_overlay(self.directory, destination)
        self.assertEqual(profile, self.profile)
        self.assertEqual(manifest, self.manifest)
        self.hasher.assert_called_once()
        self.assertEqual(runtime.read_text(), '# existing runtime\n')
        for name, mode in wifi_profile.BOOTSTRAP_FILES.items():
            target = destination / name
            self.assertEqual(target.read_bytes(), (self.directory / 'bootstrap-overlay' / name).read_bytes())
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), mode)
        for name, content in before.items():
            self.assertEqual((self.directory / name).read_bytes(), content)

    def test_invalid_credentials_schema_or_lan_are_rejected(self):
        bad_values = {
            'profile_id': 'other-device', 'ssid': '', 'psk': 'short',
            'root_password_hash': 'plaintext', 'country': 'RU;reboot',
            'lan_ip': '192.168.1.1', 'version': 2,
        }
        for name, value in bad_values.items():
            with self.subTest(field=name):
                bad = dict(self.profile, **{name: value})
                with self.assertRaises(ValueError):
                    wifi_profile.validate_profile(bad)
        for bad in (None, [], dict(self.profile, password='never-store-this'),
                    {name: value for name, value in self.profile.items() if name != 'psk'}):
            with self.subTest(shape=type(bad).__name__), self.assertRaises(ValueError):
                wifi_profile.validate_profile(bad)

    def test_custom_ssid_is_independent_from_profile_identity_and_country_stays_pinned(self):
        custom = dict(self.profile, ssid='Дом TeaVPN')
        self.assertEqual(wifi_profile.validate_profile(custom), custom)
        with self.assertRaises(ValueError):
            wifi_profile.validate_profile(dict(self.profile, country='DE'))
        hasher = Mock(return_value=FAKE_HASH)
        with self.assertRaises(ValueError):
            wifi_profile.create_profile(self.root / 'unsupported-country', country='DE', hasher=hasher)
        hasher.assert_not_called()

    def test_custom_credentials_survive_build_and_access_card_without_shell_interpolation(self):
        ssid = 'Дом \'"`$();[]'
        psk = 'Eight $() \'"` chars'
        password = 'Panel $() \'"` secret'
        hasher = Mock(return_value=FAKE_HASH)
        with patch('sys.stdout', new=io.StringIO()) as output:
            directory, manifest = wifi_profile.create_profile(
                self.root / 'custom', hasher=hasher, ssid=ssid, psk=psk, root_password=password)
        self.assertEqual(output.getvalue(), '')
        hasher.assert_called_once_with(password)
        profile, verified_manifest = wifi_profile.validate_overlay(directory)
        self.assertEqual(profile['ssid'], ssid)
        self.assertEqual(profile['psk'], psk)
        self.assertEqual(profile['root_password_hash'], FAKE_HASH)
        self.assertEqual(verified_manifest, manifest)
        access = (directory / 'ACCESS.txt').read_text(encoding='utf-8')
        for label, value in [('Сеть Wi-Fi: ', ssid), ('Пароль Wi-Fi: ', psk),
                             ('Пароль панели / SSH: ', password)]:
            self.assertIn(label + value + '\n', access)
        for path in (directory / 'bootstrap-overlay').rglob('*'):
            if path.is_file():
                self.assertNotIn(password.encode('utf-8'), path.read_bytes())
        self.assertNotIn('root_password', json.dumps(manifest))
        self.assertEqual(stat.S_IMODE((directory / 'ACCESS.txt').stat().st_mode), 0o600)

    def test_ssid_uses_octets_and_rejects_controls_including_unicode_line_breaks(self):
        self.assertEqual(wifi_profile.validate_ssid('Я' * 16), 'Я' * 16)
        self.assertEqual(wifi_profile.validate_ssid('A' * 32), 'A' * 32)
        for value in ('', 'Я' * 17, 'A' * 33, 'bad\x00name', 'bad\x1fname', 'bad\x7fname',
                      'bad\x85name', 'bad\nname', 'bad\rname', 'bad\u2028name',
                      'bad\u2029name', '\ud800', None, 123):
            with self.subTest(value=repr(value)), self.assertRaises(ValueError):
                wifi_profile.validate_ssid(value)

    def test_custom_password_limits_fail_before_hashing_or_private_artifacts(self):
        invalid = [{'psk': value} for value in ('short', 'A' * 64, 'with\nnewline',
                                               ' leading', 'trailing ', 'пароль123', 'AA\x7fBBBBB')]
        invalid += [{'root_password': value} for value in ('short', 'A' * 129, 'twelve\nchars',
                                                           ' leading12345', 'trailing12345 ', 'пароль12345678')]
        invalid += [{'ssid': ''}, {'ssid': 'A' * 33}]
        for index, kwargs in enumerate(invalid):
            with self.subTest(index=index):
                target = self.root / ('invalid-' + str(index))
                hasher = Mock(return_value=FAKE_HASH)
                with self.assertRaises(ValueError):
                    wifi_profile.create_profile(target, hasher=hasher, **kwargs)
                hasher.assert_not_called()
                self.assertFalse(target.exists())
        for value in ('12345678', 'A' * 63, 'with inner space'):
            self.assertEqual(wifi_profile.validate_psk(value), value)
        for value in ('00000000', '123456789012', 'A' * 128):
            self.assertEqual(wifi_profile.validate_root_password(value), value)

    def test_eight_zeroes_are_preserved_and_hashed_for_both_router_passwords(self):
        directory, _ = wifi_profile.create_profile(self.root / 'simple-passwords', hasher=self.hasher,
                                                   psk='00000000', root_password='00000000')
        self.hasher.assert_called_with('00000000')
        self.assertEqual(json.loads((directory / 'profile.json').read_text())['psk'], '00000000')
        self.assertIn('Пароль панели / SSH: 00000000\n', (directory / 'ACCESS.txt').read_text())
        wifi_profile.validate_overlay(directory)

    def test_generated_profiles_remain_unique_without_custom_settings(self):
        other, _ = wifi_profile.create_profile(self.directory.parent, hasher=self.hasher)
        profile, _ = wifi_profile.validate_overlay(other)
        self.assertNotEqual(profile['profile_id'], self.profile['profile_id'])
        self.assertNotEqual(profile['psk'], self.profile['psk'])
        self.assertEqual(profile['ssid'], 'teavpn_5')
        access = (other / 'ACCESS.txt').read_text()
        for line in ('5 ГГц с VPN: teavpn_5', '5 ГГц без VPN: tea_5',
                     '2,4 ГГц без VPN: tea_2.4', 'http://192.168.33.1/teavpn/'):
            self.assertIn(line, access)

    def test_explicit_open_profile_keeps_admin_secret_and_permissions_while_omitted_key_stays_protected(self):
        password = 'Private-Admin-Fixture'
        directory, _ = wifi_profile.create_profile(self.root / 'open-profile', hasher=self.hasher,
                                                    ssid='TeaVPN Open', psk='', root_password=password)
        profile, _ = wifi_profile.validate_overlay(directory)
        self.assertEqual(profile['psk'], '')
        self.assertEqual(profile['root_password_hash'], FAKE_HASH)
        access = (directory / 'ACCESS.txt').read_text(encoding='utf-8')
        self.assertIn('Защита Wi-Fi: открытая сеть (без пароля)', access)
        self.assertIn('Пароль Wi-Fi: не требуется', access)
        self.assertIn('Пароль панели / SSH: ' + password, access)
        self.assertEqual(stat.S_IMODE((directory / 'ACCESS.txt').stat().st_mode), 0o600)
        for path in (directory / 'bootstrap-overlay').rglob('*'):
            if path.is_file():
                self.assertNotIn(password.encode(), path.read_bytes())
        for field, value in [('root_password_hash', ''), ('root_password_hash', 'plaintext'), ('psk', None)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                wifi_profile.validate_profile(dict(profile, **{field: value}))
        with self.assertRaises(ValueError):
            wifi_profile.validate_psk('')
        generated, _ = wifi_profile.create_profile(self.root / 'protected-default', hasher=self.hasher, psk=None)
        self.assertEqual(len(wifi_profile.validate_overlay(generated)[0]['psk']), 32)

    def test_open_cli_requires_explicit_flag_and_still_asks_for_admin_password(self):
        root = self.root / 'new-open-cli'
        arguments = ['wifi_profile.py', '--root', str(root), '--ssid', 'Open Wi-Fi', '--open-wifi', '--ask-passwords']
        with patch('sys.argv', arguments), patch('sys.stdin.isatty', return_value=True), \
                patch.object(wifi_profile.getpass, 'getpass', return_value='Private-Admin-Fixture') as prompt, \
                patch.object(wifi_profile, 'create_profile', return_value=(root, {'ssid': 'Open Wi-Fi'})) as creator, \
                patch('sys.stdout', new=io.StringIO()) as output:
            self.assertEqual(wifi_profile.main(), 0)
        prompt.assert_called_once()
        self.assertEqual(creator.call_args.kwargs, {'ssid': 'Open Wi-Fi', 'psk': '', 'root_password': 'Private-Admin-Fixture'})
        self.assertNotIn('Private-Admin-Fixture', output.getvalue())
        arguments.remove('--open-wifi')
        with patch('sys.argv', arguments), patch('sys.stdin.isatty', return_value=True), \
                patch.object(wifi_profile.getpass, 'getpass', return_value='') as prompt, \
                patch.object(wifi_profile, 'create_profile') as creator, patch('sys.stdout', new=io.StringIO()):
            self.assertEqual(wifi_profile.main(), 1)
        creator.assert_not_called()
        prompt.assert_called_once()

    def test_cli_asks_for_passwords_without_exposing_values_or_accepting_pipe_input(self):
        root = self.root / 'not-created'
        arguments = ['wifi_profile.py', '--root', str(root), '--ssid', 'Custom Wi-Fi', '--ask-passwords']
        with patch('sys.argv', arguments), patch('sys.stdin.isatty', return_value=False), \
                patch.object(wifi_profile.getpass, 'getpass') as prompt, \
                patch('sys.stdout', new=io.StringIO()) as output:
            self.assertEqual(wifi_profile.main(), 1)
        prompt.assert_not_called()
        self.assertFalse(root.exists())
        self.assertFalse(json.loads(output.getvalue())['created'])
        credentials = ['Wi-Fi Secret 123', 'Panel Secret 123']
        with patch('sys.argv', arguments), patch('sys.stdin.isatty', return_value=True), \
                patch.object(wifi_profile.getpass, 'getpass', side_effect=credentials), \
                patch.object(wifi_profile, 'create_profile', return_value=(root, {'ssid': 'Custom Wi-Fi'})) as creator, \
                patch('sys.stdout', new=io.StringIO()) as output:
            self.assertEqual(wifi_profile.main(), 0)
        self.assertEqual(creator.call_args.kwargs, {'ssid': 'Custom Wi-Fi', 'psk': credentials[0],
                                                  'root_password': credentials[1]})
        for secret in credentials:
            self.assertNotIn(secret, output.getvalue())

    def test_bootstrap_accepts_custom_octets_and_passphrases_without_evaluating_them(self):
        source = (Path(wifi_profile.__file__).parent / 'bootstrap.sh').read_text()
        start, end = source.index('ssid=$(get ssid)'), source.index('\n. /lib/functions.sh\n', source.index('ssid=$(get ssid)'))
        validation = source[start:end]
        script = '''set -e
LC_ALL=C; export LC_ALL
get() {
    case "$1" in
      ssid) printf '%s\\n' "$TEST_SSID" ;;
      psk) printf '%s\\n' "$TEST_PSK" ;;
      root_password_hash) printf '%s\\n' "$TEST_HASH" ;;
      lan_ip) printf '%s\\n' '192.168.32.1' ;;
      country) printf '%s\\n' 'RU' ;;
    esac
}
''' + validation + '\nprintf \'%s\\000%s\' "$ssid" "$psk"\n'
        cases = [('Дом \'"`$();[]', 'With \"$();\'` chars', True), ('Open Wi-Fi', '', True),
                 ('Я' * 16, '12345678', True), ('Я' * 17, '12345678', False),
                 ('name', 'with inner space', True), ('name', 'A' * 63, True),
                 ('name', 'A' * 64, False), ('name', '1234567', False), ('name', ' leading', False),
                 ('name', 'trailing ', False), ('name\n', '12345678', False),
                 ('name\x01', '12345678', False), ('name', 'trailing\n', False)]
        for ssid, psk, valid in cases:
            with self.subTest(ssid=repr(ssid), password_length=len(psk)):
                result = subprocess.run(['/bin/sh', '-c', script], capture_output=True,
                                        env={**os.environ, 'TEST_SSID': ssid, 'TEST_PSK': psk,
                                             'TEST_HASH': FAKE_HASH})
                self.assertEqual(result.returncode == 0, valid, result.stderr)
                if valid:
                    self.assertEqual(result.stdout, ssid.encode() + b'\0' + psk.encode())

    def test_creation_rejects_symlinked_profile_root_without_writing(self):
        target = self.root / 'external'
        target.mkdir()
        link = self.root / 'linked-root'
        link.symlink_to(target, target_is_directory=True)
        with self.assertRaises(ValueError):
            wifi_profile.create_profile(link, hasher=self.hasher)
        self.assertEqual(list(target.iterdir()), [])

    def test_manifest_checksum_tampering_is_rejected(self):
        manifest = copy.deepcopy(self.manifest)
        manifest['files']['usr/lib/teavpn/bootstrap.sh']['sha256'] = '0' * 64
        (self.directory / 'bootstrap-manifest.json').write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, 'checksum'):
            wifi_profile.validate_overlay(self.directory)

    def test_manifest_profile_mismatch_is_rejected(self):
        manifest = copy.deepcopy(self.manifest)
        manifest['profile_id'] = '0' * 16
        (self.directory / 'bootstrap-manifest.json').write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            wifi_profile.validate_overlay(self.directory)

    def test_overlay_extra_file_and_credential_mismatch_are_rejected(self):
        overlay = self.directory / 'bootstrap-overlay'
        extra = overlay / 'etc/teavpn/extra.json'
        extra.write_text('{}')
        with self.assertRaises(ValueError):
            wifi_profile.validate_overlay(self.directory)
        extra.unlink()
        config = overlay / 'etc/teavpn/bootstrap.json'
        config.write_text(json.dumps(dict(self.profile, psk='B' * 32)))
        with self.assertRaisesRegex(ValueError, 'differs'):
            wifi_profile.validate_overlay(self.directory)

    def test_overlay_rejects_a_symlink_even_if_it_resolves_to_expected_bytes(self):
        path = self.directory / 'bootstrap-overlay/usr/lib/teavpn/bootstrap.sh'
        external = self.root / 'external-bootstrap.sh'
        path.rename(external)
        path.symlink_to(external)
        with self.assertRaises(ValueError):
            wifi_profile.validate_overlay(self.directory)

    def test_overlay_root_symlink_is_rejected(self):
        overlay = self.directory / 'bootstrap-overlay'
        external = self.root / 'external-overlay'
        overlay.rename(external)
        overlay.symlink_to(external, target_is_directory=True)
        with self.assertRaises(ValueError):
            wifi_profile.validate_overlay(self.directory)

    def test_profile_metadata_files_cannot_be_symlinked(self):
        for name in ('profile.json', 'bootstrap-manifest.json', 'ACCESS.txt'):
            with self.subTest(file=name):
                path = self.directory / name
                external = self.root / ('external-' + name)
                path.rename(external)
                path.symlink_to(external)
                try:
                    with self.assertRaises(ValueError):
                        wifi_profile.validate_overlay(self.directory)
                finally:
                    path.unlink()
                    external.rename(path)

    def test_private_metadata_and_overlay_permissions_are_enforced(self):
        paths = [self.directory, self.directory / 'profile.json',
                 self.directory / 'ACCESS.txt', self.directory / 'bootstrap-manifest.json',
                 self.directory / 'bootstrap-overlay/etc/teavpn/bootstrap.json']
        for path in paths:
            with self.subTest(path=path.name):
                old_mode = stat.S_IMODE(path.stat().st_mode)
                path.chmod(0o755 if path.is_dir() else 0o644)
                try:
                    with self.assertRaises(ValueError):
                        wifi_profile.validate_overlay(self.directory)
                finally:
                    path.chmod(old_mode)

    def test_merge_rejects_an_existing_runtime_file_without_overwriting_it(self):
        destination = self.root / 'runtime'
        collision = destination / next(iter(wifi_profile.BOOTSTRAP_FILES))
        collision.parent.mkdir(parents=True)
        collision.write_text('# existing operator hook\n')
        with self.assertRaises(ValueError):
            wifi_profile.merge_overlay(self.directory, destination)
        self.assertEqual(collision.read_text(), '# existing operator hook\n')

    def test_merge_rejects_parent_symlink_and_dangling_target_symlink(self):
        external = self.root / 'outside'
        external.mkdir()
        destination = self.root / 'runtime'
        destination.mkdir()
        (destination / 'etc').symlink_to(external, target_is_directory=True)
        with self.assertRaises(ValueError):
            wifi_profile.merge_overlay(self.directory, destination)
        self.assertEqual(list(external.iterdir()), [])
        (destination / 'etc').unlink()
        target = destination / next(iter(wifi_profile.BOOTSTRAP_FILES))
        target.parent.mkdir(parents=True)
        outside_file = external / 'must-not-be-created'
        target.symlink_to(outside_file)
        with self.assertRaises(ValueError):
            wifi_profile.merge_overlay(self.directory, destination)
        self.assertFalse(outside_file.exists())

    def test_refresh_changes_only_reviewed_hook_and_manifest_digest(self):
        retained = {name: (self.directory / name).read_bytes()
                    for name in ('profile.json', 'ACCESS.txt', 'bootstrap-overlay/etc/teavpn/bootstrap.json')}
        hook_directory = self.root / 'reviewed-source'
        hook_directory.mkdir()
        hook = b'#!/bin/sh\n# newly reviewed hook\nexit 0\n'
        (hook_directory / 'bootstrap.sh').write_bytes(hook)
        with patch.object(wifi_profile, 'HERE', hook_directory):
            wifi_profile.refresh_bootstrap(self.directory)
        self.hasher.assert_called_once()
        for name, content in retained.items():
            self.assertEqual((self.directory / name).read_bytes(), content)
        profile, manifest = wifi_profile.validate_overlay(self.directory)
        self.assertEqual(profile, self.profile)
        self.assertEqual((self.directory / 'bootstrap-overlay/usr/lib/teavpn/bootstrap.sh').read_bytes(), hook)
        self.assertEqual(manifest['files']['usr/lib/teavpn/bootstrap.sh']['sha256'], hashlib.sha256(hook).hexdigest())
        self.assertEqual(stat.S_IMODE((self.directory / 'bootstrap-manifest.json').stat().st_mode), 0o600)


if __name__ == '__main__':
    unittest.main()
