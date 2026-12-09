"""Fleet commands cannot bypass VPN entitlement or replay device writes."""
import contextlib
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

LIB = Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"
sys.path.insert(0, str(LIB))
core = importlib.import_module("core")
api = importlib.import_module("api")
agent = importlib.import_module("fleet_agent")


class FleetAgentTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stack.enter_context(patch.multiple(core, CONFIG=root / "config", RUN=root / "run"))
        self.cloud = self.stack.enter_context(patch.object(agent, "cloud", side_effect=AssertionError("Unexpected management request")))
        self.command = self.stack.enter_context(patch.object(core, "command", side_effect=AssertionError("Unexpected router mutation")))
        self.stack.enter_context(patch.object(agent, "boot_id", return_value="72f2af0a-dc12-4469-a25d-cf5e17cdb53d"))
        self.identity = self.stack.enter_context(patch.object(agent, "identity", return_value={"model": agent.MODEL, "board_name": agent.BOARD, "firmware_version": "0.1.0"}))
        self.stack.enter_context(patch.object(agent, "diagnostics", return_value={"model": agent.MODEL, "vpn_enabled": False}))
        self.registration = {"version": 1, "agent_id": "test-agent", "router_id": "test-router",
                             "agent_token": "private-test-management-credential", "disabled": False}
        core.write_json(core.CONFIG / "fleet.json", self.registration)
        self.job = {"id": "test-job", "router_id": "test-router", "action": "diagnostics", "parameters": {},
                    "lease_token": "private-test-lease-nonce", "expires_at": datetime.fromtimestamp(time.time() + 120, timezone.utc).isoformat()}

    def test_lan_job_checks_owner_inside_network_transaction_and_replays_receipt(self):
        core.write_json(core.CONFIG / "device.json", {"id": "paid-router", "access_token": "synthetic-owner-key"})
        self.job.update(action="lan_vpn_enable", owner_device_id="paid-router")
        def apply(enabled, owner_check=None):
            self.assertIs(enabled, True)
            with core.lock(): owner_check()
        self.cloud.side_effect = None
        self.cloud.return_value = {"accepted": True}
        with patch("networking.set_lan_vpn", side_effect=apply) as setter:
            agent.execute(self.job, self.registration)
            agent.execute(self.job, self.registration)
        setter.assert_called_once()
        self.assertEqual(core.read_json(core.CONFIG / "fleet-jobs.json")[self.job["id"]]["state"], "succeeded")
        self.assertEqual(self.cloud.call_count, 2)
        self.assertEqual(core.read_json(core.CONFIG / "settings.json", {}), {})

    def test_legacy_run_starts_compatibility_service_without_resident_cycle(self):
        self.command.side_effect = None
        self.command.return_value = subprocess.CompletedProcess([], 0, "", "")
        with patch.object(agent, "cycle") as cycle, patch.object(agent.time, "sleep") as sleep:
            agent.run()
        self.command.assert_called_once_with(["/etc/init.d/teavpn-fleet", "start"])
        cycle.assert_not_called()
        sleep.assert_not_called()
        self.cloud.assert_not_called()

    def test_old_controller_does_not_poll_after_independent_management_upgrade(self):
        with patch.object(agent, "independent_available", return_value=True):
            self.assertEqual(agent.cycle(), 30)
        self.cloud.assert_not_called()
        self.command.assert_not_called()

    def test_run_once_executes_one_locked_cycle_without_service_or_sleep(self):
        held = []
        @contextlib.contextmanager
        def lock(name="state"):
            held.append(name)
            yield
            held.pop()
        def cycle():
            self.assertEqual(held, ["fleet-agent"])
            return 120
        with (patch.object(core, "lock", side_effect=lock),
              patch.object(agent, "cycle", side_effect=cycle) as once,
              patch.object(agent.time, "sleep") as sleep):
            agent.run(once=True)
        once.assert_called_once_with()
        sleep.assert_not_called()
        self.command.assert_not_called()

    def test_run_once_failure_records_fixed_public_error_and_returns(self):
        with (patch.object(agent, "cycle", side_effect=agent.FleetError("private internal text")) as once,
              patch.object(agent.time, "sleep") as sleep):
            agent.run(once=True)
        once.assert_called_once_with()
        sleep.assert_not_called()
        self.command.assert_not_called()
        self.assertEqual(core.read_json(core.RUN / "fleet-status.json"), {"error_code": "MANAGEMENT_UNAVAILABLE"})

    def test_run_once_read_only_diagnostics_do_not_notify_or_reconcile(self):
        with patch.object(agent, "cycle", return_value=30), patch.object(api, "notify_controller") as notify:
            agent.run(once=True)
        notify.assert_not_called()
        self.command.assert_not_called()

    def test_run_once_changed_settings_notify_after_releasing_fleet_lock(self):
        held = []
        original_lock = core.lock
        @contextlib.contextmanager
        def lock(name="state"):
            with original_lock(name):
                held.append(name)
                try:
                    yield
                finally:
                    held.pop()
        def cycle():
            core.write_json(core.CONFIG / "settings.json", {"enabled": True, "country": "NL"})
            return 30
        def notify(env):
            self.assertEqual(held, [])
            self.assertEqual(env, {"REQUEST_METHOD": "POST", "PATH_INFO": "/vpn"})
        with (patch.object(core, "lock", side_effect=lock), patch.object(agent, "cycle", side_effect=cycle),
              patch.object(api, "notify_controller", side_effect=notify) as notification):
            agent.run(once=True)
        notification.assert_called_once()
        self.command.assert_not_called()

    def test_run_once_refresh_or_owner_change_uses_identity_notification_even_on_ack_error(self):
        def cycle():
            core.write_json(core.RUN / "cloud.json", {"refresh_at": 0})
            raise agent.FleetError("management_unavailable")
        with patch.object(agent, "cycle", side_effect=cycle), patch.object(api, "notify_controller") as notify:
            agent.run(once=True)
        notify.assert_called_once_with({"REQUEST_METHOD": "POST", "PATH_INFO": "/pair"})

    def test_status_never_exposes_credentials_or_lease(self):
        core.write_json(core.RUN / "fleet-status.json", {"last_contact_at": 123, "agent_token": "do-not-return"})
        status = agent.public_status()
        self.assertTrue(status["enrolled"])
        self.assertEqual(status["agent_id"], "test-agent")
        self.assertNotIn("agent_token", json.dumps(status))
        self.assertNotIn("private-test", json.dumps(status))

    def test_private_token_file_and_parent_required(self):
        for path, mode in ((core.CONFIG / "fleet.json", 0o644), (core.CONFIG, 0o755)):
            with self.subTest(path=path):
                path.chmod(mode)
                with self.assertRaises(agent.FleetError):
                    agent.credentials()
                path.chmod(0o600 if path.is_file() else 0o700)

    def test_symlink_token_file_is_rejected(self):
        path = core.CONFIG / "fleet.json"
        original = core.CONFIG / "original.json"
        path.rename(original); path.symlink_to(original)
        with self.assertRaises(agent.FleetError):
            agent.credentials()

    def test_enrollment_uses_separate_token_and_returns_public_status(self):
        (core.CONFIG / "fleet.json").unlink()
        self.cloud.return_value = {key: self.registration[key] for key in ("agent_id", "router_id", "agent_token")}
        self.cloud.side_effect = None
        result = agent.enroll("TEMPORARY-ENROLLMENT")
        self.cloud.assert_called_once_with("/enroll", {"enrollment_code": "TEMPORARY-ENROLLMENT", "kind": "router", "identity": self.identity.return_value})
        self.assertNotIn("agent_token", result)
        self.assertEqual(agent.credentials()["agent_token"], self.registration["agent_token"])
        self.assertFalse((core.CONFIG / "device.json").exists())
        self.command.assert_not_called()

    def test_double_enrollment_does_not_consume_another_code(self):
        with self.assertRaises(agent.FleetError):
            agent.enroll("ANOTHER-ENROLLMENT")
        self.cloud.assert_not_called()

    def test_disable_stops_commands_even_if_revoke_cannot_contact_cloud(self):
        self.cloud.side_effect = agent.FleetError("management_unavailable")
        result = agent.disable()
        self.assertEqual(result, {"enabled": False, "revocation_pending": True})
        self.assertTrue(agent.credentials()["disabled"])
        with self.assertRaises(agent.FleetError):
            agent.execute(self.job, self.registration)
        self.command.assert_not_called()

    def test_successful_revoke_removes_local_management_credential(self):
        self.cloud.side_effect = None; self.cloud.return_value = {"revoked": True}
        self.assertFalse(agent.disable()["revocation_pending"])
        self.assertIsNone(agent.credentials())
        self.assertFalse((core.CONFIG / "fleet.json").exists())

    def test_already_revoked_or_expired_token_is_removed_and_allows_reenrollment(self):
        for status in (401, 410):
            with self.subTest(status=status):
                core.write_json(core.CONFIG / "fleet.json", self.registration)
                self.cloud.side_effect = agent.FleetError("management_http_" + str(status))
                self.assertEqual(agent.disable(), {"enabled": False, "revocation_pending": False})
                self.assertIsNone(agent.credentials())
                self.cloud.side_effect = None
                self.cloud.return_value = {key: self.registration[key] for key in ("agent_id", "router_id", "agent_token")}
                self.assertTrue(agent.enroll("NEW-TEMPORARY-CODE")["enabled"])

    def test_other_revoke_http_errors_retain_disabled_token_for_retry(self):
        for status in (403, 429, 500):
            with self.subTest(status=status):
                self.cloud.side_effect = agent.FleetError("management_http_" + str(status))
                self.assertTrue(agent.disable()["revocation_pending"])
                self.assertTrue(agent.credentials()["disabled"])

    def test_disable_waits_for_current_write_and_blocks_later_writes(self):
        self.cloud.side_effect = None; self.cloud.return_value = {"accepted": True}
        started, release, disabling = threading.Event(), threading.Event(), threading.Event()
        order = []

        def mutate(_):
            order.append("write-started")
            started.set()
            if not release.wait(3):
                raise AssertionError("Test did not release router mutation")
            order.append("write-finished")

        def disable():
            disabling.set()
            result = agent.disable()
            order.append("disable-returned")
            return result

        with patch.object(api, "update_vpn", side_effect=mutate) as update, ThreadPoolExecutor(max_workers=2) as executor:
            running = executor.submit(agent.execute, {**self.job, "action": "vpn_disable"}, self.registration)
            try:
                self.assertTrue(started.wait(2))
                stopping = executor.submit(disable)
                self.assertTrue(disabling.wait(2))
                with self.assertRaises(FutureTimeout):
                    stopping.result(timeout=0.05)
            finally:
                release.set()
            running.result(timeout=2)
            self.assertFalse(stopping.result(timeout=2)["enabled"])
            with self.assertRaises(agent.FleetError):
                agent.execute({**self.job, "id": "later-write", "action": "vpn_enable"}, self.registration)
            update.assert_called_once_with({"enabled": False})
        self.assertEqual(order, ["write-started", "write-finished", "disable-returned"])

    def test_execution_takes_enrollment_lock_before_state_lock(self):
        self.cloud.side_effect = None; self.cloud.return_value = {"accepted": True}
        held = []

        @contextlib.contextmanager
        def lock(name="state"):
            self.assertNotIn(name, held, "Locks must not be acquired recursively")
            if name == "state":
                self.assertEqual(held, ["fleet-enrollment"])
            held.append(name)
            try:
                yield
            finally:
                self.assertEqual(held.pop(), name)

        with patch.object(core, "lock", side_effect=lock), patch.object(api, "update_vpn") as update:
            agent.execute({**self.job, "action": "vpn_disable"}, self.registration)
        self.assertEqual(held, [])
        update.assert_called_once_with({"enabled": False})

    def test_owner_command_rejects_unpaired_or_new_owner_before_any_mutation(self):
        self.cloud.side_effect = None; self.cloud.return_value = {"accepted": True}
        for index, device in enumerate(({}, {"id": "new-owner-device", "access_token": "synthetic-paid-token"}, {"id": "old-owner-device"})):
            with self.subTest(device=device):
                core.write_json(core.CONFIG / "device.json", device)
                job = {**self.job, "id": "old-owner-" + str(index), "action": "vpn_disable", "owner_device_id": "old-owner-device"}
                with patch.object(api, "update_vpn") as update:
                    agent.execute(job, self.registration)
                update.assert_not_called()
                self.assertEqual(self.cloud.call_args.args[1]["result"], {"error_code": "OWNER_CHANGED"})
                self.assertEqual(agent.journal()[job["id"]]["state"], "failed")

    def test_owner_check_occurs_after_state_lock_is_acquired(self):
        self.cloud.side_effect = None; self.cloud.return_value = {"accepted": True}
        core.write_json(core.CONFIG / "device.json", {"id": "old-owner-device", "access_token": "old-paid-token"})
        original = core.lock

        @contextlib.contextmanager
        def unpair_first(name="state"):
            with original(name):
                if name == "state":
                    core.write_json(core.CONFIG / "device.json", {})
                yield

        with patch.object(core, "lock", side_effect=unpair_first), patch.object(api, "update_vpn") as update:
            agent.execute({**self.job, "action": "vpn_disable", "owner_device_id": "old-owner-device"}, self.registration)
        update.assert_not_called()
        self.assertEqual(self.cloud.call_args.args[1]["result"], {"error_code": "OWNER_CHANGED"})

    def test_owner_bypass_uses_shared_api_and_normalizes_unicode_subdomain(self):
        self.cloud.side_effect = None; self.cloud.return_value = {"accepted": True}
        core.write_json(core.CONFIG / "device.json", {"id": "current-device", "access_token": "synthetic-paid-token"})
        job = {**self.job, "action": "bypass_add", "owner_device_id": "current-device", "parameters": {"domain": "  видео.ПРИМЕР.рф.  "}}
        with patch.object(api, "update_bypass") as update:
            agent.execute(job, self.registration)
        update.assert_called_once_with("bypass_add", {"domain": "xn--b1aedk6a.xn--e1afmkfd.xn--p1ai"})
        self.assertEqual(self.cloud.call_args.args[1]["status"], "succeeded")

    def test_owner_country_uses_shared_api_preserves_enabled_and_replays_only_receipt(self):
        self.assertIn("owner_country_v1", agent.CAPABILITIES)
        self.cloud.side_effect = None; self.cloud.return_value = {"accepted": True}
        core.write_json(core.CONFIG / "device.json", {"id": "current-device", "access_token": "synthetic-paid-token"})
        job = {**self.job, "action": "set_country", "owner_device_id": "current-device", "parameters": {"country": "NL"}}
        with patch.object(api, "update_vpn") as update:
            agent.execute(job, self.registration)
            agent.execute(job, self.registration)
        update.assert_called_once_with({"country": "NL"})
        self.assertEqual(self.cloud.call_args.args[1]["status"], "succeeded")

    def test_owner_country_changed_owner_never_reaches_mutation(self):
        self.cloud.side_effect = None; self.cloud.return_value = {"accepted": True}
        core.write_json(core.CONFIG / "device.json", {"id": "different-device", "access_token": "synthetic-paid-token"})
        job = {**self.job, "action": "set_country", "owner_device_id": "old-device", "parameters": {"country": "NL"}}
        with patch.object(api, "update_vpn") as update:
            agent.execute(job, self.registration)
        update.assert_not_called()
        self.assertEqual(self.cloud.call_args.args[1]["result"], {"error_code": "OWNER_CHANGED"})

    def test_bad_bypass_jobs_never_reach_shared_mutation(self):
        for domain in ("https://example.org", "example.org/path", "192.168.32.1", "*.example.org", "example.org;reboot", ""):
            with self.subTest(domain=domain), patch.object(api, "update_bypass") as update:
                with self.assertRaises(core.Error):
                    agent.execute({**self.job, "action": "bypass_add", "parameters": {"domain": domain}}, self.registration)
                update.assert_not_called()
        self.cloud.assert_not_called()

    def test_dual_credential_link_refresh_is_private_and_detects_repairing(self):
        first = {"id": "current-device", "access_token": "synthetic-paid-token"}
        core.write_json(core.CONFIG / "device.json", first)
        with patch.object(core, "cloud", return_value={"linked": True, "device_id": first["id"], "agent_id": self.registration["agent_id"]}) as cloud:
            agent.link_owner(self.registration)
            agent.link_owner(self.registration)
            cloud.assert_called_once_with("/management/link", {"management_token": self.registration["agent_token"]}, token=first["access_token"])
            second = {"id": "next-device", "access_token": "new-synthetic-paid-token"}
            core.write_json(core.CONFIG / "device.json", second)
            cloud.return_value = {"linked": True, "device_id": second["id"], "agent_id": self.registration["agent_id"]}
            agent.link_owner(self.registration)
            self.assertEqual(cloud.call_count, 2)
        cached = (core.RUN / "fleet-link.json").read_text()
        self.assertNotIn(first["access_token"], cached)
        self.assertNotIn(self.registration["agent_token"], cached)

    def test_unpaired_agent_does_not_send_a_link_request(self):
        core.write_json(core.RUN / "fleet-link.json", {"proof": "old-proof"})
        with patch.object(core, "cloud", side_effect=AssertionError("Unpaired link request")) as cloud:
            agent.link_owner(self.registration)
        cloud.assert_not_called()
        self.assertFalse((core.RUN / "fleet-link.json").exists())

    def test_telemetry_is_observed_desired_state_with_bypass_domains_and_owner_without_tokens(self):
        core.write_json(core.CONFIG / "device.json", {"id": "current-device", "access_token": "synthetic-paid-token"})
        state = {"enabled": True, "connected": False, "selectedCountry": "DE", "bypassDomains": ["example.org"]}
        with patch.object(core, "local_vpn_state", return_value=state), patch.object(core, "ubus", return_value={}), patch("networking.network_status", return_value={"split_configured": True, "ssid_2g": "tea_2.4", "ssid_5g": "tea_5", "ssid_vpn": "teavpn_5", "lan_vpn": False}):
            value = agent.telemetry()
        self.assertEqual(value["owner_device_id"], "current-device")
        self.assertEqual(value["bypass_domains"], ["example.org"])
        self.assertEqual(value["vpn"], {"enabled": True, "connected": False, "country": "DE"})
        self.assertNotIn("synthetic-paid-token", json.dumps(value))

    def test_unknown_actions_foreign_target_expired_jobs_never_execute(self):
        cases = [{"action": "shell", "parameters": {"command": "reboot"}}, {"router_id": "other-router"},
                 {"expires_at": "2020-01-01T00:00:00Z"}, {"action": "firmware_update"},
                 {"parameters": {"password": "do-not-accept"}}, {"action": "set_country", "parameters": {"country": "NL;reboot"}}]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(agent.FleetError):
                agent.execute({**self.job, **changes}, self.registration)
        self.cloud.assert_not_called(); self.command.assert_not_called()
        self.assertFalse((core.CONFIG / "fleet-jobs.json").exists())

    def test_diagnostic_result_is_sent_only_to_its_own_job(self):
        self.cloud.side_effect = None; self.cloud.return_value = {"accepted": True}
        agent.execute(self.job, self.registration)
        self.cloud.assert_called_once_with("/jobs/test-job/result", {"lease_token": self.job["lease_token"],
            "status": "succeeded", "result": {"model": agent.MODEL, "vpn_enabled": False}}, self.registration["agent_token"])
        self.command.assert_not_called()

    def test_replayed_completed_write_only_replays_receipt(self):
        self.cloud.side_effect = None; self.cloud.return_value = {"accepted": True}
        job = {**self.job, "action": "vpn_disable"}
        with patch.object(api, "update_vpn") as update:
            agent.execute(job, self.registration)
            agent.execute(job, self.registration)
        update.assert_called_once_with({"enabled": False})
        self.assertEqual(self.cloud.call_count, 2)

    def test_crash_after_start_has_unknown_result_and_never_repeats_write(self):
        self.cloud.side_effect = None; self.cloud.return_value = {"accepted": True}
        job = {**self.job, "action": "vpn_disable"}
        agent.record(job, "started")
        with patch.object(api, "update_vpn") as update:
            agent.execute(job, self.registration)
        update.assert_not_called()
        self.assertEqual(self.cloud.call_args.args[1]["result"], {"error_code": "OUTCOME_UNKNOWN"})

    def test_success_ack_loss_preserves_durable_success_without_repeat(self):
        job = {**self.job, "action": "vpn_disable"}
        self.cloud.side_effect = agent.FleetError("management_unavailable")
        with patch.object(api, "update_vpn") as update:
            with self.assertRaises(agent.FleetError):
                agent.execute(job, self.registration)
            self.assertEqual(agent.journal()[job["id"]]["state"], "succeeded")
            self.cloud.side_effect = None
            agent.execute(job, self.registration)
            update.assert_called_once_with({"enabled": False})

    def test_remote_vpn_enable_keeps_local_entitlement_guard(self):
        self.cloud.side_effect = None; self.cloud.return_value = {"accepted": True}
        job = {**self.job, "action": "vpn_enable"}
        with patch.object(api, "update_vpn", side_effect=core.Error("Subscription required", 403)) as update:
            agent.execute(job, self.registration)
        update.assert_called_once_with({"enabled": True})
        sent = self.cloud.call_args.args[1]
        self.assertEqual(sent["status"], "failed")
        self.assertEqual(sent["result"], {"error_code": "LOCAL_OPERATION_FAILED"})
        self.command.assert_not_called()

    def test_exception_during_or_after_mutation_reports_unknown_without_reexecution(self):
        self.cloud.side_effect = None; self.cloud.return_value = {"accepted": True}
        cases = ((core.Error("Partial firewall change", 503), None),
                 (OSError("Interrupted desired settings write"), None),
                 (None, agent.FleetError("diagnostics_unavailable")))
        for index, (mutation_error, diagnostic_error) in enumerate(cases):
            with self.subTest(index=index):
                job = {**self.job, "id": "uncertain-" + str(index), "action": "vpn_disable"}
                with patch.object(api, "update_vpn", side_effect=mutation_error) as update, \
                        patch.object(agent, "diagnostics", side_effect=diagnostic_error, return_value={}):
                    agent.execute(job, self.registration)
                    self.assertEqual(self.cloud.call_args.args[1]["result"], {"error_code": "OUTCOME_UNKNOWN"})
                    agent.execute(job, self.registration)
                    update.assert_called_once_with({"enabled": False})
                    self.assertEqual(self.cloud.call_args.args[1]["result"], {"error_code": "OUTCOME_UNKNOWN"})

    def test_sysupgrade_preserves_management_token_and_write_journal(self):
        keep = (LIB.parents[2] / "lib/upgrade/keep.d/teavpn").read_text().splitlines()
        self.assertIn("/etc/teavpn/fleet.json", keep)
        self.assertIn("/etc/teavpn/fleet-jobs.json", keep)

    def test_reboot_only_after_cloud_ack_and_is_never_reported_succeeded(self):
        self.cloud.side_effect = None; self.cloud.return_value = {"accepted": True}
        self.command.side_effect = None; self.command.return_value = subprocess.CompletedProcess(["reboot"], 0)
        agent.execute({**self.job, "action": "reboot"}, self.registration)
        self.assertEqual(self.cloud.call_args.args[1]["status"], "awaiting_reconnect")
        self.command.assert_called_once_with(["reboot"], timeout=5)
        self.assertEqual(agent.journal()["test-job"]["state"], "awaiting_reconnect")

    def test_reboot_ack_loss_does_not_reboot(self):
        self.cloud.side_effect = agent.FleetError("management_unavailable")
        with self.assertRaises(agent.FleetError):
            agent.execute({**self.job, "action": "reboot"}, self.registration)
        self.command.assert_not_called()

    def test_management_origins_cannot_send_credentials_to_redirects_or_http(self):
        for url in ("http://example.test", "https://user:password@example.test", "https://example.test/path", "https://example.test?token=x"):
            with self.subTest(url=url), patch.object(core, "defaults", return_value={"website_url": url}), self.assertRaises(agent.FleetError):
                agent.endpoint()
        self.assertIsNone(agent.NoRedirect().redirect_request(None, None, 302, "", {}, "https://foreign.test"))

    def test_unsupported_hardware_does_not_enroll(self):
        self.identity.side_effect = agent.FleetError("unsupported_managed_board")
        (core.CONFIG / "fleet.json").unlink()
        with self.assertRaises(agent.FleetError):
            agent.enroll("TEMPORARY-ENROLLMENT")
        self.cloud.assert_not_called()


if __name__ == "__main__":
    unittest.main()
