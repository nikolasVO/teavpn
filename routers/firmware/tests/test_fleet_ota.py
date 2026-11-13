"""OTA dispatch is explicit, bounded and independent of ordinary fleet jobs."""
import contextlib
import importlib
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch, Mock

LIB = Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"
sys.path.insert(0, str(LIB))
core = importlib.import_module("core")
agent = importlib.import_module("fleet_agent")


class FleetOTATests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stack.enter_context(patch.multiple(core, CONFIG=self.root / "etc", RUN=self.root / "run"))
        self.stack.enter_context(patch.object(agent, "ota_available", return_value=True))
        self.registration = {"version": 1, "agent_id": "test-agent", "router_id": "test-router",
                             "agent_token": "private-test-token", "disabled": False}
        core.write_json(core.CONFIG / "fleet.json", self.registration)
        core.write_json(core.CONFIG / "updates.json", {"mode": "automatic", "channel": "pilot", "window_start": 0, "window_end": 0})
        self.offer = {"offer": {"release_id": "runtime-1", "campaign_id": "campaign-1", "channel": "pilot",
                                "manifest": "untrusted network metadata", "signature": "untrusted"}}
        self.cloud = self.stack.enter_context(patch.object(agent, "cloud", return_value=self.offer))
        self.spawn = self.stack.enter_context(patch.object(agent.subprocess, "Popen", return_value=Mock(pid=987654)))

    def state(self, state, **extra):
        core.write_json(core.CONFIG / "ota/state.json", {"release_id": "runtime-1", "campaign_id": "campaign-1", "state": state, **extra})

    def test_dispatch_uses_fixed_argv_and_no_remote_manifest_execution(self):
        agent.ota_cycle(self.registration)
        args, kwargs = self.spawn.call_args
        self.assertEqual(args[0], ["/bin/ash", str(agent.OTA_LAUNCH), "--release", "runtime-1", "--campaign", "campaign-1"])
        self.assertTrue(kwargs["start_new_session"])
        self.assertTrue(kwargs["close_fds"])
        self.assertNotIn("shell", kwargs)
        self.assertNotIn("private-test-token", json.dumps(args[0]))
        self.cloud.assert_called_once_with("/ota/offer", None, "private-test-token", method="GET")

    def test_old_image_does_not_poll_or_advertise_installer(self):
        with patch.object(agent, "ota_available", return_value=False):
            self.assertNotIn(agent.OTA_CAPABILITY, agent.capabilities())
            agent.ota_cycle(self.registration)
        self.cloud.assert_not_called()
        self.spawn.assert_not_called()

    def test_notify_manual_wrong_channel_and_outside_window_do_not_install(self):
        for values in ({"mode": "notify"}, {"mode": "manual"}, {"channel": "stable"}, {"window_start": 3, "window_end": 5}):
            with self.subTest(values=values):
                policy = {"mode": "automatic", "channel": "pilot", "window_start": 0, "window_end": 0, **values}
                core.write_json(core.CONFIG / "updates.json", policy)
                with patch.object(agent.time, "localtime", return_value=time.struct_time((2026, 11, 10, 12, 0, 0, 1, 314, 0))):
                    agent.ota_cycle(self.registration)
        self.spawn.assert_not_called()

    def test_terminal_result_is_reported_once_and_never_reinstalled(self):
        for state in ("healthy", "failed", "rolled_back"):
            with self.subTest(state=state):
                self.state(state, installed_sequence=12, error_code="OTA_HEALTH_FAILED", agent_token="do-not-leak")
                agent.ota_cycle(self.registration)
                agent.ota_cycle(self.registration)
        reports = [call.args[1] for call in self.cloud.call_args_list if call.args[0] == "/ota/report"]
        self.assertEqual(len(reports), 3)
        self.assertTrue(all("agent_token" not in value for value in reports))
        self.spawn.assert_not_called()

    def test_unacknowledged_report_retries_after_connection_returns(self):
        self.state("healthy")
        self.cloud.side_effect = agent.FleetError("management_unavailable")
        with self.assertRaises(agent.FleetError):
            agent.ota_cycle(self.registration)
        self.assertFalse((core.RUN / "ota-report.json").exists())
        self.cloud.side_effect = None
        agent.ota_cycle(self.registration)
        self.assertTrue((core.RUN / "ota-report.json").exists())
        self.spawn.assert_not_called()

    def test_retry_backoff_and_live_installer_prevent_duplicate_processes(self):
        self.state("deferred", next_attempt_at=time.time() + 3600)
        agent.ota_cycle(self.registration)
        self.spawn.assert_not_called()
        self.state("downloading")
        core.write_json(core.RUN / "ota-dispatch.json", {"pid": 1234})
        with patch.object(agent, "read_text", return_value="/bin/ash\x00" + str(agent.OTA_LAUNCH) + "\x00--release\x00"):
            agent.ota_cycle(self.registration)
        self.spawn.assert_not_called()

    def test_retired_progress_receipt_cannot_strand_next_release(self):
        self.state("deferred")
        self.cloud.side_effect = [agent.FleetError("management_http_409"),
                                 {"offer": {**self.offer["offer"], "release_id": "runtime-2", "campaign_id": "campaign-2"}}]
        agent.ota_cycle(self.registration)
        self.assertEqual(self.spawn.call_args.args[0][-3:], ["runtime-2", "--campaign", "campaign-2"])

    def test_disabled_or_replaced_registration_cannot_start_update(self):
        for change in ({"disabled": True}, {"agent_token": "replacement"}):
            core.write_json(core.CONFIG / "fleet.json", {**self.registration, **change})
            agent.ota_cycle(self.registration)
        self.spawn.assert_not_called()

    def test_offer_identifiers_cannot_be_paths_or_commands(self):
        for value in ("../../etc/shadow", "-option", "x;reboot", "https://example.test/image"):
            self.cloud.return_value = {"offer": {**self.offer["offer"], "release_id": value}}
            with self.assertRaises(agent.FleetError):
                agent.ota_cycle(self.registration)
        self.spawn.assert_not_called()

    def test_get_is_limited_to_fixed_offer_endpoint(self):
        for path, method in (("/ota/report", "GET"), ("/reboot", "POST"), ("/ota/offer", "DELETE"), ("/ota/offer?url=x", "GET")):
            with self.assertRaises(agent.FleetError):
                REAL_CLOUD(path, None, method=method)

    def test_manual_install_bypasses_only_mode_and_window_and_keeps_policy(self):
        policy = {"mode": "manual", "channel": "pilot", "window_start": 3, "window_end": 5}
        core.write_json(core.CONFIG / "updates.json", policy)
        with patch.object(agent.time, "localtime", return_value=time.struct_time((2026, 11, 10, 12, 0, 0, 1, 314, 0))):
            result = agent.ota_cycle(self.registration, manual=True, expected_release="runtime-1")
        self.assertEqual(result, {"scheduled": True, "release_id": "runtime-1"})
        self.assertEqual(core.read_json(core.CONFIG / "updates.json"), policy)
        self.assertEqual(self.spawn.call_args.args[0], ["/bin/ash", str(agent.OTA_LAUNCH), "--release", "runtime-1", "--campaign", "campaign-1"])

    def test_manual_expected_release_must_match_fresh_server_offer(self):
        self.cloud.return_value = {"offer": {**self.offer["offer"], "release_id": "runtime-2"}}
        with self.assertRaisesRegex(agent.FleetError, "^update_offer_changed$"):
            agent.ota_cycle(self.registration, manual=True, expected_release="runtime-1")
        self.spawn.assert_not_called()

    def test_manual_without_offer_does_not_claim_an_installed_release(self):
        self.state("healthy", installed_sequence=1)
        self.cloud.return_value = {"offer": None}
        with self.assertRaisesRegex(agent.FleetError, "^update_offer_unavailable$"):
            agent.ota_cycle(self.registration, manual=True, expected_release="runtime-1")
        self.spawn.assert_not_called()

    def test_manual_cannot_cross_channel_or_disabled_management(self):
        core.write_json(core.CONFIG / "updates.json", {"mode": "manual", "channel": "stable", "window_start": 0, "window_end": 0})
        with self.assertRaisesRegex(agent.FleetError, "^update_channel_mismatch$"):
            agent.ota_cycle(self.registration, manual=True, expected_release="runtime-1")
        core.write_json(core.CONFIG / "fleet.json", {**self.registration, "disabled": True})
        self.cloud.reset_mock()
        with self.assertRaisesRegex(agent.FleetError, "^update_management_unavailable$"):
            agent.ota_cycle(self.registration, manual=True, expected_release="runtime-1")
        self.cloud.assert_not_called()
        self.spawn.assert_not_called()

    def test_manual_retains_security_quarantine_retry_backoff_and_duplicate_pid_guard(self):
        self.state("failed")
        self.assertEqual(agent.ota_cycle(self.registration, manual=True, expected_release="runtime-1")["reason"], "quarantined")
        self.state("deferred", next_attempt_at=time.time() + 3600)
        self.assertEqual(agent.ota_cycle(self.registration, manual=True, expected_release="runtime-1")["reason"], "retry_scheduled")
        self.state("downloading")
        core.write_json(core.RUN / "ota-dispatch.json", {"pid": 1234})
        with patch.object(agent, "read_text", return_value="/bin/ash\x00" + str(agent.OTA_LAUNCH) + "\x00--release\x00"):
            result = agent.ota_cycle(self.registration, manual=True, expected_release="runtime-1")
        self.assertEqual(result, {"scheduled": False, "release_id": "runtime-1", "reason": "already_running"})
        self.spawn.assert_not_called()

    def test_manual_invalid_expected_identifier_never_calls_server_or_launcher(self):
        for value in (None, "../../etc/shadow", "-option", "https://outside.example/image", "a;reboot"):
            with self.subTest(value=value), self.assertRaisesRegex(agent.FleetError, "^invalid_update_release$"):
                agent.ota_cycle(self.registration, manual=True, expected_release=value)
        self.cloud.assert_not_called()
        self.spawn.assert_not_called()


REAL_CLOUD = agent.cloud

if __name__ == "__main__":
    unittest.main()
