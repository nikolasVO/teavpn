"""Bootstrap trust boundary, credential handling and resumable local handoff."""
import base64
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

SPEC = importlib.util.spec_from_file_location('local_installer', Path(__file__).with_name('local_runtime_installer.py'))
client = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(client)
DEVICE = '24473a19-3996-42a6-879c-49eb2a01c0f2'
ROUTER = '50c3864a-c622-4a0d-a2ef-0ce95f817f78'
AGENT = '6a62c392-947e-4ec4-8ee2-333c455cc349'
TOKEN = 'tvfm_r_' + 'T' * 43
CODE = 'tven_' + 'C' * 43
PIN = 'SHA256:' + base64.b64encode(hashlib.sha256(b'factory host key').digest()).decode().rstrip('=')
TARGET = {'format': 1, 'device_id': DEVICE, 'router_id': ROUTER, 'ssh_fingerprint': PIN,
    'board_name': 'xiaomi,mi-router-ax3000t', 'openwrt': '25.12.6', 'serial': '55886/N5RJ21278',
    'hosts': ['192.168.32.1', '192.168.33.1']}


class LocalInstallerTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.base = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()

    def inventory(self):
        files = {'installer.py': b'# client', 'target.json': json.dumps(TARGET).encode(),
            'bootstrap_runtime_ota.py': b'# validator', 'legacy_runtime_migration.py': b'# transaction',
            'router_bootstrap_session.py': b'# session', 'manifest.json': b'{}',
            'payload-0': b'first', 'payload-1': b'second'}
        records = []
        for name, raw in files.items():
            (self.base / name).write_bytes(raw)
            records.append({'path': name, 'size': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
        (self.base / 'bundle-public.json').write_text(json.dumps({'format': 1, 'files': records}))
        self.stack.enter_context(patch.object(client.baseline, 'load_bundle', return_value={'files': [{'file': 'payload-0'}, {'file': 'payload-1'}]}))
        return records

    def test_target_accepts_only_private_hosts_exact_board_and_trusted_identity(self):
        (self.base / 'target.json').write_text(json.dumps(TARGET))
        self.assertEqual(client.load_target(self.base), TARGET)
        for change in ({'hosts': ['8.8.8.8']}, {'ssh_fingerprint': 'unknown'}, {'router_id': 'pilot'},
                {'board_name': 'other-router'}, {'admin_password': 'private-fixture'}):
            (self.base / 'target.json').write_text(json.dumps({**TARGET, **change}))
            with self.subTest(change=change), self.assertRaises((client.InstallError, ValueError)):
                client.load_target(self.base)

    def test_public_inventory_detects_tampering_and_forbids_credentials_paths(self):
        records = self.inventory()
        client.verify_public_inventory(self.base)
        (self.base / 'payload-0').write_bytes(b'tampered')
        with self.assertRaises(client.InstallError):
            client.verify_public_inventory(self.base)
        records[0]['path'] = 'ACCESS.txt'
        (self.base / 'bundle-public.json').write_text(json.dumps({'format': 1, 'files': records}))
        with self.assertRaises(client.InstallError):
            client.verify_public_inventory(self.base)

    def transport(self, key=b'factory host key'):
        transport = Mock()
        transport.get_remote_server_key.return_value.asbytes.return_value = key
        module = types.SimpleNamespace(Transport=Mock(return_value=transport),
            AuthenticationException=type('AuthError', (Exception,), {}), SSHException=type('SSHError', (Exception,), {}))
        self.stack.enter_context(patch.dict(sys.modules, {'paramiko': module}))
        self.stack.enter_context(patch.object(client.socket, 'create_connection'))
        return transport

    def test_wrong_host_key_never_reads_or_sends_admin_password(self):
        transport = self.transport(b'wrong key')
        with patch.object(client.getpass, 'getpass') as password:
            with self.assertRaisesRegex(client.InstallError, 'SSH_HOSTKEY_MISMATCH'):
                client.pinned_transport(TARGET)
        password.assert_not_called()
        transport.auth_password.assert_not_called()

    def test_trusted_pin_precedes_prompt_and_password_is_not_in_command(self):
        transport = self.transport()
        with patch.object(client.getpass, 'getpass', return_value='private-password') as password:
            connection, value = client.pinned_transport(TARGET)
        self.assertIs(connection, transport)
        self.assertEqual(value, 'private-password')
        password.assert_called_once()
        transport.auth_password.assert_called_once_with('root', 'private-password')
        transport.exec_command.assert_not_called()

    def test_public_report_cannot_contain_password_or_agent_token_fields(self):
        for value in ({'agent_token': TOKEN}, {'password': 'private-password'}):
            with self.assertRaises(client.InstallError):
                client.public_report(self.base, value)
        client.public_report(self.base, {'state': 'ready', 'management_confirmed': True})
        self.assertNotIn(TOKEN, (self.base / 'result.json').read_text())

    def test_public_report_works_when_windows_has_no_fchmod(self):
        with patch.object(client.os, 'fchmod', create=True) as chmod:
            del client.os.fchmod
            try:
                client.public_report(self.base, {'state': 'ready'})
            finally:
                client.os.fchmod = chmod
        self.assertEqual(json.loads((self.base / 'result.json').read_text()), {'state': 'ready'})

    def setup_run(self, state='healthy', enrolled=True):
        connection = Mock()
        self.stack.enter_context(patch.object(client, 'verify_public_inventory', return_value={'files': []}))
        self.stack.enter_context(patch.object(client, 'load_target', return_value=TARGET))
        self.stack.enter_context(patch.object(client, 'pinned_transport', return_value=(connection, 'private-password')))
        self.stack.enter_context(patch.object(client, 'assert_identity', return_value={
            'identity_matches': True, 'migration_state': state, 'management_enrolled': enrolled}))
        self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.stack.enter_context(patch.object(client, 'public_report'))
        self.stack.enter_context(patch.object(client.time, 'sleep'))
        return connection

    def test_healthy_registered_rerun_skips_payload_and_fresh_code(self):
        connection = self.setup_run()
        with patch.object(client.getpass, 'getpass', side_effect=AssertionError('Do not prompt again')), \
                patch.object(client, 'stage') as stage, patch.object(client, 'migration', return_value={'state': 'healthy'}) as migrate, \
                patch.object(client, 'enroll', return_value={'enrolled': True, 'confirmed': True, 'code': 'READY'}) as enroll:
            self.assertEqual(client.run(self.base), 0)
        stage.assert_not_called()
        self.assertEqual([item.args[2] for item in migrate.call_args_list], ['status'])
        enroll.assert_called_once_with(connection, TARGET, '')

    def test_active_rerun_polls_without_overwriting_in_use_payload(self):
        self.setup_run(state='installing')
        with patch.object(client.getpass, 'getpass', side_effect=AssertionError()), patch.object(client, 'stage') as stage, \
                patch.object(client, 'migration', side_effect=[{'state': 'installing'}, {'state': 'healthy'}]), \
                patch.object(client, 'enroll', return_value={'enrolled': True, 'confirmed': True, 'code': 'READY'}):
            self.assertEqual(client.run(self.base), 0)
        stage.assert_not_called()

    def test_rolled_back_status_stops_without_endless_reconnection(self):
        self.setup_run(state='installing')
        with patch.object(client, 'migration', return_value={'state': 'rolled_back'}), \
                self.assertRaisesRegex(client.InstallError, 'MIGRATION_ROLLED_BACK'):
            client.run(self.base)

    def test_lost_enrollment_reply_is_reported_unknown(self):
        with patch.object(client, 'remote', side_effect=OSError('private-error')):
            value = client.enroll(Mock(), TARGET, CODE)
        self.assertEqual(value['code'], 'ENROLLMENT_OUTCOME_UNKNOWN')

    def execute_enrollment(self, *, existing=False, lose_reply=False, wrong_serial=False, wrong_router=False):
        config = self.base / 'config'
        config.mkdir(exist_ok=True)
        runtime = self.base / 'run'
        runtime.mkdir(exist_ok=True)
        registration = {'version': 1, 'router_id': ROUTER, 'agent_id': AGENT, 'agent_token': TOKEN}
        core = types.SimpleNamespace(CONFIG=config, RUN=runtime,
            read_json=lambda *args: {'id': DEVICE}, lock=lambda *args: contextlib.nullcontext(), write_json=Mock())
        def cloud(path, body, token=None):
            if path == '/enroll':
                if lose_reply:
                    raise OSError('private-cloud-response-containing-secrets')
                self.assertEqual(body['identity']['serial'], TARGET['serial'])
                return {'kind': 'router', 'router_id': 'wrong' if wrong_router else ROUTER, 'agent_id': AGENT, 'agent_token': TOKEN}
            self.assertEqual(path, '/heartbeat')
            return {}
        fleet = types.SimpleNamespace(credentials=lambda: registration if existing else None,
            identity=lambda: {'serial': 'wrong-serial'} if wrong_serial else {'model': 'xiaomi-rd23'},
            cloud=Mock(side_effect=cloud), boot_id=lambda: AGENT, capabilities=lambda: ['runtime_update_v1'])
        original_read = Path.read_text
        def read(path, *args, **kwargs):
            if str(path) == '/etc/teavpn/bootstrap-migration/journal.json':
                return json.dumps({'state': 'healthy', 'deviceId': DEVICE})
            return original_read(path, *args, **kwargs)
        request = {key: TARGET[key] for key in ('device_id', 'router_id', 'serial')} | {'code': '' if existing else CODE}
        output = io.StringIO()
        with patch.dict(sys.modules, {'core': core, 'fleet_agent': fleet}), patch.object(Path, 'read_text', read), \
                patch.object(sys, 'stdin', io.StringIO(json.dumps(request))), contextlib.redirect_stdout(output), \
                patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)):
            try:
                exec(client.ENROLL_SCRIPT, {})
            except SystemExit as error:
                self.assertEqual(error.code, 0)
        text = output.getvalue()
        for secret in (CODE, TOKEN, 'private-cloud-response'):
            self.assertNotIn(secret, text)
        return json.loads(text), fleet, config

    def test_actual_enrollment_script_attests_factory_serial_and_durably_stores_key(self):
        result, fleet, config = self.execute_enrollment()
        self.assertTrue(result['confirmed'])
        stored = json.loads((config / 'fleet.json').read_text())
        self.assertEqual(stored['agent_token'], TOKEN)
        self.assertEqual((config / 'fleet.json').stat().st_mode & 0o777, 0o600)
        self.assertEqual([call.args[0] for call in fleet.cloud.call_args_list], ['/enroll', '/heartbeat'])

    def test_actual_enrollment_script_resumes_existing_key_without_consuming_code(self):
        result, fleet, config = self.execute_enrollment(existing=True)
        self.assertTrue(result['confirmed'])
        self.assertEqual([call.args[0] for call in fleet.cloud.call_args_list], ['/heartbeat'])
        self.assertFalse((config / 'fleet.json').exists())

    def test_lost_or_invalid_cloud_reply_does_not_leak_or_claim_success(self):
        for arguments in ({'lose_reply': True}, {'wrong_router': True}):
            with self.subTest(arguments=arguments):
                result, _, config = self.execute_enrollment(**arguments)
                self.assertEqual(result['code'], 'ENROLLMENT_OUTCOME_UNKNOWN')
                self.assertFalse(result['confirmed'])
                self.assertFalse((config / 'fleet.json').exists())

    def test_serial_conflict_is_rejected_before_using_code(self):
        result, fleet, _ = self.execute_enrollment(wrong_serial=True)
        self.assertEqual(result['code'], 'ENROLLMENT_FAILED')
        fleet.cloud.assert_not_called()


if __name__ == '__main__':
    unittest.main()
