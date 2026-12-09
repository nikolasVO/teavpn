"""Real bounded child processes, redaction and non-repeating command receipts."""
import importlib
import json
from pathlib import Path
import sys
import tempfile
import time
from datetime import datetime, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'package/files/usr/lib/teavpn'))
import core
console = importlib.import_module('service_console')


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root/'config'; self.config.mkdir()
        self.patch = patch.multiple(core, CONFIG=self.config, RUN=self.root/'run')
        self.patch.start(); self.addCleanup(self.patch.stop)

    def test_command_combines_output_and_preserves_exit_code(self):
        result = console.run_command("printf 'stdout'; printf 'stderr' >&2; exit 7")
        self.assertEqual(result['output'], 'stdoutstderr')
        self.assertEqual(result['exit_code'], 7)
        self.assertFalse(result['timed_out'])

    def test_timeout_kills_a_process_group_and_returns_promptly(self):
        started = time.monotonic()
        result = console.run_command('sleep 20 & wait', timeout=.15)
        self.assertTrue(result['timed_out'])
        self.assertLess(time.monotonic()-started, 2)

    def test_stream_is_capped_without_buffering_unlimited_output(self):
        result = console.run_command("yes 'fixture-line'", timeout=.15)
        self.assertEqual(len(result['output']), console.LIMIT)
        self.assertTrue(result['truncated'])
        self.assertTrue(result['timed_out'])

    def test_secrets_are_redacted_before_return_or_receipt(self):
        core.write_json(self.config/'device.json', {'access_token': 'fixture-private-access', 'nested': {'password': 'fixture-password'}})
        value = console.redact('fixture-private-access fixture-password tvfm_r_1234567890123456789012345678901234567890123 \x1b[31m')
        self.assertNotIn('fixture-private', value); self.assertNotIn('fixture-password', value)
        self.assertNotIn('tvfm_', value); self.assertNotIn('\x1b', value)

    def test_replayed_lease_never_reexecutes_shell(self):
        registration = {'agent_token': 'fixture-key', 'router_id': 'fixture-router'}
        command = {'id': 'fixture-command', 'session_id': 'fixture-session', 'router_id': registration['router_id'], 'command': 'id',
                   'lease_token': 'tvfl_'+'a'*43, 'expires_at': datetime.fromtimestamp(time.time()+25, timezone.utc).isoformat()}
        api = SimpleNamespace(cloud=Mock(side_effect=[{'command':command}, {'accepted':True}, {'command':command}, {'accepted':True}]), credentials=lambda:registration)
        result = {'output':'uid=0(root)', 'exit_code':0, 'timed_out':False, 'truncated':False}
        with patch.object(console, 'run_command', return_value=result) as run:
            console.cycle(api, registration); console.cycle(api, registration)
        run.assert_called_once()
        self.assertEqual(api.cloud.call_count, 4)

    def test_revoked_or_cross_router_lease_never_starts_a_process(self):
        registration = {'agent_token': 'fixture-key', 'router_id': 'fixture-router'}
        item = {'id':'command', 'router_id':'other-router', 'expires_at':datetime.fromtimestamp(time.time()+25,timezone.utc).isoformat()}
        api = SimpleNamespace(cloud=Mock(return_value={'command':item}), credentials=lambda:registration)
        with patch.object(console,'run_command') as run:
            with self.assertRaises(ValueError): console.cycle(api,registration)
        run.assert_not_called()


if __name__ == '__main__': unittest.main()
