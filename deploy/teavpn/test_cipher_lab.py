import subprocess
import unittest
from unittest.mock import patch

from deploy.teavpn import cipher_lab as lab


class CipherLabTests(unittest.TestCase):
    def response(self, body=None):
        return b'HTTP/1.0 200 ok\r\nContent-Type: application/octet-stream\r\n\r\n' + (
            lab.payload('large.bin') if body is None else body)

    def diagnostic(self, suite=None):
        return ('Protocol version: TLSv1.3\nCiphersuite: ' + (suite or lab.CASES['sm4-gcm']) +
                '\nVerification: OK\n')

    def assess(self, response=None, diagnostic=None, code=0, timed_out=False):
        return lab.assess(self.response() if response is None else response,
                          self.diagnostic() if diagnostic is None else diagnostic,
                          code, timed_out, 'sm4-gcm', 'large.bin')

    def test_requires_exact_file_hash_not_just_successful_handshake_or_length(self):
        self.assertTrue(self.assess()['passed'])
        for body in [b'', lab.payload('large.bin')[:18000], b'x' * lab.SIZES['large.bin']]:
            with self.subTest(length=len(body)):
                self.assertFalse(self.assess(response=self.response(body))['passed'])

    def test_fallback_cipher_unverified_tls_and_wrong_protocol_never_pass(self):
        for diagnostic in [self.diagnostic(lab.CASES['aes']),
                           self.diagnostic().replace('TLSv1.3', 'TLSv1.2'),
                           self.diagnostic().replace('Verification: OK', 'Verification error: untrusted')]:
            with self.subTest(diagnostic=diagnostic):
                self.assertFalse(self.assess(diagnostic=diagnostic)['passed'])

    def test_failure_after_full_response_and_timeout_never_pass(self):
        self.assertFalse(self.assess(code=1)['passed'])
        result = self.assess(code=None, timed_out=True)
        self.assertFalse(result['passed'])
        self.assertEqual(result['failure'], 'timeout_not_proof_of_filtering')

    def test_numeric_target_and_hostname_cannot_inject_requests_or_options(self):
        for address, port, name in [('example.com', 443, 'localhost'), ('0.0.0.0', 443, 'localhost'),
                                    ('224.0.0.1', 443, 'localhost'), ('127.0.0.1', 0, 'localhost'),
                                    ('127.0.0.1', 443, 'x\r\nInjected: yes'),
                                    ('127.0.0.1', 443, '-verify_quiet')]:
            with self.subTest(address=address, port=port, name=name), self.assertRaises(ValueError):
                lab.validate_target(address, port, name)
        self.assertEqual(lab.validate_target('::1', 8443, 'localhost'), '[::1]:8443')

    def test_client_enforces_one_suite_and_same_authentication_without_proxy(self):
        result = subprocess.CompletedProcess([], 0, self.response(), self.diagnostic().encode())
        with patch.object(lab, 'run', return_value=result) as run:
            self.assertTrue(lab.probe('/binary', '127.0.0.1', 8443, 'localhost', '/lab/ca.pem',
                                      'sm4-gcm', 'large.bin')['passed'])
        args = run.call_args.args[1]
        self.assertEqual(args[args.index('-ciphersuites') + 1], lab.CASES['sm4-gcm'])
        self.assertEqual(args[args.index('-sigalgs') + 1], 'sm2sig_sm3')
        self.assertEqual(args[args.index('-groups') + 1], 'SM2')
        self.assertIn('-verify_return_error', args)
        self.assertIn('-verify_hostname', args)
        self.assertIn('-tls1_3', args)
        self.assertNotIn('-proxy', args)

    def test_timeout_preserves_received_byte_count_and_never_claims_filtering(self):
        with patch.object(lab, 'run', side_effect=subprocess.TimeoutExpired([], 1,
                           output=self.response(lab.payload('large.bin')[:17000]),
                           stderr=self.diagnostic().encode())):
            result = lab.probe('/binary', '127.0.0.1', 8443, 'localhost', '/lab/ca.pem',
                               'sm4-gcm', 'large.bin', timeout=1)
        self.assertEqual(result['body_bytes'], 17000)
        self.assertEqual(result['failure'], 'timeout_not_proof_of_filtering')
        self.assertFalse(result['passed'])


if __name__ == '__main__':
    unittest.main()
