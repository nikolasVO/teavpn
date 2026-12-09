import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from deploy.teavpn import deploy_gost_bridge as deployment


class GostDeploymentTests(unittest.TestCase):
    def payload(self, path, *, version='3.5.10', tamper=False, extra=False):
        binary = b'\x7fELF\x02\x01' + b'\x00' * 12 + b'\x3e\x00' + b'test fixture'
        files = {'tea-gost': binary, 'server.pem': b'public test fixture', 'server.key': b'private test fixture'}
        metadata = {'target': 'linux', 'provider_builtin': True,
            'openssl': {'version': version, 'commit': deployment.OPENSSL_COMMIT},
            'executable_sha256': hashlib.sha256(binary).hexdigest(),
            'identity_sha256': {name: hashlib.sha256(files[name]).hexdigest() for name in ('server.pem', 'server.key')}}
        files['build.json'] = json.dumps(metadata).encode()
        if tamper: files['tea-gost'] += b'changed'
        if extra: files['../outside'] = b'forbidden'
        with tarfile.open(path, 'w:gz') as archive:
            for name, value in files.items():
                info = tarfile.TarInfo(name); info.size = len(value); archive.addfile(info, io.BytesIO(value))

    def test_only_pinned_lts_matching_runtime_and_bounded_allowlisted_payload_are_accepted(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'payload.tar.gz'
            self.payload(path)
            self.assertEqual(set(deployment.validate_payload(path)), deployment.FILES)
            for changes in ({'version': '3.6.0'}, {'tamper': True}, {'extra': True}):
                self.payload(path, **changes)
                with self.assertRaises(ValueError): deployment.validate_payload(path)

    def test_failed_runtime_activation_restores_unit_and_receipt(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); base = root / 'releases'; base.mkdir()
            private = root / 'private'; private.mkdir(); unit = root / 'gost.service'
            expected = 'a' * 64
            previous = {'runtime_sha256': expected, 'files_sha256': {}, 'previous_state': {}}
            (private / 'receipt.json').write_text(json.dumps(previous))
            original_unit = 'ExecStart=' + str(base / expected / 'tea-gost') + '\n'; unit.write_text(original_unit)
            payload = root / 'runtime.tar.gz'
            self.payload(payload)
            with tarfile.open(payload) as source:
                files = {name: source.extractfile(name).read() for name in ('tea-gost', 'build.json')}
            with tarfile.open(payload, 'w:gz') as target:
                for name, body in files.items():
                    info = tarfile.TarInfo(name); info.size = len(body); target.addfile(info, io.BytesIO(body))
            calls = []
            def failing_start(args):
                calls.append(args)
                if args[:2] == ['systemctl', 'restart'] and len([c for c in calls if c[:2] == ['systemctl', 'restart']]) == 1:
                    raise RuntimeError('Synthetic activation failure')
                return b''
            with patch.object(deployment, 'BASE', base), patch.object(deployment, 'PRIVATE', private), \
                 patch.object(deployment, 'UNIT', unit), patch.object(deployment, 'snapshot', return_value={}), \
                 patch.object(deployment, 'status', return_value={'existing_xray_unchanged': True}), \
                 patch.object(deployment, 'run', side_effect=failing_start):
                with self.assertRaises(RuntimeError): deployment.update_runtime(payload, expected)
            self.assertEqual(unit.read_text(), original_unit)
            self.assertEqual(json.loads((private / 'receipt.json').read_text()), previous)
            self.assertEqual(len([c for c in calls if c[:2] == ['systemctl', 'restart']]), 2)


if __name__ == '__main__': unittest.main()
