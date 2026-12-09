import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from deploy.teavpn import gost_lab as runner
from deploy.teavpn.gost_tls import lab


class GostLabTests(unittest.TestCase):
    def diagnostic(self, case='kuznyechik-l'):
        return f'Protocol version: TLSv1.3\nCiphersuite: {lab.CASES[case][0]}\nVerification: OK\n'

    def response(self, body=None):
        return b'HTTP/1.0 200 ok\r\n\r\n' + (lab.payload('large.bin') if body is None else body)

    def test_exact_gost_handshake_and_complete_content_are_both_required(self):
        good = lab.assess(self.response(), self.diagnostic(), 0, False, 'kuznyechik-l', 'large.bin')
        self.assertTrue(good['passed'])
        for response, diagnostic, code, timeout in [
            (self.response(b'x' * lab.SIZES['large.bin']), self.diagnostic(), 0, False),
            (self.response(lab.payload('large.bin')[:18000]), self.diagnostic(), 0, False),
            (self.response(), self.diagnostic('aes-rsa'), 0, False),
            (self.response(), self.diagnostic().replace('TLSv1.3', 'TLSv1.2'), 0, False),
            (self.response(), self.diagnostic().replace('Verification: OK', ''), 0, False),
            (self.response(), self.diagnostic(), 1, False),
            (self.response(), self.diagnostic(), None, True),
        ]:
            with self.subTest(code=code, timeout=timeout):
                self.assertFalse(lab.assess(response, diagnostic, code, timeout, 'kuznyechik-l', 'large.bin')['passed'])

    def test_server_requires_client_certificate_and_exact_suite(self):
        pairs = {'server': ('/private/server.pem', '/private/server.key'),
                 'client': ('/private/client.pem', '/private/client.key')}
        args = lab.server_args(1443, 'kuznyechik-l', pairs)
        self.assertEqual(args[args.index('-accept') + 1], '127.0.0.1:1443')
        self.assertEqual(args[args.index('-Verify') + 1], '1')
        self.assertIn('-verify_return_error', args)
        self.assertIn('-quiet', args)
        self.assertEqual(args[args.index('-ciphersuites') + 1], lab.CASES['kuznyechik-l'][0])
        self.assertIn('-verify_hostname', lab.client_args('127.0.0.1:1443', 'kuznyechik-l', pairs))

    def test_inner_vless_has_no_public_listener_or_unrestricted_exit(self):
        identity = '11111111-1111-4111-8111-111111111111'
        server = lab.xray_config('server', 1234, identity, fixture_port=9999)
        self.assertEqual(server['inbounds'][0]['listen'], '127.0.0.1')
        rules = server['routing']['rules']
        self.assertEqual(rules[0]['ip'], ['127.0.0.1/32'])
        self.assertEqual(rules[0]['port'], '9999')
        self.assertEqual(rules[-1]['outboundTag'], 'deny')
        client = lab.xray_config('client', 5555, identity, target_port=1234)
        self.assertEqual(len(client['outbounds']), 1)
        self.assertEqual(client['outbounds'][0]['protocol'], 'vless')
        self.assertEqual(client['outbounds'][0]['settings']['vnext'][0]['address'], '127.0.0.1')

    def test_container_is_offline_unprivileged_and_does_not_mount_host_secrets(self):
        args = runner.docker_args('sha256:example', 'lab', 3)
        self.assertEqual(args[args.index('--network') + 1], 'none')
        self.assertEqual(args[args.index('--cap-drop') + 1], 'ALL')
        self.assertIn('--read-only', args)
        self.assertIn('no-new-privileges', args)
        self.assertNotIn('--privileged', args)
        self.assertNotIn('-v', args)
        self.assertNotIn('--publish', args)

    def test_stale_or_tampered_dependency_is_rejected_without_fetching(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'engine.tar.gz').write_bytes(b'changed source')
            with patch.object(runner, 'WORK', root), patch.object(runner.urllib.request, 'urlopen') as fetch:
                with self.assertRaises(ValueError):
                    runner.fetch('engine', {'engine': {'sha256': '0' * 64}})
                fetch.assert_not_called()

    def test_macos_or_wrong_architecture_executable_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / 'xray'
            for value in [b'\xcf\xfa\xed\xfe' + b'\0' * 16,
                          b'\x7fELF\x02\x01' + b'\0' * 12 + b'\xb7\x00']:
                file.write_bytes(value)
                with self.assertRaises(ValueError):
                    runner.validate_xray(file)

    def test_timeout_removes_only_the_named_ephemeral_container(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'settings.json').write_text(json.dumps({'source_digest': runner.source_digest(),
                'image_id': 'sha256:example', 'xray_sha256': '0' * 64}))
            with patch.object(runner, 'WORK', root), patch.object(runner.subprocess, 'run',
                    side_effect=[subprocess.TimeoutExpired([], 180), subprocess.CompletedProcess([], 0)]) as run:
                with self.assertRaises(subprocess.TimeoutExpired):
                    runner.selftest(3)
                start, cleanup = run.call_args_list
                name = start.args[0][start.args[0].index('--name') + 1]
                self.assertEqual(cleanup.args[0], ['docker', 'rm', '-f', name])


if __name__ == '__main__':
    unittest.main()
