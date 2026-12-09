import hashlib
import io
import json
import tarfile
import unittest
from unittest.mock import patch

from deploy.teavpn import naive_lab as lab, naive_lab_remote as remote
from deploy.teavpn import check_client_paths as paths


class NaiveLabTests(unittest.TestCase):
    def archive(self, symlink=False):
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode='w:xz') as archive:
            member = tarfile.TarInfo('../../unsafe/naive')
            member.size = 3
            if symlink: member.type = tarfile.SYMTYPE; member.linkname = '/etc/shadow'
            archive.addfile(member, io.BytesIO(b'bin'))
        return raw.getvalue()

    def test_only_exact_verified_binary_bytes_are_read_without_extracting_paths(self):
        raw = self.archive()
        self.assertEqual(lab.extract_binary(raw, hashlib.sha256(raw).hexdigest(), 'naive'), b'bin')
        with self.assertRaises(ValueError): lab.extract_binary(raw, '0'*64, 'naive')
        raw = self.archive(True)
        with self.assertRaises(ValueError): lab.extract_binary(raw, hashlib.sha256(raw).hexdigest(), 'naive')

    def test_pinned_ssh_never_accepts_unknown_host_keys_or_password_prompt(self):
        args = lab.ssh_base({'ssh_config': '/private/config'})
        self.assertIn('StrictHostKeyChecking=yes', args)
        self.assertIn('BatchMode=yes', args)
        self.assertIn('/private/config', args)

    def test_client_has_one_authenticated_tls_upstream_and_loopback_only(self):
        value = lab.client_config(1080, 1443, 'a'*20, 'b'*30)
        self.assertEqual(value['listen'], 'socks://127.0.0.1:1080')
        self.assertTrue(value['proxy'].startswith('https://'))
        self.assertNotIn('direct', json.dumps(value))
        self.assertNotIn('ignore-certificate', json.dumps(value))
        with self.assertRaises(ValueError): lab.client_config(1, 2, 'x\n', 'b'*30)

    def test_server_is_h2_authenticated_local_and_does_not_enable_acme(self):
        config = remote.caddyfile('/var/tmp/lab', 1443, 'a'*20, 'b'*30)
        for option in ['bind 127.0.0.1', 'admin off', 'auto_https off', 'protocols h2',
                       'basic_auth', 'probe_resistance', 'ports 443', 'deny 0.0.0.0/8']:
            self.assertIn(option, config)
        self.assertNotIn('0.0.0.0:1443', config)

    def test_profiles_never_print_or_forward_user_credentials(self):
        profile = {'outbounds': [{'protocol': 'vless', 'settings': {'vnext': [{'address': '8.8.8.8',
            'port': 443, 'users': [{'id': 'secret-owner'}]}]}, 'streamSettings': {'network': 'tcp', 'security': 'reality'}}]}
        with patch.object(paths.worker, 'probe_endpoint', return_value={'stage': 'tcp_reachable'}) as probe:
            result = paths.measure(profile)
        self.assertFalse(result['restrictions_verified'])
        self.assertFalse(result['authenticated_tunnels_tested'])
        self.assertNotIn('secret-owner', json.dumps(result))
        self.assertNotIn('secret-owner', json.dumps(probe.call_args.args[0]))
        with self.assertRaises(ValueError): paths.measure({'outbounds': []})


if __name__ == '__main__': unittest.main()
