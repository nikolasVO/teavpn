"""Exercise the router-side interactive handoff without SSH or live devices."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
import warnings
from unittest.mock import Mock, patch


BUILD = Path(__file__).resolve().parent


def module(name, filename):
    spec = importlib.util.spec_from_file_location(name, BUILD / filename)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


client = module('session_test_client', 'local_runtime_installer.py')
with patch.dict(sys.modules, {'installer': client}):
    session = module('session_test_subject', 'router_bootstrap_session.py')

DEVICE = '24473a19-3996-42a6-879c-49eb2a01c0f2'
ROUTER = '50c3864a-c622-4a0d-a2ef-0ce95f817f78'
AGENT = '4092a552-d305-42fa-9dfa-32a4f8337765'
CODE = 'tven_' + 'c' * 43
TOKEN = 'tvfm_r_' + 't' * 43
PRIVATE = 'private-test-value-do-not-print'
TARGET = {'device_id': DEVICE, 'router_id': ROUTER, 'serial': '55886/N5RJ21278'}
HEALTHY = {'state': 'healthy', 'deviceId': DEVICE}
READY = {'enrolled': True, 'confirmed': True, 'code': 'READY'}
UNKNOWN = {'enrolled': False, 'confirmed': False, 'code': 'ENROLLMENT_OUTCOME_UNKNOWN'}


class SessionFlowTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.output = self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.verify = self.stack.enter_context(patch.object(session.installer, 'verify_public_inventory'))
        self.target = self.stack.enter_context(patch.object(session.installer, 'load_target', return_value=TARGET))
        self.identity = self.stack.enter_context(patch.object(session.migration, 'identity'))
        self.status = self.stack.enter_context(patch.object(session.migration, 'status', return_value=HEALTHY))
        self.plan = self.stack.enter_context(patch.object(session.migration, 'plan'))
        self.launch = self.stack.enter_context(patch.object(session.migration, 'launch'))
        self.registered = self.stack.enter_context(patch.object(session, 'existing_registration', return_value=False))
        self.prompt = self.stack.enter_context(patch.object(session, 'read_enrollment_code', return_value=CODE))
        self.enroll = self.stack.enter_context(patch.object(session, 'enroll_here', return_value=READY))
        self.sleep = self.stack.enter_context(patch.object(session.time, 'sleep'))
        self.bundle = Path('/reviewed-bundle')

    def test_relative_bundle_is_rejected_before_verification_or_router_access(self):
        with self.assertRaisesRegex(session.SessionError, '^ABSOLUTE_BUNDLE_REQUIRED$'):
            session.install(Path('relative-bundle'))
        self.verify.assert_not_called()
        self.identity.assert_not_called()
        self.launch.assert_not_called()
        self.prompt.assert_not_called()

    def test_healthy_resume_skips_migration_and_enrolled_resume_needs_no_code(self):
        self.registered.return_value = True
        self.assertEqual(session.install(self.bundle), 0)
        self.identity.assert_called_once_with(DEVICE)
        self.plan.assert_not_called()
        self.launch.assert_not_called()
        self.prompt.assert_not_called()
        self.enroll.assert_called_once_with(TARGET, '')

    def test_failed_preflight_can_retry_and_prompt_only_after_healthy_commit(self):
        calls = []
        states = iter(({'state': 'failed'}, {'state': 'installing', 'deviceId': DEVICE},
                       {'state': 'awaiting_health', 'deviceId': DEVICE}, HEALTHY))

        def status():
            value = next(states)
            calls.append(value['state'])
            return value

        self.status.side_effect = status
        self.plan.side_effect = lambda *_: calls.append('plan')
        self.launch.side_effect = lambda *_: calls.append('launch')
        self.prompt.side_effect = lambda *_: calls.append('prompt') or CODE
        self.assertEqual(session.install(self.bundle), 0)
        self.assertEqual(calls, ['failed', 'plan', 'launch', 'installing', 'awaiting_health', 'healthy', 'prompt'])
        self.enroll.assert_called_once_with(TARGET, CODE)
        self.assertNotIn(CODE, self.output.getvalue())

    def test_active_resume_never_replans_and_waits_before_requesting_code(self):
        self.status.side_effect = [{'state': 'installing', 'deviceId': DEVICE}, HEALTHY]
        self.assertEqual(session.install(self.bundle), 0)
        self.plan.assert_not_called()
        self.launch.assert_called_once_with(self.bundle, DEVICE)
        self.prompt.assert_called_once()

    def test_awaiting_health_resume_does_not_request_a_second_install(self):
        self.status.side_effect = [{'state': 'awaiting_health', 'deviceId': DEVICE}, HEALTHY]
        self.registered.return_value = True
        self.assertEqual(session.install(self.bundle), 0)
        self.plan.assert_not_called()
        self.prompt.assert_not_called()

    def test_wrong_journal_device_stops_before_changes_or_code_prompt(self):
        self.status.return_value = {'state': 'healthy', 'deviceId': ROUTER}
        with self.assertRaisesRegex(session.SessionError, 'DEVICE_ID_MISMATCH'):
            session.install(self.bundle)
        self.plan.assert_not_called()
        self.launch.assert_not_called()
        self.prompt.assert_not_called()
        self.enroll.assert_not_called()

    def test_healthy_journal_requires_device_binding_before_enrollment(self):
        self.status.return_value = {'state': 'healthy'}
        with self.assertRaisesRegex(session.SessionError, 'DEVICE_ID_MISMATCH'):
            session.install(self.bundle)
        self.prompt.assert_not_called()
        self.enroll.assert_not_called()

    def test_failed_migration_does_not_prompt_for_or_consume_code(self):
        self.status.side_effect = [{'state': 'ready'}, {'state': 'rolled_back', 'deviceId': DEVICE}]
        with self.assertRaisesRegex(session.SessionError, 'MIGRATION_ROLLED_BACK'):
            session.install(self.bundle)
        self.prompt.assert_not_called()
        self.enroll.assert_not_called()

    def test_polling_has_a_deadline_and_does_not_prompt_when_unconfirmed(self):
        self.status.return_value = {'state': 'ready'}
        with patch.object(session.time, 'monotonic', side_effect=[0, 661]):
            with self.assertRaisesRegex(session.SessionError, 'STATUS_NOT_CONFIRMED_RERUN_TO_CHECK'):
                session.install(self.bundle)
        self.prompt.assert_not_called()
        self.enroll.assert_not_called()

    def test_invalid_code_is_rejected_locally_after_health_and_not_printed(self):
        self.prompt.return_value = PRIVATE
        with self.assertRaisesRegex(session.SessionError, 'INVALID_ENROLLMENT_CODE'):
            session.install(self.bundle)
        self.enroll.assert_not_called()
        self.assertNotIn(PRIVATE, self.output.getvalue())

    def test_enrollment_unknown_keeps_successful_baseline_and_reports_public_code(self):
        self.enroll.return_value = UNKNOWN
        self.assertEqual(session.install(self.bundle), 3)
        self.assertIn('ENROLLMENT_OUTCOME_UNKNOWN', self.output.getvalue())
        self.assertNotIn(CODE, self.output.getvalue())

    def test_main_never_prints_raw_exceptions_or_unvalidated_error_text(self):
        for error in (RuntimeError(PRIVATE), session.SessionError(PRIVATE)):
            with self.subTest(error=type(error).__name__):
                output = io.StringIO()
                with patch.object(session, 'install', side_effect=error), contextlib.redirect_stdout(output):
                    self.assertEqual(session.main(['--bundle', str(self.bundle)]), 2)
                self.assertIn('BOOTSTRAP_NOT_CONFIRMED', output.getvalue())
                self.assertNotIn(PRIVATE, output.getvalue())

    def test_main_keyboard_interrupt_describes_detached_operation(self):
        with patch.object(session, 'install', side_effect=KeyboardInterrupt):
            self.assertEqual(session.main(['--bundle', str(self.bundle)]), 2)
        self.assertIn('самостоятельно', self.output.getvalue())


class EnrollmentTransportTests(unittest.TestCase):
    def test_code_is_passed_only_on_private_stdin_and_child_is_bounded(self):
        result = subprocess.CompletedProcess([], 0, json.dumps(READY).encode())
        with patch.object(session.subprocess, 'run', return_value=result) as run:
            self.assertEqual(session.enroll_here(TARGET, CODE), READY)
        args, options = run.call_args
        self.assertEqual(args[0], ['/usr/bin/python3', '-c', client.ENROLL_SCRIPT])
        self.assertNotIn(CODE, repr(args[0]))
        self.assertEqual(json.loads(options['input']), TARGET | {'code': CODE})
        self.assertEqual(options['timeout'], 120)
        self.assertEqual(options['stderr'], subprocess.DEVNULL)
        self.assertFalse(options['check'])

    def test_timeout_bad_reply_and_oversized_reply_are_fixed_unknown_outcomes(self):
        replies = [
            subprocess.TimeoutExpired('fixed-child', 120, output=PRIVATE.encode()),
            OSError(PRIVATE),
            subprocess.CompletedProcess([], 1, PRIVATE.encode()),
            subprocess.CompletedProcess([], 0, PRIVATE.encode()),
            subprocess.CompletedProcess([], 0, b'x' * 8193),
            subprocess.CompletedProcess([], 0, json.dumps(READY | {'secret': PRIVATE}).encode()),
            subprocess.CompletedProcess([], 0, json.dumps(READY | {'confirmed': 1}).encode()),
            subprocess.CompletedProcess([], 0, json.dumps(READY | {'code': PRIVATE}).encode()),
        ]
        for reply in replies:
            with self.subTest(reply=type(reply).__name__):
                options = {'side_effect': reply} if isinstance(reply, BaseException) else {'return_value': reply}
                with patch.object(session.subprocess, 'run', **options):
                    self.assertEqual(session.enroll_here(TARGET, CODE), UNKNOWN)

    def test_existing_registration_validates_target_and_hides_credential_errors(self):
        fleet = types.ModuleType('fleet_agent')
        fleet.credentials = Mock(return_value={'router_id': ROUTER, 'agent_token': TOKEN})
        with patch.dict(sys.modules, {'fleet_agent': fleet}), patch.object(session.sys, 'path', list(sys.path)):
            self.assertTrue(session.existing_registration(TARGET))
            fleet.credentials.return_value = {'router_id': DEVICE}
            with self.assertRaisesRegex(session.SessionError, 'MANAGEMENT_ID_MISMATCH'):
                session.existing_registration(TARGET)
            fleet.credentials.side_effect = ValueError(PRIVATE)
            with self.assertRaisesRegex(session.SessionError, '^MANAGEMENT_CREDENTIALS_INVALID$'):
                session.existing_registration(TARGET)


class HiddenEnrollmentInputTests(unittest.TestCase):
    def test_nonterminal_or_unavailable_terminal_never_falls_back_to_echo(self):
        import termios
        for terminal, failure in ((False, None), (True, termios.error(PRIVATE))):
            with self.subTest(terminal=terminal):
                source = Mock()
                source.isatty.return_value = terminal
                source.fileno.return_value = 17
                with patch.object(session.sys, 'stdin', source), \
                        patch.object(termios, 'tcgetattr', side_effect=failure) as attributes, \
                        patch.object(session.getpass, 'getpass') as prompt:
                    with self.assertRaisesRegex(session.SessionError, '^HIDDEN_INPUT_UNAVAILABLE$'):
                        session.read_enrollment_code()
                    prompt.assert_not_called()
                    if not terminal:
                        attributes.assert_not_called()

    def test_getpass_echo_fallback_warning_becomes_a_fixed_error(self):
        import termios
        source = Mock()
        source.isatty.return_value = True
        source.fileno.return_value = 17

        def insecure_prompt(*_):
            warnings.warn(PRIVATE, session.getpass.GetPassWarning)
            self.fail('Fallback must stop before reading or displaying the code')

        output = io.StringIO()
        with patch.object(session.sys, 'stdin', source), patch.object(termios, 'tcgetattr'), \
                patch.object(session.getpass, 'getpass', side_effect=insecure_prompt), \
                contextlib.redirect_stderr(output):
            with self.assertRaisesRegex(session.SessionError, '^HIDDEN_INPUT_UNAVAILABLE$'):
                session.read_enrollment_code()
        self.assertNotIn(PRIVATE, output.getvalue())

    def test_valid_terminal_reads_hidden_code_and_strips_outer_whitespace(self):
        import termios
        source = Mock()
        source.isatty.return_value = True
        source.fileno.return_value = 17
        with patch.object(session.sys, 'stdin', source), patch.object(termios, 'tcgetattr') as attributes, \
                patch.object(session.getpass, 'getpass', return_value=' ' + CODE + '\n') as prompt:
            self.assertEqual(session.read_enrollment_code(), CODE)
        attributes.assert_called_once_with(17)
        prompt.assert_called_once_with('Код подключения (ввод скрыт): ')


class ActualEnrollmentScriptTests(unittest.TestCase):
    """Execute the exact shipped script with fixed fake modules and private files."""
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        root = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.config, self.run_dir = root / 'config', root / 'run'
        self.config.mkdir(mode=0o700)
        self.run_dir.mkdir(mode=0o700)
        (self.config / 'device.json').write_text(json.dumps({'id': DEVICE}))
        self.core = types.ModuleType('core')
        self.core.CONFIG, self.core.RUN = self.config, self.run_dir
        self.core.lock = lambda *_: contextlib.nullcontext()
        self.core.read_json = lambda path, default: json.loads(path.read_text()) if path.exists() else default
        self.core.write_json = lambda path, value: path.write_text(json.dumps(value))
        self.fleet = types.ModuleType('fleet_agent')
        self.fleet.credentials = lambda: self.core.read_json(self.config / 'fleet.json', None)
        self.fleet.identity = Mock(return_value={'model': 'xiaomi-rd23', 'mac': '12:34:56:78:9a:bc'})
        self.fleet.boot_id = lambda: '575bd110-81ed-4c4d-8fc4-daf161db60d1'
        self.fleet.capabilities = lambda: ['runtime_update_v1']
        self.requests = []
        self.heartbeat_error = False
        self.enrollment_error = False
        self.bad_reply = False
        self.fleet.cloud = self.cloud
        self.commands = self.stack.enter_context(patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)))
        self.stack.enter_context(patch.dict(sys.modules, {'core': self.core, 'fleet_agent': self.fleet}))
        original = Path.read_text

        def read_text(path, *args, **kwargs):
            if str(path) == '/etc/teavpn/bootstrap-migration/journal.json':
                return json.dumps(HEALTHY)
            return original(path, *args, **kwargs)

        self.stack.enter_context(patch.object(Path, 'read_text', read_text))

    def cloud(self, path, body, token=None):
        self.requests.append((path, body, token))
        if path == '/enroll':
            if self.enrollment_error:
                raise OSError(PRIVATE)
            reply = {'router_id': ROUTER, 'agent_id': AGENT, 'agent_token': TOKEN, 'kind': 'router'}
            return reply | {'router_id': DEVICE} if self.bad_reply else reply
        if path == '/heartbeat':
            if self.heartbeat_error:
                raise OSError(PRIVATE)
            return {'accepted': True}
        raise AssertionError('Unexpected fixed cloud endpoint')

    def execute(self, request=None):
        output = io.StringIO()
        with patch.object(sys, 'stdin', io.StringIO(json.dumps(request or TARGET | {'code': CODE}))), contextlib.redirect_stdout(output):
            try:
                exec(compile(client.ENROLL_SCRIPT, '<fixed-enrollment-script>', 'exec'), {})
            except SystemExit as error:
                self.assertEqual(error.code, 0)
        raw = output.getvalue()
        self.assertNotIn(PRIVATE, raw)
        self.assertNotIn(CODE, raw)
        self.assertNotIn(TOKEN, raw)
        return json.loads(raw)

    def test_success_attests_serial_and_durably_persists_separate_private_token(self):
        self.assertEqual(self.execute(), READY)
        saved = self.config / 'fleet.json'
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        registration = json.loads(saved.read_text())
        self.assertEqual(registration['router_id'], ROUTER)
        self.assertEqual(registration['agent_token'], TOKEN)
        self.assertEqual(self.requests[0][1]['identity']['serial'], TARGET['serial'])
        self.assertEqual([call.args[0] for call in self.commands.call_args_list], [
            ['/etc/init.d/teavpn-fleet', 'enable'], ['/etc/init.d/teavpn-fleet', 'start']])
        self.assertTrue(all(call.kwargs['timeout'] == 15 for call in self.commands.call_args_list))

    def test_existing_registration_resumes_without_redeeming_another_code(self):
        (self.config / 'fleet.json').write_text(json.dumps({'version': 1, 'router_id': ROUTER,
            'agent_id': AGENT, 'agent_token': TOKEN}))
        self.assertEqual(self.execute(TARGET | {'code': ''}), READY)
        self.assertEqual([item[0] for item in self.requests], ['/heartbeat'])

    def test_wrong_device_and_bad_code_fail_before_sending_enrollment(self):
        for request in (TARGET | {'code': PRIVATE}, TARGET | {'device_id': ROUTER, 'code': CODE}):
            with self.subTest(request='invalid'):
                self.assertEqual(self.execute(request), {'enrolled': False, 'confirmed': False, 'code': 'ENROLLMENT_FAILED'})
                self.assertEqual(self.requests, [])

    def test_lost_enrollment_reply_is_unknown_without_credential_or_exception_output(self):
        self.enrollment_error = True
        self.assertEqual(self.execute(), UNKNOWN)
        self.assertFalse((self.config / 'fleet.json').exists())

    def test_invalid_success_reply_is_also_unknown_after_server_request(self):
        self.bad_reply = True
        self.assertEqual(self.execute(), UNKNOWN)
        self.assertFalse((self.config / 'fleet.json').exists())

    def test_persistence_failure_is_unknown_after_server_request(self):
        with patch.object(os, 'replace', side_effect=OSError(PRIVATE)):
            self.assertEqual(self.execute(), UNKNOWN)
        self.assertFalse((self.config / 'fleet.json').exists())

    def test_heartbeat_failure_retains_enrollment_for_automatic_retry(self):
        self.heartbeat_error = True
        self.assertEqual(self.execute(), {'enrolled': True, 'confirmed': False,
            'code': 'MANAGEMENT_CONFIRMATION_PENDING'})
        self.assertTrue((self.config / 'fleet.json').exists())

    def test_conflicting_reported_serial_is_rejected_before_enrollment(self):
        self.fleet.identity.return_value = {'serial': 'different-known-unit'}
        self.assertEqual(self.execute(), {'enrolled': False, 'confirmed': False, 'code': 'ENROLLMENT_FAILED'})
        self.assertEqual(self.requests, [])


if __name__ == '__main__':
    unittest.main()
