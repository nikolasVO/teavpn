"""First-hop evidence must be bounded, private and independent of VPN health."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'package/files/usr/lib/teavpn'))
import core
import worker


def route(address='8.8.8.8', https=True):
    return {'protocol': 'vless', 'settings': {'vnext': [{'address': address, 'port': 443,
        'users': [{'id': 'private-user-identity'}]}]}, 'streamSettings': {
        'network': 'xhttp' if https else 'tcp', 'security': 'tls' if https else 'reality',
        'tlsSettings': {'serverName': 'example.org'}, 'realitySettings': {'serverName': 'example.net'}}}


class PathTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        p = patch.multiple(core, RUN=root/'run', CONFIG=root/'config')
        p.start(); self.addCleanup(p.stop)
        p = patch.object(worker.time, 'time', return_value=1800000000)
        self.clock = p.start(); self.addCleanup(p.stop)
        self.config = {'enabled': True, 'country': 'NL', 'bypass_domains': []}
        self.lease = {'country': 'NL', 'valid_until': datetime.fromtimestamp(1800000600, timezone.utc).isoformat()}
        core.write_json(core.CONFIG/'settings.json', self.config)
        self.config = core.settings()
        core.write_json(core.CONFIG/'device.json', {'access_token': 'private-fixture-token'})
        core.write_json(core.RUN/'lease.json', self.lease)
        core.write_json(core.RUN/'xray.json', {'outbounds': [route(), route(https=False)]})
        worker.persist({'version': 1, 'fingerprint': 'generation',
            'xrayFileDigest': hashlib.sha256((core.RUN/'xray.json').read_bytes()).hexdigest()})
        self.wan = {'up': True, 'l3_device': 'eth1', 'ipv4-address': [{'address': '192.168.7.2', 'mask': 24}]}

    def diagnose(self, failed=True):
        worker.diagnose_paths(self.config, self.lease, 'generation', failed)

    def test_only_public_numeric_validated_endpoints_and_no_duplicate_tcp_probes(self):
        routes = [route(), route(), route(https=False), route(https=False)]
        routes += [route(host) for host in ['localhost', '127.0.0.1', '192.168.1.1', '224.0.0.1', '::1']]
        values = worker.path_endpoints({'outbounds': routes + [{'protocol': 'freedom'}]})
        self.assertEqual(len(values), 2)
        self.assertNotIn('private-user-identity', json.dumps(values))

    def test_real_tcp_connection_closes_without_sending_reality_credentials(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0)); listener.listen(1)
            value = worker.probe_endpoint({'address': '127.0.0.1', 'port': listener.getsockname()[1],
                'server_name': '', 'transport': 'reality-tcp'})
            connection, _ = listener.accept()
            with connection:
                self.assertEqual(connection.recv(1), b'')
        self.assertEqual(value['stage'], 'tcp_reachable')
        self.assertNotIn('127.0.0.1', json.dumps(value))

    def test_https_stages_never_confuse_website_with_authenticated_tunnel(self):
        endpoint = worker.path_endpoints({'outbounds': [route()]})[0]
        for rc, output, stage in [(0, '403 0.1 0.2', 'https_reachable'),
            (28, '000 0 0', 'tcp_unreachable'), (60, '000 0.1 0', 'tls_unavailable'),
            (28, '000 0.1 0.2', 'http_unavailable'), (0, 'private-server-response', 'unknown'),
            (0, '204 nan inf', 'unknown')]:
            with self.subTest(stage=stage, output=output), patch.object(core, 'command',
                    return_value=subprocess.CompletedProcess([], rc, output, 'private-stderr')) as call:
                value = worker.probe_endpoint(endpoint)
                self.assertEqual(value['stage'], stage)
                args = call.call_args.args[0]
                self.assertIn('--resolve', args)
                self.assertIn('example.org:443:8.8.8.8', args)
                self.assertIn('--head', args)
                self.assertNotIn('--insecure', args)
                self.assertNotIn('--location', args)
                self.assertNotIn('private', json.dumps(value))

    def test_optional_diagnostics_exception_is_unknown(self):
        with patch.object(core, 'command', side_effect=core.Error('private-error')):
            self.assertEqual(worker.probe_endpoint(worker.path_endpoints({'outbounds': [route()]})[0])['stage'], 'unknown')

    def test_rate_limit_and_network_change_with_private_ram_only_receipts(self):
        with patch.object(core, 'ubus', return_value=self.wan), patch.object(worker, 'probe_endpoint',
                return_value={'stage': 'tcp_reachable'}) as probe:
            self.diagnose(); self.diagnose()
            self.assertEqual(probe.call_count, 2)
            self.clock.return_value += 301
            self.diagnose()
            self.assertEqual(probe.call_count, 4)
            self.wan['ipv4-address'][0]['address'] = '192.168.8.2'
            self.diagnose()
            self.assertEqual(probe.call_count, 6)
        raw = (core.RUN/'path-health.json').read_text()
        self.assertNotIn('192.168.', raw); self.assertNotIn('private-user', raw)
        self.assertEqual((core.RUN/'path-health.json').stat().st_mode & 0o777, 0o600)
        self.assertFalse((core.CONFIG/'path-health.json').exists())

    def test_large_pool_rotates_four_at_a_time_and_caps_history(self):
        endpoints = [{'index': i} for i in range(10)]
        seen = []
        with patch.object(worker, 'path_endpoints', return_value=endpoints), \
                patch.object(core, 'ubus', return_value=self.wan), \
                patch.object(worker, 'probe_endpoint', side_effect=lambda row: seen.append(row['index']) or {}) as probe:
            for attempt in range(20):
                self.clock.return_value = 1800000000 + attempt*301
                # Keep a valid lease without changing the snapshot being tested.
                with patch.object(worker, 'valid_lease', return_value=True): self.diagnose()
            self.assertEqual(probe.call_count, 80)
        self.assertEqual(seen[:12], [0,1,2,3,4,5,6,7,8,9,0,1])
        self.assertEqual(len(core.read_json(core.RUN/'path-events.json')['events']), 16)

    def test_healthy_baseline_is_less_frequent_than_failure_probes(self):
        with patch.object(core, 'ubus', return_value=self.wan), patch.object(worker, 'probe_endpoint', return_value={}) as probe:
            self.diagnose(False)
            self.clock.return_value += 301
            self.diagnose(False)
            self.assertEqual(probe.call_count, 2)
            self.diagnose(True)
            self.assertEqual(probe.call_count, 4)

    def test_disable_expiry_generation_change_and_changed_file_prevent_probes(self):
        with patch.object(core, 'ubus', return_value=self.wan), patch.object(worker, 'probe_endpoint') as probe:
            for mode in ['disabled', 'expired', 'generation', 'digest']:
                with self.subTest(mode=mode):
                    if mode == 'disabled': core.write_json(core.CONFIG/'settings.json', {**self.config, 'enabled': False})
                    elif mode == 'expired': self.clock.return_value = 1800000900
                    elif mode == 'generation': worker.persist({**worker.runtime(), 'fingerprint': 'other'})
                    else: core.write_json(core.RUN/'xray.json', {'outbounds': [route('1.1.1.1')]})
                    self.diagnose()
                    core.write_json(core.CONFIG/'settings.json', self.config)
                    self.clock.return_value = 1800000000
                    worker.persist({**worker.runtime(), 'fingerprint': 'generation'})
            probe.assert_not_called()

    def test_delayed_results_are_discarded_after_lease_change(self):
        def change(_):
            core.write_json(core.RUN/'lease.json', {**self.lease, 'country': 'DE'})
            return {'stage': 'tcp_reachable'}
        with patch.object(core, 'ubus', return_value=self.wan), patch.object(worker, 'probe_endpoint', side_effect=change):
            self.diagnose()
        self.assertFalse((core.RUN/'path-health.json').exists())

    def test_strict_policy_and_missing_wan_do_not_generate_network_probes(self):
        with patch.object(worker, 'probe_endpoint') as probe:
            with patch.object(worker.pinned_ru, 'enrolled', return_value=True): self.diagnose()
            with patch.object(core, 'ubus', return_value={'up': False}): self.diagnose()
            probe.assert_not_called()


if __name__ == '__main__': unittest.main()
