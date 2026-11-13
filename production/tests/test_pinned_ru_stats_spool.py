"""Run with stdlib unittest as root on Linux; no DB, accounts or public traffic."""
import json
import os
import hashlib
from pathlib import Path
import sys
import tempfile
import threading
import time
import socket
import subprocess
import unittest

HERE = Path(__file__).resolve().parent
HELPERS = HERE if (HERE/'pinned_ru_stats.py').exists() else HERE.parents[1]/'deploy/teavpn'
sys.path.insert(0, str(HELPERS))
import pinned_ru_runtime as runtime
import pinned_ru_stats as stats


@unittest.skipUnless(os.geteuid() == 0, 'actual root file ownership is required')
class CounterSpoolTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='teavpn-spool-test-')
        self.directory = Path(self.temporary.name)
        self.previous_descriptor = stats.DESCRIPTOR
        stats.DESCRIPTOR = self.directory/'descriptor.json'
        runtime.atomic_json(stats.DESCRIPTOR, {'directory': str(self.directory),
            'binary': str(self.directory/'absent-binary'), 'binary_sha256': '0'*64,
            'stats_address': '127.0.0.1:19085', 'accounting': 'ingress'})

    def tearDown(self):
        stats.DESCRIPTOR = self.previous_descriptor
        self.temporary.cleanup()

    def snapshot(self, sampled_ns=100, count=10):
        return {'generation': '00000000-0000-4000-8000-000000000001:123:456',
            'sampled_ns': sampled_ns, 'billable': True,
            'xray': {'stat': [{'name': 'user>>>fixture>>>traffic>>>uplink', 'value': str(count)}]}}

    def test_immutable_same_generation_receipts_and_idempotent_ack(self):
        first = stats.persist_snapshot(self.directory, self.snapshot())
        self.assertEqual(stats.persist_snapshot(self.directory, self.snapshot()), first)
        second = stats.persist_snapshot(self.directory, self.snapshot(200, 20))
        self.assertNotEqual(first, second)
        self.assertEqual(len(stats.drained(self.directory)), 2)
        self.assertEqual(stats.ack([first]), {'acked': 1})
        self.assertEqual(stats.ack([first]), {'acked': 0})
        self.assertEqual([row['spool_id'] for row in stats.drained(self.directory)], [second])
        self.assertEqual((self.directory/'stats-spool').stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.directory/'stats-spool'/(second+'.json')).stat().st_mode & 0o777, 0o600)

    def test_stopped_core_delivers_unacked_receipts(self):
        identity = stats.persist_snapshot(self.directory, self.snapshot())
        sampled = stats.sample()
        self.assertFalse(sampled['running'])
        self.assertNotIn('generation', sampled)
        self.assertEqual(sampled['drained'][0]['spool_id'], identity)

    def test_unplanned_exit_records_accounting_gap(self):
        runtime.atomic_json(self.directory/'process.json', {'pid': 2147483647, 'started': '0',
            'command': ['/missing/core'], 'billable': True})
        runtime.stop(self.directory)
        gap = stats.private_json(self.directory/'accounting-gap.json')
        self.assertEqual(gap['reason'], 'process_exited_before_drain')
        self.assertTrue(gap['final_counter_receipt_missing'])

    def test_infrastructure_does_not_create_billing_receipts(self):
        self.assertIsNone(stats.drain_before_stop(self.directory, {'billable': False}))
        self.assertEqual(stats.drained(self.directory), [])

    def test_listener_inode_belongs_to_exact_process(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen()
            port = listener.getsockname()[1]
            identity = runtime.process_identity(os.getpid())
            self.assertTrue(runtime.owns_listener(identity, '127.0.0.1', port))
            other = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(10)'])
            try:
                self.assertFalse(runtime.owns_listener(runtime.process_identity(other.pid), '127.0.0.1', port))
            finally:
                other.terminate()
                other.wait()

    def test_dual_stack_wildcard_listener_is_owned(self):
        with socket.socket(socket.AF_INET6) as listener:
            listener.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            listener.bind(('::', 0))
            listener.listen()
            port = listener.getsockname()[1]
            with socket.create_connection(('127.0.0.1', port), timeout=1):
                self.assertTrue(runtime.owns_listener(runtime.process_identity(os.getpid()), '0.0.0.0', port))

    def test_stats_descriptor_cannot_sample_a_foreign_process_listener(self):
        binary = Path(sys.executable).resolve()
        process = subprocess.Popen([str(binary), '-c', 'import time;time.sleep(10)'])
        try:
            deadline = time.monotonic()+2
            while True:
                identity = runtime.process_identity(process.pid)
                if identity and identity['command'] and identity['command'][0] == os.fsencode(binary):
                    break
                if time.monotonic() >= deadline:
                    self.fail('fixture executable did not become observable')
                time.sleep(.01)
            runtime.atomic_json(self.directory/'process.json', {'pid': process.pid,
                'started': identity['started'], 'command': [value.decode() for value in identity['command']],
                'billable': True})
            with socket.socket() as listener:
                listener.bind(('127.0.0.1', 0))
                listener.listen()
                settings = {'binary': str(binary), 'binary_sha256': hashlib.sha256(binary.read_bytes()).hexdigest(),
                    'stats_address': '127.0.0.1:'+str(listener.getsockname()[1])}
                with self.assertRaisesRegex(ValueError, 'listener does not belong'):
                    stats._live_sample(settings, self.directory)
        finally:
            process.terminate()
            process.wait()

    @unittest.skipUnless(os.environ.get('TEAVPN_TEST_XRAY_BINARY'), 'reviewed actual Linux Xray binary is optional')
    def test_occupied_foreign_listener_never_becomes_ready(self):
        binary = Path(os.environ['TEAVPN_TEST_XRAY_BINARY'])
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen()
            port = listener.getsockname()[1]
            config = {'inbounds': [{'listen': '127.0.0.1', 'port': port, 'protocol': 'vless',
                'settings': {'decryption': 'none', 'clients': []}}],
                'outbounds': [{'protocol': 'blackhole'}]}
            with self.assertRaises(RuntimeError):
                runtime.apply(self.directory, binary, hashlib.sha256(binary.read_bytes()).hexdigest(), config)
            self.assertFalse((self.directory/'application.json').exists())
            with socket.create_connection(('127.0.0.1', port), timeout=1):
                pass

    @unittest.skipUnless(os.environ.get('TEAVPN_TEST_XRAY_BINARY'), 'reviewed actual Linux Xray binary is optional')
    def test_actual_same_config_restart_has_owned_api_and_final_receipt(self):
        binary = Path(os.environ['TEAVPN_TEST_XRAY_BINARY'])
        ports = []
        for _ in range(2):
            with socket.socket() as reservation:
                reservation.bind(('127.0.0.1', 0))
                ports.append(reservation.getsockname()[1])
        config = {'inbounds': [{'listen': '127.0.0.1', 'port': ports[0], 'protocol': 'vless',
            'settings': {'decryption': 'none', 'clients': []}},
            {'listen': '127.0.0.1', 'port': ports[1], 'tag': 'api-in', 'protocol': 'dokodemo-door',
             'settings': {'address': '127.0.0.1'}}], 'stats': {},
            'api': {'tag': 'api', 'services': ['StatsService']},
            'routing': {'rules': [{'type': 'field', 'inboundTag': ['api-in'], 'outboundTag': 'api'}]},
            'outbounds': [{'protocol': 'blackhole'}]}
        digest = hashlib.sha256(binary.read_bytes()).hexdigest()
        runtime.atomic_json(stats.DESCRIPTOR, {'directory': str(self.directory), 'binary': str(binary),
            'binary_sha256': digest, 'stats_address': '127.0.0.1:'+str(ports[1]), 'accounting': 'ingress'})
        try:
            first = runtime.apply(self.directory, binary, digest, config, accounting='ingress')
            first_sample = stats.sample()
            second = runtime.apply(self.directory, binary, digest, config, accounting='ingress')
            self.assertNotEqual(first['process_generation'], second['process_generation'])
            sampled = stats.sample()
            self.assertNotEqual(sampled['generation'], first_sample['generation'])
            self.assertEqual(sampled['drained'][0]['generation'], first_sample['generation'])
            self.assertNotIn('accounting_gap', sampled)
        finally:
            runtime.stop(self.directory)

    def test_corrupt_counters_cannot_be_billed_or_acknowledged(self):
        identity = stats.persist_snapshot(self.directory, self.snapshot())
        path = self.directory/'stats-spool'/(identity+'.json')
        document = json.loads(path.read_text())
        document['xray']['stat'][0]['value'] = '999999'
        runtime.atomic_json(path, document)
        with self.assertRaisesRegex(ValueError, 'checksum'):
            stats.drained(self.directory)
        with self.assertRaisesRegex(ValueError, 'checksum'):
            stats.ack([identity])
        self.assertTrue(path.exists())

    def test_ack_rejects_paths_duplicates_and_unbounded_batches(self):
        identity = stats.persist_snapshot(self.directory, self.snapshot())
        for invalid in [['../escape'], [identity, identity], ['f'*64]*257, ['A'*64]]:
            with self.assertRaises(ValueError):
                stats.ack(invalid)
        self.assertEqual(len(stats.drained(self.directory)), 1)

    def test_receipt_owner_and_mode_are_enforced(self):
        identity = stats.persist_snapshot(self.directory, self.snapshot())
        path = self.directory/'stats-spool'/(identity+'.json')
        path.chmod(0o644)
        with self.assertRaises(ValueError):
            stats.drained(self.directory)
        path.chmod(0o600)
        os.chown(path, 65534, -1)
        with self.assertRaises(ValueError):
            stats.drained(self.directory)

    def test_full_spool_preserves_existing_unacked_receipts(self):
        previous = stats.MAX_SPOOL_FILES
        stats.MAX_SPOOL_FILES = 2
        try:
            stats.persist_snapshot(self.directory, self.snapshot(100, 10))
            stats.persist_snapshot(self.directory, self.snapshot(200, 20))
            with self.assertRaisesRegex(ValueError, 'full'):
                stats.persist_snapshot(self.directory, self.snapshot(300, 30))
            self.assertEqual(len(stats.drained(self.directory)), 2)
        finally:
            stats.MAX_SPOOL_FILES = previous

    def test_bounded_oldest_batch_does_not_starve_larger_first_receipt(self):
        for value in range(25):
            stats.persist_snapshot(self.directory, self.snapshot(100 + value, value))
        first = stats.drained(self.directory)
        self.assertEqual(len(first), 16)
        self.assertEqual([row['sampled_ns'] for row in first], list(range(100, 116)))
        stats.ack([row['spool_id'] for row in first])
        self.assertEqual(len(stats.drained(self.directory)), 9)
        previous = stats.MAX_BATCH_BYTES
        stats.MAX_BATCH_BYTES = 1
        try:
            self.assertEqual(len(stats.drained(self.directory)), 1)
        finally:
            stats.MAX_BATCH_BYTES = previous

    def test_current_sample_holds_manager_shared_lock_until_watermark(self):
        entered, release, exclusive = threading.Event(), threading.Event(), threading.Event()
        previous = stats._live_sample
        errors = []
        def held_sample(settings, directory):
            entered.set()
            if not release.wait(3):
                raise TimeoutError('unit sample was not released')
            return self.snapshot()
        def sample_thread():
            try:
                stats.sample()
            except Exception as error:
                errors.append(error)
        def reset_thread():
            with runtime.manager_lock(self.directory):
                exclusive.set()
        stats._live_sample = held_sample
        try:
            reader = threading.Thread(target=sample_thread)
            reader.start()
            self.assertTrue(entered.wait(1))
            writer = threading.Thread(target=reset_thread)
            writer.start()
            self.assertFalse(exclusive.wait(.1))
            release.set()
            reader.join(3)
            writer.join(3)
            self.assertFalse(errors)
            self.assertTrue(exclusive.is_set())
        finally:
            release.set()
            stats._live_sample = previous


if __name__ == '__main__':
    unittest.main()
