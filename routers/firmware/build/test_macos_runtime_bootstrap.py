"""Mac kit requires no local interpreter and binds staging to an authenticated pin."""
import base64
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import pathlib
import stat
import subprocess
import sys
import tarfile
import tempfile
import types
import unittest
from unittest.mock import patch
import zipfile

SOURCE = Path(__file__).with_name('macos_runtime_bootstrap.py')
SPEC = importlib.util.spec_from_file_location('macos_runtime_bootstrap', SOURCE)
mac = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mac)


class MacBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.base = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.client = self.base / 'client'
        self.client.mkdir()
        self.target = {'format': 1, 'device_id': '24473a19-3996-42a6-879c-49eb2a01c0f2',
            'router_id': '50c3864a-c622-4a0d-a2ef-0ce95f817f78', 'ssh_fingerprint': 'SHA256:' + 'A' * 43,
            'board_name': 'xiaomi,mi-router-ax3000t', 'openwrt': '25.12.6',
            'hosts': ['192.168.32.1', '192.168.33.1'], 'serial': '55886/N5RJ21278'}
        self.files = {'installer.py': b'# fixture shared client\n', 'target.json': json.dumps(self.target).encode(),
            'bootstrap_runtime_ota.py': b'# fixture validator\n', 'legacy_runtime_migration.py': b'# fixture migration\n',
            'router_bootstrap_session.py': b'# fixture session\n', 'manifest.json': b'{"fixture":true}\n',
            'payload-0': b'fixture reviewed payload\n'}
        self.write_client()

    def write_client(self):
        for name, value in self.files.items():
            (self.client / name).write_bytes(value)
        manifest = {'format': 1, 'files': [{'path': name, 'size': len(value), 'sha256': hashlib.sha256(value).hexdigest()}
                                         for name, value in self.files.items()]}
        (self.client / 'bundle-public.json').write_text(json.dumps(manifest))

    def records(self):
        return mac.load_client(self.client)[0]

    def test_bundle_is_reproducible_small_and_command_executable(self):
        first, second = self.base / 'one.zip', self.base / 'two.zip'
        value = mac.make_bundle(self.client, first)
        mac.make_bundle(self.client, second)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertEqual(value['sha256'], hashlib.sha256(first.read_bytes()).hexdigest())
        self.assertFalse(value['local_python_required'])
        with zipfile.ZipFile(first) as archive:
            self.assertEqual(len(archive.namelist()), 3)
            info = archive.getinfo(mac.PACKAGE_NAME + '/Run-Update.command')
            self.assertEqual(stat.S_IMODE(info.external_attr >> 16), 0o755)
            command = archive.read(info)
            path = self.base / 'Run-Update.command'
            path.write_bytes(command)
            checked = subprocess.run(['/bin/bash', '-n', str(path)], capture_output=True)
            self.assertEqual(checked.returncode, 0, checked.stderr.decode())
            readme = archive.read(mac.PACKAGE_NAME + '/START-HERE.txt').decode()
            self.assertIn('Intel или Apple Silicon', readme)
            self.assertIn('не создаёт три новые сети', readme)
            self.assertIn('В ZIP нет пароля или кода', readme)

    def test_command_uses_stock_ssh_and_verifies_pin_before_password(self):
        command, encoded, job = mac.render_command(self.records(), self.target)
        command = command.decode()
        pin_check = command.index('if [ "$fingerprint" = "$EXPECTED_PIN" ]')
        auth = command.index('/usr/bin/ssh "${SSH_COMMON[@]}" -o ControlMaster=yes -MNf')
        identity = command.index('IDENTITY_RESULT="$(/usr/bin/ssh')
        stage = command.index('STAGE_RESULT="$(/usr/bin/ssh')
        session = command.index('/usr/bin/ssh "${SSH_COMMON[@]}" -tt')
        self.assertLess(pin_check, auth)
        self.assertLess(auth, identity)
        self.assertLess(identity, stage)
        self.assertLess(stage, session)
        self.assertIn('-o StrictHostKeyChecking=yes', command)
        self.assertIn('-F /dev/null', command)
        self.assertIn('umask 077', command)
        self.assertIn('/bin/chmod 700', command)
        self.assertIn('GlobalKnownHostsFile=/dev/null', command)
        self.assertIn('-o ForwardAgent=no', command)
        self.assertNotIn('curl ', command)
        self.assertNotIn('xcode-select', command)
        self.assertNotIn('brew ', command)
        self.assertNotIn('sudo ', command)
        self.assertNotIn('/usr/bin/python3 "$SCRIPT_DIR', command)
        expected = '/etc/teavpn/bootstrap-incoming-' + hashlib.sha256(
            self.files['manifest.json'] + self.target['device_id'].encode()).hexdigest()[:16]
        self.assertEqual(job, expected)
        self.assertIn(hashlib.sha256(encoded).hexdigest(), command)

    def test_archive_contains_only_exact_checked_files_and_regular_members(self):
        records = self.records()
        _, encoded, _ = mac.render_command(records, self.target)
        with tarfile.open(fileobj=io.BytesIO(base64.b64decode(encoded)), mode='r:') as archive:
            self.assertEqual({member.name for member in archive.getmembers()}, {name for name, _ in records})
            for member in archive.getmembers():
                self.assertTrue(member.isfile())
                self.assertEqual(member.mode, 0o600)
                self.assertEqual(archive.extractfile(member).read(), dict(records)[member.name])

    def test_missing_router_session_or_extra_executable_rejected(self):
        del self.files['router_bootstrap_session.py']
        (self.client / 'router_bootstrap_session.py').unlink()
        self.write_client()
        with self.assertRaisesRegex(ValueError, 'INCOMPLETE_OR_UNEXPECTED_MAC_CLIENT'):
            mac.load_client(self.client)
        self.files['router_bootstrap_session.py'] = b'# fixture session\n'
        self.files['arbitrary.sh'] = b'echo unexpected\n'
        self.write_client()
        with self.assertRaisesRegex(ValueError, 'INCOMPLETE_OR_UNEXPECTED_MAC_CLIENT'):
            mac.load_client(self.client)

    def test_secret_target_extra_card_or_changed_payload_prevent_package(self):
        (self.client / 'ACCESS.txt').write_text('fixture secret')
        with self.assertRaisesRegex(ValueError, 'UNLISTED_CLIENT_FILE'):
            mac.make_bundle(self.client, self.base / 'bad.zip')
        (self.client / 'ACCESS.txt').unlink()
        self.files['target.json'] = json.dumps({**self.target, 'password': 'fixture secret'}).encode()
        self.write_client()
        with self.assertRaisesRegex(ValueError, 'PUBLIC_TARGET_INVALID'):
            mac.make_bundle(self.client, self.base / 'bad.zip')
        self.files['target.json'] = json.dumps(self.target).encode()
        self.write_client()
        (self.client / 'payload-0').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            mac.make_bundle(self.client, self.base / 'bad.zip')

    def stage(self, records=None, *, mutate=None, wrong_device=False):
        records = self.records() if records is None else records
        raw = mac.archive_bytes(records)
        if mutate is not None:
            raw = mutate(raw)
        encoded = base64.b64encode(raw)
        root = self.base / ('router-wrong' if wrong_device else 'router')
        device = root / 'etc/teavpn/device.json'
        device.parent.mkdir(parents=True, exist_ok=True)
        device.write_text(json.dumps({'id': 'wrong' if wrong_device else self.target['device_id'], 'access_token': 'private-fixture'}))
        actual_path = type(self.base)
        def mapped(path):
            if str(path).startswith('/etc/teavpn/'):
                return actual_path(root / str(path).lstrip('/'))
            return actual_path(path)
        namespace = {'DEVICE_ID': self.target['device_id'], 'JOB': '/etc/teavpn/bootstrap-incoming-' + 'a' * 16,
            'MAX_ENCODED': len(encoded), 'ARCHIVE_HASH': hashlib.sha256(raw).hexdigest(),
            'EXPECTED': {name: {'size': len(value), 'sha256': hashlib.sha256(value).hexdigest()} for name, value in records}}
        stdin = types.SimpleNamespace(buffer=io.BytesIO(encoded))
        output = io.StringIO()
        with patch.object(pathlib, 'Path', side_effect=mapped), patch.object(sys, 'stdin', stdin), contextlib.redirect_stdout(output):
            exec(mac.STAGE_SCRIPT, namespace)
        return root, output.getvalue()

    def test_router_stage_extracts_to_private_directory_without_extractall(self):
        root, output = self.stage()
        folder = root / 'etc/teavpn' / ('bootstrap-incoming-' + 'a' * 16)
        self.assertEqual(output, 'TEAVPN_STAGE_OK\n')
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
        for name, value in self.records():
            self.assertEqual((folder / name).read_bytes(), value)
            self.assertEqual(stat.S_IMODE((folder / name).stat().st_mode), 0o600)

    def test_router_wrong_identity_prevents_stage(self):
        with self.assertRaises(SystemExit) as result:
            self.stage(wrong_device=True)
        self.assertEqual(result.exception.code, 45)
        self.assertFalse((self.base / 'router-wrong/etc/teavpn' / ('bootstrap-incoming-' + 'a' * 16)).exists())

    def test_router_stage_rejects_bad_members_before_writing_any_files(self):
        for kind in ('traversal', 'symlink', 'bad-hash'):
            def mutate(raw):
                output = io.BytesIO()
                with tarfile.open(fileobj=io.BytesIO(raw), mode='r:') as old, tarfile.open(fileobj=output, mode='w') as new:
                    for index, member in enumerate(old.getmembers()):
                        value = old.extractfile(member).read()
                        if index == 1:
                            if kind == 'traversal':
                                member.name = '../escape'
                            elif kind == 'symlink':
                                member.type = tarfile.SYMTYPE
                                member.linkname = '../escape'
                                member.size = 0
                            else:
                                value = b'X' + value[1:]
                        new.addfile(member, io.BytesIO(value) if member.isfile() else None)
                return output.getvalue()
            with self.subTest(kind=kind), self.assertRaises(SystemExit) as result:
                self.stage(mutate=mutate)
            self.assertEqual(result.exception.code, 45)
            folder = self.base / 'router/etc/teavpn' / ('bootstrap-incoming-' + 'a' * 16)
            self.assertFalse(any(folder.iterdir()))
            self.assertFalse((folder.parent / 'escape').exists())

    def test_output_is_never_silently_overwritten(self):
        output = self.base / 'released.zip'
        output.write_bytes(b'released')
        with self.assertRaisesRegex(ValueError, 'OUTPUT_ALREADY_EXISTS'):
            mac.make_bundle(self.client, output)
        self.assertEqual(output.read_bytes(), b'released')


if __name__ == '__main__':
    unittest.main()
