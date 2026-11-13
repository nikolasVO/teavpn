"""Windows kit: pinned dependencies, public-only inputs, safe archives and launcher."""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
import zipfile

SOURCE = Path(__file__).with_name('windows_runtime_bootstrap.py')
SPEC = importlib.util.spec_from_file_location('windows_runtime_bootstrap', SOURCE)
windows = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(windows)


class WindowsBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.base = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.client = self.base / 'client'
        self.client.mkdir()
        self.cache = self.base / 'cache'
        self.cache.mkdir()
        self.output = self.base / 'output.zip'
        self.target = {'format': 1, 'device_id': '24473a19-3996-42a6-879c-49eb2a01c0f2',
                       'router_id': '50c3864a-c622-4a0d-a2ef-0ce95f817f78',
                       'ssh_fingerprint': 'SHA256:' + 'A' * 43, 'board_name': 'xiaomi,mi-router-ax3000t',
                       'openwrt': '25.12.6', 'hosts': ['192.168.32.1', '192.168.33.1'], 'serial': '55886/N5RJ21278'}
        self.files = {'target.json': json.dumps(self.target).encode(), 'installer.py': b'print("fixture client")\n',
                      'payload-0': b'reviewed runtime fixture\n'}
        self.write_client()

    def write_client(self):
        for name, raw in self.files.items():
            path = self.client / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        manifest = {'format': 1, 'files': [{'path': name, 'size': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
                                         for name, raw in self.files.items()]}
        (self.client / 'bundle-public.json').write_text(json.dumps(manifest))

    def archive(self, name, records, kind):
        path = self.cache / name
        with zipfile.ZipFile(path, 'w') as archive:
            for member, value in records:
                archive.writestr(member, value)
        raw = path.read_bytes()
        return {'filename': name, 'kind': kind, 'size': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
                'url': 'https://www.python.org/' + name, 'source': 'https://www.python.org/fixture'}

    def runtimes(self):
        python = self.archive('python.zip', [('python.exe', b'MZ-fixture'), ('python314.dll', b'MZ-fixture-dll'),
            ('python314.zip', b'fixture-stdlib'), ('python314._pth', b'untrusted-upstream-path\n')], 'python')
        wheel = self.archive('paramiko.whl', [('paramiko/__init__.py', b'__version__="fixture"\n'),
            ('paramiko-1.dist-info/licenses/LICENSE', b'fixture-license')], 'wheel')
        return python, wheel

    def test_complete_package_is_deterministic_offline_and_isolated(self):
        with patch.object(windows, 'DOWNLOADS', self.runtimes()), patch.object(windows.urllib.request, 'urlopen') as network:
            result = windows.make_bundle(self.client, self.output, self.cache)
            another = self.base / 'same.zip'
            windows.make_bundle(self.client, another, self.cache)
        network.assert_not_called()
        self.assertEqual(self.output.read_bytes(), another.read_bytes())
        self.assertEqual(result['sha256'], hashlib.sha256(self.output.read_bytes()).hexdigest())
        self.assertFalse(result['contains_credentials'])
        with zipfile.ZipFile(self.output) as archive:
            prefix = windows.PACKAGE_NAME + '/'
            self.assertEqual(archive.read(prefix + 'runtime/python314._pth'), b'python314.zip\n.\nLib/site-packages\n../app\n')
            command = archive.read(prefix + 'Run-Update.cmd').decode('ascii')
            self.assertIn('"%~dp0runtime\\python.exe" -I "%~dp0app\\installer.py" --bundle "%~dp0app"', command)
            self.assertIn('PROCESSOR_ARCHITEW6432', command)
            self.assertIn('ARM64', command)
            self.assertNotIn('powershell', command.lower())
            self.assertNotIn('--password', command.lower())
            self.assertNotIn('pip install', command.lower())
            self.assertIn('OpenWrt целиком не перепрошиваются', archive.read(prefix + 'START-HERE.txt').decode('utf-8-sig'))
            self.assertIn('этот код обязателен', archive.read(prefix + 'START-HERE.txt').decode('utf-8-sig'))
            self.assertIn('не создаёт три новые сети', archive.read(prefix + 'START-HERE.txt').decode('utf-8-sig'))
            self.assertIn(prefix + 'runtime/Lib/site-packages/paramiko-1.dist-info/licenses/LICENSE', archive.namelist())

    def test_pins_are_exact_https_public_sources_and_windows_compatible(self):
        self.assertEqual(len(windows.DOWNLOADS), 8)
        for record in windows.DOWNLOADS:
            self.assertRegex(record['sha256'], '^[0-9a-f]{64}$')
            self.assertTrue(record['url'].startswith(('https://www.python.org/', 'https://files.pythonhosted.org/')))
            self.assertGreater(record['size'], 10000)
        cffi = next(value for value in windows.DOWNLOADS if value['filename'].startswith('cffi-'))
        self.assertIn('cp314-cp314-win_amd64', cffi['filename'])
        self.assertFalse(any('-cp314t-' in value['filename'] for value in windows.DOWNLOADS))

    def test_missing_download_does_not_fetch_without_explicit_flag(self):
        with patch.object(windows.urllib.request, 'urlopen') as network, self.assertRaisesRegex(ValueError, 'DOWNLOAD_NOT_CACHED'):
            windows.download_file(windows.DOWNLOADS[0], self.cache)
        network.assert_not_called()

    def test_corrupt_cached_download_is_rejected_without_network(self):
        record = self.runtimes()[0]
        path = self.cache / record['filename']
        raw = path.read_bytes()
        path.write_bytes(b'X' + raw[1:])
        with patch.object(windows.urllib.request, 'urlopen') as network, self.assertRaisesRegex(ValueError, 'FILE_HASH_MISMATCH'):
            windows.download_file(record, self.cache, True)
        network.assert_not_called()

    def test_download_bad_hash_leaves_no_archive_or_temporary_file(self):
        record = {'filename': 'fixture.zip', 'url': 'https://www.python.org/fixture.zip',
                  'size': 4, 'sha256': 'a' * 64}
        response = io.BytesIO(b'bad!')
        response.geturl = lambda: record['url']
        with patch.object(windows.urllib.request, 'urlopen', return_value=response), self.assertRaisesRegex(ValueError, 'DOWNLOAD_HASH_MISMATCH'):
            windows.download_file(record, self.cache, True)
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_download_cross_origin_redirect_is_rejected(self):
        record = {'filename': 'fixture.zip', 'url': 'https://www.python.org/fixture.zip',
                  'size': 4, 'sha256': hashlib.sha256(b'good').hexdigest()}
        response = io.BytesIO(b'good')
        response.geturl = lambda: 'https://untrusted.example/fixture.zip'
        with patch.object(windows.urllib.request, 'urlopen', return_value=response), self.assertRaisesRegex(ValueError, 'DOWNLOAD_REDIRECT_FORBIDDEN'):
            windows.download_file(record, self.cache, True)
        self.assertFalse((self.cache / 'fixture.zip').exists())

    def test_extra_private_file_and_explicit_private_paths_are_rejected(self):
        (self.client / 'ACCESS.txt').write_text('fixture secret never bundled')
        with self.assertRaisesRegex(ValueError, 'UNLISTED_CLIENT_FILE'):
            windows.load_client(self.client)
        (self.client / 'ACCESS.txt').unlink()
        for name in ('keys/signing.sec', 'private/value', 'router/fleet.json', 'test.pem'):
            with self.subTest(name=name):
                self.files[name] = b'fixture secret never bundled'
                self.write_client()
                with self.assertRaisesRegex(ValueError, 'PRIVATE_OR_INVALID_CLIENT_FILE'):
                    windows.load_client(self.client)
                (self.client / name).unlink()
                del self.files[name]
        self.write_client()
        self.assertEqual(len(windows.load_client(self.client)), 4)

    def test_target_json_cannot_include_password_or_enrollment_token(self):
        for field in ('password', 'root_password', 'fleet_token', 'enrollment_code'):
            value = {**self.target, field: 'private-fixture'}
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'PUBLIC_TARGET_INVALID'):
                windows.validate_target(json.dumps(value))
        for field, value in (('hosts', ['8.8.8.8']), ('ssh_fingerprint', 'unknown'), ('device_id', 'pilot'),
                             ('router_id', 'unbound'), ('serial', 123)):
            target = {**self.target, field: value}
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'PUBLIC_TARGET_INVALID'):
                windows.validate_target(json.dumps(target))

    def test_modified_payload_or_private_key_data_rejected_before_network(self):
        (self.client / 'payload-0').write_bytes(b'modified')
        with patch.object(windows.urllib.request, 'urlopen') as network, self.assertRaises(ValueError):
            windows.make_bundle(self.client, self.output, self.cache, True)
        network.assert_not_called()
        self.files['payload-0'] = b'-----BEGIN OPENSSH PRIVATE KEY-----\nfixture'
        self.write_client()
        with self.assertRaisesRegex(ValueError, 'PRIVATE_KEY_IN_CLIENT'):
            windows.load_client(self.client)

    def test_duplicate_case_and_symlink_input_rejected(self):
        self.files['TARGET.json'] = self.files['target.json']
        self.write_client()
        with self.assertRaisesRegex(ValueError, 'PRIVATE_OR_INVALID_CLIENT_FILE'):
            windows.load_client(self.client)
        del self.files['TARGET.json']
        (self.client / 'TARGET.json').unlink()
        self.write_client()
        (self.client / 'payload-0').unlink()
        other = self.base / 'other'
        other.write_bytes(self.files['payload-0'])
        (self.client / 'payload-0').symlink_to(other)
        with self.assertRaisesRegex(ValueError, 'LOCAL_SYMLINK_FORBIDDEN'):
            windows.load_client(self.client)

    def test_unsafe_zip_paths_links_and_case_collisions_rejected(self):
        cases = [(('../escape', b'x'),), (('C:/escape', b'x'),), (('folder\\escape', b'x'),),
                 (('CON', b'x'),), (('x', b'x'), ('X', b'y')),
                 (('package.data/scripts/run', b'x'),)]
        link = zipfile.ZipInfo('symlink')
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        cases.append(((link, b'outside'),))
        for index, records in enumerate(cases):
            with self.subTest(index=index):
                record = self.archive('bad-' + str(index) + '.zip', records, 'wheel')
                with self.assertRaises(ValueError):
                    windows.extract_archive(self.cache / record['filename'], self.base / ('extract-' + str(index)))
        self.assertFalse((self.base / 'escape').exists())

    def test_existing_output_never_overwritten(self):
        self.output.write_bytes(b'previous released archive')
        with patch.object(windows.urllib.request, 'urlopen') as network, self.assertRaisesRegex(ValueError, 'OUTPUT_ALREADY_EXISTS'):
            windows.make_bundle(self.client, self.output, self.cache, True)
        network.assert_not_called()
        self.assertEqual(self.output.read_bytes(), b'previous released archive')


if __name__ == '__main__':
    unittest.main()
