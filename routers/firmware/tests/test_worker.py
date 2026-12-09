"""One-shot tasks must leave ordinary networks and idle Xray untouched."""
import contextlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch

LIB = Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"
sys.path.insert(0, str(LIB))
core = importlib.import_module("core")
engine = importlib.import_module("engine")
worker = importlib.import_module("worker")
portal = importlib.import_module("portal")


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stack.enter_context(patch.multiple(core, CONFIG=root / "config", RUN=root / "run"))
        self.now = 1800000000
        self.stack.enter_context(patch.object(worker.time, "time", side_effect=lambda: self.now))
        self.stack.enter_context(patch.object(worker.time, "sleep"))
        self.stack.enter_context(patch.object(core, "vpn_device", return_value="br-teavpn"))
        self.stack.enter_context(patch.object(core, "vpn_guard_enabled", return_value=True))
        self.stack.enter_context(patch.object(core, "defaults", return_value={"probe_url": "https://probe.example.test/generate_204"}))
        self.refresh = self.stack.enter_context(patch.object(portal, "refresh_garden", return_value=False))
        def firewall(enabled, intercept=False, lease_until=None, portal=None):
            core.write_json(core.RUN / "firewall-state.json", {"generation": uuid.uuid4().hex,
                "enabled": bool(enabled), "intercept": bool(intercept), "leaseUntil": lease_until,
                "portal": portal})
        self.guard = self.stack.enter_context(patch.object(engine, "firewall", side_effect=firewall))
        self.forwarding = self.stack.enter_context(patch.object(engine, "forwarding_ready", return_value=True))
        self.render = self.stack.enter_context(patch.object(core, "xray_config", return_value={"inbounds": [], "outbounds": []}))
        self.alive = False
        self.running = self.stack.enter_context(patch.object(worker, "service_running", side_effect=lambda: self.alive))
        self.events = []

        def command(args, **kwargs):
            self.events.append(args)
            if args == [worker.SERVICE, "stop"]:
                self.alive = False
            elif args == [worker.SERVICE, "start"]:
                self.alive = True
            return subprocess.CompletedProcess(args, 0, "204" if args[0] == "curl" else "", "")
        self.command = self.stack.enter_context(patch.object(core, "command", side_effect=command))
        core.write_json(core.CONFIG / "settings.json", {"enabled": True, "country": "NL", "bypass_domains": []})
        core.write_json(core.CONFIG / "device.json", {"access_token": "private-test-token"})
        self.lease()

    def lease(self, country="NL", seconds=300):
        value = {"country": country, "valid_until": datetime.fromtimestamp(self.now + seconds, timezone.utc).isoformat()}
        core.write_json(core.RUN / "lease.json", value)
        return value

    def reset_observers(self):
        self.guard.reset_mock()
        self.render.reset_mock()
        self.command.reset_mock()
        self.events.clear()

    def test_initial_apply_guards_stops_validates_then_starts_procd(self):
        events = []
        actual_guard = self.guard.side_effect
        self.guard.side_effect = lambda enabled, **kw: (events.append(("guard", enabled, kw)), actual_guard(enabled, **kw))[1]
        original = self.command.side_effect
        self.command.side_effect = lambda args, **kw: (events.append(("command", args)), original(args, **kw))[1]
        self.assertTrue(worker.apply())
        validator = ["xray", "run", "-test", "-config", str(core.RUN / "xray.json")]
        self.assertLess(events.index(("guard", True, {"intercept": False, "portal": {"enabled": False}})), events.index(("command", validator)))
        self.assertLess(events.index(("command", [worker.SERVICE, "stop"])), events.index(("command", validator)))
        self.assertLess(events.index(("command", validator)), events.index(("command", [worker.SERVICE, "start"])))
        self.assertEqual(events[-1], ("guard", True, {"intercept": True, "lease_until": self.now + 300, "portal": {"enabled": False}}))
        state = worker.runtime()
        self.assertEqual(state["configCountry"], "NL")
        self.assertEqual(state["leaseExpiresAt"], self.now + 300)
        self.assertTrue(state["fingerprint"])
        self.assertTrue(state["xrayFileDigest"])
        self.assertFalse(core.read_json(core.RUN / "status.json")["connected"])

    def test_unchanged_apply_does_not_execute_commands_or_reinstall_rules(self):
        worker.apply()
        self.reset_observers()
        self.assertFalse(worker.apply())
        self.command.assert_not_called()
        self.guard.assert_not_called()

    def test_foreign_connectivity_keeps_connected_with_separate_ru_outage_status(self):
        lease = self.lease()
        lease['resilience'] = {'version': 1}
        core.write_json(core.RUN / 'lease.json', lease)
        worker.apply()
        original = self.command.side_effect
        def command(args, **kwargs):
            if 'socks5h://127.0.0.1:10809' in args:
                return subprocess.CompletedProcess(args, 28, '000', '')
            return original(args, **kwargs)
        self.command.side_effect = command
        worker.probe()
        observed = core.read_json(core.RUN / 'status.json')
        self.assertTrue(observed['connected'])
        self.assertFalse(observed['ru_available'])
        self.command.side_effect = original
        worker.probe()
        self.assertTrue(core.read_json(core.RUN / 'status.json')['ru_available'])

    def test_lease_renewal_only_rearms_kernel_deadline(self):
        worker.apply()
        self.lease(seconds=600)
        self.reset_observers()
        self.assertTrue(worker.apply())
        self.command.assert_not_called()
        self.guard.assert_called_once_with(True, intercept=True, lease_until=self.now + 600, portal={"enabled": False})

    def test_ru_only_outage_and_recovery_are_recorded_without_restarting_foreign_path(self):
        lease = self.lease()
        lease['resilience'] = {'version': 1}
        core.write_json(core.RUN / 'lease.json', lease)
        worker.apply()
        worker.probe()
        self.reset_observers()
        with patch.object(worker, 'probe_egress', side_effect=[
                (True, [{'target': 'primary', 'curl_code': 0, 'http_code': '204'}]),
                (False, [{'target': 'primary', 'curl_code': 35, 'http_code': '000'}])]):
            worker.probe()
        health = core.read_json(core.RUN / 'probe-health.json')
        self.assertTrue(health['connected'])
        self.assertFalse(health['ru_available'])
        self.assertEqual(health['reason'], 'ru_unavailable')
        self.assertEqual(health['failures'], 0)
        self.assertIsNone(health['failed_since'])
        self.assertFalse(worker.apply(recovery_generation=worker.runtime()['fingerprint']))
        worker.probe()
        worker.probe()
        events = core.read_json(core.RUN / 'probe-events.json')['events']
        self.assertEqual([row['reason'] for row in events], ['healthy', 'ru_unavailable', 'healthy'])
        self.assertIs(events[-1]['ru_available'], True)
        self.assertEqual((core.RUN / 'probe-events.json').stat().st_mode & 0o777, 0o600)
        self.assertFalse(any(args[0] == worker.SERVICE for args in self.events))

    def test_repeated_ru_only_failures_keep_a_bounded_private_history(self):
        lease = self.lease()
        lease['resilience'] = {'version': 1}
        core.write_json(core.RUN / 'lease.json', lease)
        worker.apply()
        core.write_json(core.RUN / 'probe-events.json', {'events': [{'old': True}] * 64})
        with patch.object(worker, 'probe_egress', side_effect=[(True, []), (False, [])]):
            worker.probe()
        events = core.read_json(core.RUN / 'probe-events.json')['events']
        self.assertEqual(len(events), 64)
        self.assertEqual(events[-1]['reason'], 'ru_unavailable')

    def test_external_guard_transition_invalidates_cached_intercept_mode(self):
        worker.apply()
        previous = worker.runtime()["firewallGeneration"]
        # Reproduce an API disable→enable before the queued worker could run:
        # desired config and Xray stay the same, but the API installed a drop.
        engine.firewall(True, intercept=False)
        self.assertNotEqual(core.read_json(core.RUN / "firewall-state.json")["generation"], previous)
        self.reset_observers()
        self.assertTrue(worker.apply())
        self.guard.assert_called_once_with(True, intercept=True, lease_until=self.now + 300, portal={"enabled": False})
        self.command.assert_not_called()
        self.assertEqual(worker.runtime()["firewallGeneration"], core.read_json(core.RUN / "firewall-state.json")["generation"])

    def test_missing_firewall_receipt_cannot_skip_protection(self):
        worker.apply()
        (core.RUN / "firewall-state.json").unlink()
        self.reset_observers()
        self.assertTrue(worker.apply())
        self.guard.assert_called_once_with(True, intercept=True, lease_until=self.now + 300, portal={"enabled": False})
        self.command.assert_not_called()

    def test_runtime_fingerprint_cannot_hide_a_changed_config_file(self):
        worker.apply()
        core.write_json(core.RUN / "xray.json", {"unexpected": "local change"})
        self.reset_observers()
        worker.apply()
        self.assertIn([worker.SERVICE, "stop"], self.events)
        self.assertIn([worker.SERVICE, "start"], self.events)
        self.assertEqual(core.read_json(core.RUN / "xray.json"), self.render.return_value)

    def test_genuinely_dead_service_is_restarted_under_guard(self):
        worker.apply()
        self.alive = False
        self.reset_observers()
        worker.apply()
        self.assertEqual(self.guard.call_args_list[0].kwargs, {"intercept": False, "portal": {"enabled": False}})
        self.assertIn([worker.SERVICE, "stop"], self.events)
        self.assertIn([worker.SERVICE, "start"], self.events)

    def test_failed_validation_clears_stale_fingerprint_and_retains_guard(self):
        worker.apply()
        self.render.return_value = {"changed": True}
        original = self.command.side_effect
        self.command.side_effect = lambda args, **kw: (_ for _ in ()).throw(core.Error("private validator body", 503)) if args[:3] == ["xray", "run", "-test"] else original(args, **kw)
        with self.assertRaises(core.Error):
            worker.apply()
        self.assertFalse(self.alive)
        state = worker.runtime()
        self.assertNotIn("fingerprint", state)
        self.assertEqual(state["firewallMode"], [True, False, "br-teavpn", None])
        self.assertEqual(state["retryApplyAt"], self.now + 5)
        self.reset_observers()
        worker.apply()
        self.command.assert_not_called()
        self.guard.assert_not_called()

    def test_failed_new_guard_does_not_kill_a_still_valid_tunnel(self):
        worker.apply()
        self.render.return_value = {"changed": True}
        self.guard.side_effect = core.Error("guard failed", 503)
        self.reset_observers()
        with self.assertRaises(core.Error):
            worker.apply()
        self.assertTrue(self.alive)
        self.command.assert_not_called()

    def test_country_mismatch_stops_without_rendering_or_retry_loop(self):
        worker.apply()
        self.lease(country="DE")
        self.reset_observers()
        worker.apply()
        self.render.assert_not_called()
        self.assertFalse(self.alive)
        self.assertEqual(worker.runtime()["firewallMode"], [True, False, "br-teavpn", None])
        result = worker.deadlines("apply")
        self.assertEqual(result["nextCloudAt"], self.now)
        self.assertIsNone(result["retryApplyAt"])
        self.assertTrue(result["stopRequired"])

    def test_revoked_lease_stops_even_if_replacing_guard_fails(self):
        worker.apply()
        (core.RUN / "lease.json").unlink()
        self.guard.side_effect = core.Error("guard failed", 503)
        self.reset_observers()
        with self.assertRaises(core.Error):
            worker.apply()
        self.assertFalse(self.alive)
        self.assertIn([worker.SERVICE, "stop"], self.events)

    def test_lease_expiring_during_validation_never_starts_service(self):
        original = self.command.side_effect
        def command(args, **kw):
            result = original(args, **kw)
            if args[:3] == ["xray", "run", "-test"]:
                self.now += 301
            return result
        self.command.side_effect = command
        with self.assertRaises(core.Error):
            worker.apply()
        self.assertNotIn([worker.SERVICE, "start"], self.events)
        self.assertEqual(worker.runtime()["firewallMode"], [True, False, "br-teavpn", None])

    def test_expiry_can_stop_procd_while_worker_holds_state_lock(self):
        original = self.command.side_effect
        def command(args, **kw):
            result = original(args, **kw)
            if args[:3] == ["xray", "run", "-test"]:
                # The controller expiry path must use independent procd stop,
                # not wait for this worker's state flock or validation result.
                with ThreadPoolExecutor(max_workers=1) as executor:
                    executor.submit(worker.service, "stop").result(timeout=1)
                self.now += 301
            return result
        self.command.side_effect = command
        with self.assertRaises(core.Error):
            worker.apply()
        self.assertNotIn([worker.SERVICE, "start"], self.events)
        self.assertFalse(self.alive)

    def test_final_service_gate_rejection_cannot_enable_interception(self):
        original = self.command.side_effect
        def command(args, **kw):
            if args == [worker.SERVICE, "start"]:
                self.now += 301
                raise core.Error("lease gate rejected", 403)
            return original(args, **kw)
        self.command.side_effect = command
        with self.assertRaises(core.Error):
            worker.apply()
        self.assertFalse(self.alive)
        self.assertEqual(worker.runtime()["firewallMode"], [True, False, "br-teavpn", None])
        self.assertNotIn("fingerprint", worker.runtime())

    def test_explicit_direct_mode_only_removes_its_own_guard(self):
        worker.apply()
        core.write_json(core.CONFIG / "settings.json", {"enabled": False, "allow_vpn_direct": True})
        with patch.object(core, "vpn_guard_enabled", return_value=False):
            self.reset_observers()
            worker.apply()
        self.guard.assert_called_once_with(False, intercept=False, portal={"enabled": False})
        self.assertFalse(self.alive)
        self.render.assert_not_called()

    def test_probe_requires_actual_socks_204_without_config_or_firewall_work(self):
        worker.apply()
        self.reset_observers()
        worker.probe()
        self.assertTrue(core.read_json(core.RUN / "status.json")["connected"])
        self.guard.assert_not_called()
        self.render.assert_not_called()
        self.assertEqual(len(self.events), 1)
        self.assertEqual(self.events[0][0], "curl")
        self.assertIn("socks5h://127.0.0.1:10808", self.events[0])
        self.assertIn("=https", self.events[0])
        self.command.return_value = subprocess.CompletedProcess([], 0, "200", "")
        self.command.side_effect = None
        worker.probe()
        self.assertFalse(core.read_json(core.RUN / "status.json")["connected"])
        self.assertIsNone(worker.runtime()["retryApplyAt"])

    def test_dead_probe_requests_apply_without_restarting_itself(self):
        worker.apply()
        self.alive = False
        self.reset_observers()
        worker.probe()
        self.command.assert_not_called()
        self.guard.assert_not_called()
        self.render.assert_not_called()
        self.assertEqual(worker.runtime()["retryApplyAt"], self.now)

    def fail_tunnel(self, *, internet=True):
        original = self.command.side_effect
        def command(args, **kwargs):
            if args[0] == "curl" and ("--proxy" in args or not internet):
                return subprocess.CompletedProcess(args, 28, "000", "private-error-body")
            return original(args, **kwargs)
        self.command.side_effect = command
        for attempt in range(3):
            if attempt:
                self.now += 20
            worker.probe()

    def test_independent_probe_preserves_connection_when_only_primary_origin_fails(self):
        worker.apply()
        original = self.command.side_effect
        def command(args, **kwargs):
            if args[0] == "curl" and args[-1] != worker.FALLBACK_PROBE:
                return subprocess.CompletedProcess(args, 28, "000", "private-error-body")
            return original(args, **kwargs)
        self.command.side_effect = command
        worker.probe()
        self.assertTrue(core.read_json(core.RUN / "status.json")["connected"])
        health = core.read_json(core.RUN / "probe-health.json")
        self.assertEqual([row["curl_code"] for row in health["vpn"]], [28, 0])
        self.assertEqual(health["failures"], 0)
        self.assertNotIn("private-error-body", (core.RUN / "probe-health.json").read_text())

    def test_confirmed_hung_tunnel_restarts_after_cloud_refresh_with_same_configuration(self):
        worker.apply()
        self.fail_tunnel()
        self.reset_observers()
        core.write_json(core.RUN / "recover-route.json", {"requested_at": self.now, "country": "NL"})
        with patch.object(engine, "poll_cloud", return_value=None):
            applied, error = worker.cloud()
        self.assertTrue(applied)
        self.assertIsNone(error)
        self.assertIn([worker.SERVICE, "stop"], self.events)
        self.assertIn([worker.SERVICE, "start"], self.events)
        self.assertEqual(worker.runtime()["lastRecoveryAt"], self.now)
        self.assertEqual(core.read_json(core.RUN / "probe-health.json")["failures"], 0)
        self.assertTrue(self.alive)

    def test_missing_wan_does_not_restart_a_live_tunnel(self):
        worker.apply()
        self.fail_tunnel(internet=False)
        generation = worker.runtime()["fingerprint"]
        self.reset_observers()
        self.assertFalse(worker.apply(recovery_generation=generation))
        self.command.assert_not_called()
        self.assertEqual(core.read_json(core.RUN / "probe-health.json")["reason"], "internet_unavailable")

    def test_single_failed_probe_does_not_trigger_tunnel_restart(self):
        worker.apply()
        original = self.command.side_effect
        self.command.side_effect = lambda args, **kw: (subprocess.CompletedProcess(args, 28, "000", "")
            if args[0] == "curl" and "--proxy" in args else original(args, **kw))
        worker.probe()
        generation = worker.runtime()["fingerprint"]
        self.reset_observers()
        self.assertFalse(worker.apply(recovery_generation=generation))
        self.command.assert_not_called()

    def test_recovery_rechecks_new_health_and_ignores_a_delayed_cloud_result(self):
        worker.apply()
        self.fail_tunnel()
        core.write_json(core.RUN / "recover-route.json", {"requested_at": self.now, "country": "NL"})
        def recovered():
            health = core.read_json(core.RUN / "probe-health.json")
            health.update(connected=True, reason="healthy", failures=0)
            core.write_json(core.RUN / "probe-health.json", health)
        self.reset_observers()
        with patch.object(engine, "poll_cloud", side_effect=recovered):
            self.assertFalse(worker.cloud()[0])
        self.command.assert_not_called()

    def test_recovery_uses_valid_cached_lease_when_cloud_is_temporarily_unreachable(self):
        worker.apply()
        self.fail_tunnel()
        core.write_json(core.RUN / "recover-route.json", {"requested_at": self.now, "country": "NL"})
        with patch.object(engine, "poll_cloud", return_value="temporarily unavailable"):
            self.assertTrue(worker.cloud()[0])
        self.assertTrue(self.alive)

    def test_sustained_failure_remains_recoverable_after_five_minutes(self):
        worker.apply()
        self.fail_tunnel()
        generation = worker.runtime()['fingerprint']
        # A delayed recovery request must still use current failed probes,
        # even if this continuous outage began more than five minutes ago.
        health = core.read_json(core.RUN / 'probe-health.json')
        health['failed_since'] = self.now - 600
        core.write_json(core.RUN / 'probe-health.json', health)
        self.reset_observers()
        self.assertTrue(worker.apply(recovery_generation=generation))
        self.assertIn([worker.SERVICE, 'stop'], self.events)
        self.assertIn([worker.SERVICE, 'start'], self.events)

    def test_long_outage_still_requires_a_recent_successful_wan_probe(self):
        worker.apply()
        self.fail_tunnel()
        generation = worker.runtime()['fingerprint']
        health = core.read_json(core.RUN / 'probe-health.json')
        health['failed_since'] = self.now - 600
        for changes in [{'checked_at': self.now - 46}, {'internet_online': False},
                        {'internet_online': None}, {'reason': 'internet_unavailable'}]:
            core.write_json(core.RUN / 'probe-health.json', {**health, **changes})
            self.reset_observers()
            self.assertFalse(worker.apply(recovery_generation=generation))
            self.command.assert_not_called()

    def test_recovery_cooldown_prevents_repeated_restarts_and_resets_with_generation(self):
        worker.apply()
        self.fail_tunnel()
        generation = worker.runtime()["fingerprint"]
        state = worker.runtime()
        state["lastRecoveryAt"] = self.now - 60
        worker.persist(state)
        self.reset_observers()
        self.assertFalse(worker.apply(recovery_generation=generation))
        self.command.assert_not_called()
        self.now += 120
        self.fail_tunnel()
        self.reset_observers()
        self.assertFalse(worker.apply(recovery_generation="old-generation"))
        self.command.assert_not_called()
        self.assertTrue(worker.apply(recovery_generation=generation))

    def test_old_or_corrupt_probe_evidence_cannot_restart_tunnel(self):
        worker.apply()
        self.fail_tunnel()
        generation = worker.runtime()["fingerprint"]
        health = core.read_json(core.RUN / "probe-health.json")
        for changes in ({"checked_at": self.now - 46}, {"country": "DE"}, {"failures": True},
                        {"generation": "stale"}, {"failed_since": self.now + 1}):
            core.write_json(core.RUN / "probe-health.json", {**health, **changes})
            self.reset_observers()
            self.assertFalse(worker.apply(recovery_generation=generation))
            self.command.assert_not_called()

    def test_lost_kernel_route_cannot_report_connected_and_repairs_without_xray_restart(self):
        worker.apply()
        self.reset_observers()
        self.forwarding.return_value = False
        worker.probe()
        self.assertFalse(core.read_json(core.RUN / "status.json")["connected"])
        self.assertIsNone(worker.runtime()["firewallGeneration"])
        self.assertEqual(worker.runtime()["retryApplyAt"], self.now)
        self.command.assert_not_called()
        self.assertTrue(worker.apply())
        self.assertTrue(self.alive)
        self.command.assert_not_called()
        self.guard.assert_called_once_with(True, intercept=True, lease_until=self.now + 300, portal={"enabled": False})

    def test_unknown_kernel_observation_does_not_restart_or_replace_guard(self):
        worker.apply()
        self.reset_observers()
        self.forwarding.return_value = None
        worker.probe()
        self.assertFalse(core.read_json(core.RUN / "status.json")["connected"])
        self.assertIsNone(worker.runtime()["retryApplyAt"])
        self.guard.assert_not_called()
        self.command.assert_not_called()

    def test_authorized_route_recovery_ignores_normal_state_cache(self):
        worker.apply()
        core.write_json(core.RUN / "cloud.json", {"refresh_at":self.now + 300, "subscription":{"status":"active"}})
        core.write_json(core.RUN / "recover-route.json", {"requested_at":self.now, "country":"NL"})
        def poll():
            self.assertEqual(core.read_json(core.RUN / "cloud.json")["refresh_at"], 0)
        with patch.object(engine, "poll_cloud", side_effect=poll):
            worker.cloud()
        self.assertFalse((core.RUN / "recover-route.json").exists())

    def test_stale_or_different_country_recovery_does_not_bypass_cache(self):
        worker.apply()
        for marker in ({"requested_at":self.now-100,"country":"NL"}, {"requested_at":self.now,"country":"DE"}):
            core.write_json(core.RUN / "cloud.json", {"refresh_at":self.now + 300,"subscription":{"status":"active"}})
            core.write_json(core.RUN / "recover-route.json", marker)
            with patch.object(engine,"poll_cloud"):
                worker.cloud()
            self.assertEqual(core.read_json(core.RUN / "cloud.json")["refresh_at"],self.now+300)

    def test_late_probe_cannot_claim_success_after_country_change(self):
        worker.apply()
        original = self.command.side_effect
        def change_country(args, **kwargs):
            value = core.settings()
            value["country"] = "DE"
            core.write_json(core.CONFIG / "settings.json", value)
            return original(args, **kwargs)
        self.command.side_effect = change_country
        worker.probe()
        self.assertFalse(core.read_json(core.RUN / "status.json")["connected"])

    def test_cloud_rejection_removes_lease_then_stops_independent_service(self):
        worker.apply()
        def revoke():
            (core.RUN / "lease.json").unlink()
            return "Доступ отозван"
        with patch.object(engine, "poll_cloud", side_effect=revoke):
            result = worker.run("cloud")
        self.assertFalse(self.alive)
        self.assertEqual(result["error"], "Доступ отозван")
        self.assertEqual(result["nextCloudAt"], self.now + 30)
        self.assertTrue(result["stopRequired"])

    def test_missing_lease_invalidates_state_cache_before_cloud_poll(self):
        (core.RUN / "lease.json").unlink()
        core.write_json(core.RUN / "cloud.json", {"refresh_at": self.now + 299, "config_country": "NL"})
        def poll():
            self.assertEqual(core.read_json(core.RUN / "cloud.json")["refresh_at"], 0)
            self.lease()
            return None
        with patch.object(engine, "poll_cloud", side_effect=poll):
            worker.cloud()
        self.assertTrue(self.alive)

    def test_confirmed_unpaid_state_honors_renewal_deadline_without_hot_cloud_loop(self):
        (core.RUN / "lease.json").unlink()
        core.write_json(core.RUN / "cloud.json", {"subscription": {"status": "unpaid"},
                                                 "refresh_at": self.now + 30})

        def poll():
            self.assertEqual(core.read_json(core.RUN / "cloud.json")["refresh_at"], self.now + 30)
            return None

        with patch.object(engine, "poll_cloud", side_effect=poll):
            result = worker.run("cloud")
        self.assertEqual(result["nextCloudAt"], self.now + 30)
        self.assertIsNone(result["retryApplyAt"])
        self.assertTrue(result["stopRequired"])
        self.assertFalse(self.alive)

    def test_revoked_and_expired_states_wait_for_the_next_server_refresh(self):
        (core.RUN / "lease.json").unlink()
        for cached in ({"access_rejected": "revoked"},
                       {"subscription": {"status": "active", "expires_at": "2020-01-01T00:00:00Z"}}):
            with self.subTest(cached=cached):
                core.write_json(core.RUN / "cloud.json", {**cached, "refresh_at": self.now + 30})
                self.assertEqual(worker.deadlines("cloud")["nextCloudAt"], self.now + 30)

    def test_probe_system_error_clears_connected_without_restarting(self):
        worker.apply()
        worker.probe()
        self.command.side_effect = core.Error("private system error", 503)
        worker.probe()
        self.assertFalse(core.read_json(core.RUN / "status.json")["connected"])
        self.assertIsNone(worker.runtime()["retryApplyAt"])

    def test_probe_bus_error_is_unknown_without_heavy_restart_request(self):
        worker.apply()
        self.running.side_effect = core.Error("bus unavailable", 503)
        worker.probe()
        self.assertFalse(core.read_json(core.RUN / "status.json")["connected"])
        self.assertIsNone(worker.runtime()["retryApplyAt"])

    def test_malformed_settings_produces_bounded_fail_closed_result(self):
        core.write_json(core.CONFIG / "settings.json", [])
        result = worker.run("apply")
        self.assertTrue(result["stopRequired"])
        self.assertEqual(result["retryApplyAt"], self.now + 5)
        self.assertNotIn("private-test-token", json.dumps(result))

    def test_result_is_atomic_private_bounded_and_contains_no_config_secrets(self):
        with patch.dict(worker.os.environ, {"TEAVPN_WORKER_ID": "test-boot-1"}):
            result = worker.run("apply")
        self.assertEqual(result["workerId"], "test-boot-1")
        self.assertEqual(core.read_json(core.RUN / worker.RESULT), result)
        self.assertEqual((core.RUN / worker.RESULT).stat().st_mode & 0o777, 0o600)
        self.assertNotIn("private-test-token", json.dumps(result))
        self.assertNotIn("fingerprint", result)

    def test_busy_worker_fails_without_waiting_applying_or_overwriting_result(self):
        previous = {"workerId": "orphan-controller-task", "applied": True}
        core.write_json(core.RUN / worker.RESULT, previous)
        started = worker.time.monotonic()
        with core.lock("worker"), patch.object(worker, "apply") as apply:
            with self.assertRaises(worker.WorkerBusy):
                worker.run("apply")
        self.assertLess(worker.time.monotonic() - started, 1)
        apply.assert_not_called()
        self.command.assert_not_called()
        self.assertEqual(core.read_json(core.RUN / worker.RESULT), previous)
        self.assertFalse((core.RUN / worker.STATE).exists())

    def test_unpaired_router_only_refreshes_payment_garden_without_invalidlease_retry_loop(self):
        (core.CONFIG / "device.json").unlink()
        (core.RUN / "lease.json").unlink()
        result = worker.run("apply")
        self.assertEqual(result["nextCloudAt"], self.now + 300)
        self.assertIsNone(result["nextFleetAt"])
        self.assertIsNone(result["retryApplyAt"])

    def test_identity_loss_replaces_interception_with_portal_even_with_stale_live_lease(self):
        worker.apply()
        (core.CONFIG / "device.json").unlink()
        self.reset_observers()
        worker.apply()
        self.guard.assert_called_once_with(True, intercept=False, portal={"enabled": True})
        self.assertFalse(self.alive)
        self.render.assert_not_called()
        self.assertTrue(worker.runtime()["portalEnabled"])
        self.assertTrue(worker.deadlines("apply")["stopRequired"])
        self.reset_observers()
        self.running.reset_mock()
        worker.probe()
        self.running.assert_not_called()
        self.command.assert_not_called()
        self.assertIsNone(worker.runtime().get("retryApplyAt"))

    def test_confirmed_paid_service_failure_removes_notice_while_guard_mode_is_unchanged(self):
        (core.RUN / "lease.json").unlink()
        worker.apply()
        self.assertTrue(worker.runtime()["portalEnabled"])
        core.write_json(core.RUN / "cloud.json", {"subscription": {"status": "active", "plan_code": "max_forever"}})
        self.reset_observers()
        worker.apply()
        self.guard.assert_called_once_with(True, intercept=False, portal={"enabled": False})
        self.assertFalse(worker.runtime()["portalEnabled"])
        self.render.assert_not_called()

    def test_revoked_token_overrides_stale_paid_status_and_live_lease(self):
        worker.apply()
        core.write_json(core.RUN / "cloud.json", {"subscription": {"status": "active"}, "access_rejected": "revoked"})
        self.reset_observers()
        worker.apply()
        self.guard.assert_called_once_with(True, intercept=False, portal={"enabled": True})
        self.assertFalse(self.alive)
        self.render.assert_not_called()

    def test_payment_dns_refresh_runs_outside_global_lock_and_reapplies_changed_garden(self):
        import fcntl
        (core.RUN / "lease.json").unlink()

        def refresh():
            receipt = core.read_json(core.RUN / "firewall-state.json")
            self.assertFalse(receipt["intercept"])
            self.assertEqual(receipt["portal"], {"enabled": True})
            self.assertFalse(self.alive)
            core.private_dir(core.RUN)
            with (core.RUN / "state.lock").open("a") as stream:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            core.write_json(core.RUN / "portal-dns.json", {"version": 1, "hosts": {"vpntea.store": {
                "addresses": ["8.8.8.8"], "sampledAt": self.now, "expiresAt": self.now + 900}}})
            return True

        self.refresh.side_effect = refresh
        worker.apply()
        self.reset_observers()
        worker.apply()
        self.guard.assert_not_called()
        self.now += 301
        self.reset_observers()
        worker.apply()
        self.guard.assert_called_once_with(True, intercept=False, portal={"enabled": True})
        self.render.assert_not_called()
        self.assertNotIn([worker.SERVICE, "start"], self.events)

    def test_cloud_auth_rejection_is_sealed_before_dns_can_reach_its_deadline(self):
        import fcntl
        for rejection, marker in ((401, "revoked"), (403, "denied")):
            with self.subTest(rejection=rejection):
                self.refresh.side_effect = None
                core.write_json(core.RUN / "cloud.json", {"subscription": {"status": "active"}})
                self.lease()
                worker.apply()
                self.assertTrue(self.alive)
                self.reset_observers()

                def blocked_dns():
                    self.assertFalse(self.alive)
                    self.assertIn([worker.SERVICE, "stop"], self.events)
                    self.assertFalse((core.RUN / "lease.json").exists())
                    self.assertEqual(core.read_json(core.RUN / "cloud.json")["access_rejected"], marker)
                    receipt = core.read_json(core.RUN / "firewall-state.json")
                    self.assertFalse(receipt["intercept"])
                    self.assertEqual(receipt["portal"], {"enabled": True})
                    state = worker.runtime()
                    self.assertIsNone(state["leaseExpiresAt"])
                    self.assertNotIn("fingerprint", state)
                    with (core.RUN / "state.lock").open("a") as stream:
                        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    raise worker.WorkerTimeout()

                self.refresh.side_effect = blocked_dns
                with (patch.multiple(engine, CONFIG=core.CONFIG, RUN=core.RUN),
                      patch.object(engine, "cloud", side_effect=core.Error("access rejected", rejection))):
                    with self.assertRaises(worker.WorkerTimeout):
                        worker.cloud()
                self.guard.assert_called_once_with(True, intercept=False, portal={"enabled": True})
                self.assertFalse(self.alive)
                self.assertNotIn([worker.SERVICE, "start"], self.events)

    def test_failed_captive_guard_still_stops_xray_and_never_starts_dns(self):
        worker.apply()
        (core.RUN / "lease.json").unlink()
        self.refresh.reset_mock()
        self.reset_observers()
        self.guard.side_effect = core.Error("guard failed", 503)
        with self.assertRaises(core.Error):
            worker.apply()
        self.assertFalse(self.alive)
        self.refresh.assert_not_called()
        self.assertNotIn("fingerprint", worker.runtime())

    def test_direct_mode_selected_during_dns_is_not_overwritten_by_captive_snapshot(self):
        worker.apply()
        (core.RUN / "lease.json").unlink()
        self.reset_observers()

        def select_direct():
            self.assertFalse(self.alive)
            core.write_json(core.CONFIG / "settings.json", {"enabled": False, "allow_vpn_direct": True})
            return False

        self.refresh.side_effect = select_direct
        with patch.object(core, "vpn_guard_enabled", side_effect=lambda config: not config.get("allow_vpn_direct")):
            worker.apply()
        self.assertEqual(self.guard.call_args_list[0].kwargs, {"intercept": False, "portal": {"enabled": True}})
        self.assertEqual(self.guard.call_args.args, (False,))
        self.assertEqual(self.guard.call_args.kwargs, {"intercept": False, "portal": {"enabled": False}})
        self.assertFalse(worker.runtime()["portalEnabled"])
        self.assertFalse(self.alive)
        self.render.assert_not_called()

    def test_renewal_and_country_change_during_dns_are_reconciled_from_fresh_state(self):
        worker.apply()
        (core.RUN / "lease.json").unlink()
        core.write_json(core.RUN / "cloud.json", {"subscription": {"status": "unpaid"}})
        self.reset_observers()

        def renew_access():
            self.assertFalse(self.alive)
            core.write_json(core.CONFIG / "settings.json", {"enabled": True, "country": "DE", "bypass_domains": []})
            core.write_json(core.RUN / "cloud.json", {"subscription": {"status": "active"}})
            self.lease(country="DE")
            return False

        self.refresh.side_effect = renew_access
        worker.apply()
        self.assertTrue(self.alive)
        self.assertEqual(worker.runtime()["configCountry"], "DE")
        self.assertFalse(worker.runtime()["portalEnabled"])
        self.assertEqual(self.guard.call_args.kwargs, {"intercept": True, "lease_until": self.now + 300,
                                                     "portal": {"enabled": False}})

    def test_successful_renewal_restores_vpn_and_removes_portal(self):
        (core.RUN / "lease.json").unlink()
        core.write_json(core.RUN / "cloud.json", {"subscription": {"status": "unpaid"}})
        worker.apply()
        self.lease()
        core.write_json(core.RUN / "cloud.json", {"subscription": {"status": "active"}})
        self.reset_observers()
        worker.apply()
        self.assertTrue(self.alive)
        self.assertFalse(worker.runtime()["portalEnabled"])
        self.assertEqual(self.guard.call_args.kwargs, {"intercept": True, "lease_until": self.now + 300,
                                                     "portal": {"enabled": False}})

    def test_explicit_direct_mode_removes_existing_portal_without_payment_dns(self):
        (core.RUN / "lease.json").unlink()
        worker.apply()
        core.write_json(core.CONFIG / "settings.json", {"enabled": False, "allow_vpn_direct": True})
        self.refresh.reset_mock()
        self.reset_observers()
        with patch.object(core, "vpn_guard_enabled", return_value=False):
            worker.apply()
        self.guard.assert_called_once_with(False, intercept=False, portal={"enabled": False})
        self.refresh.assert_not_called()

    def test_pairing_deadline_uses_server_poll_interval(self):
        core.write_json(core.CONFIG / "device.json", {"device_code": "private-code", "expires_at": self.now + 600})
        core.write_json(core.RUN / "pair-poll.json", {"next_poll": self.now + 5})
        self.assertEqual(worker.deadlines("cloud")["nextCloudAt"], self.now + 5)

    def test_fleet_read_only_cycle_does_not_reconcile_or_touch_xray(self):
        import fleet_agent
        with patch.object(fleet_agent, "cycle", return_value=90), patch.object(worker, "apply") as apply:
            self.assertFalse(worker.fleet())
        apply.assert_not_called()
        self.command.assert_not_called()
        self.assertEqual(worker.runtime()["nextFleetAt"], self.now + 90)

    def test_fleet_changed_settings_reconciles_even_after_lost_ack(self):
        import fleet_agent
        def cycle():
            core.write_json(core.CONFIG / "settings.json", {"enabled": False})
            raise fleet_agent.FleetError("management_unavailable")
        with patch.object(fleet_agent, "cycle", side_effect=cycle), patch.object(worker, "apply", return_value=True) as apply:
            self.assertTrue(worker.fleet())
        apply.assert_called_once_with()
        self.assertEqual(core.read_json(core.RUN / "fleet-status.json"), {"error_code": "MANAGEMENT_UNAVAILABLE"})


class ProcdLivenessTests(unittest.TestCase):
    def test_only_running_service_with_matching_live_pid_counts(self):
        states = ({}, {"teavpn-xray": {"instances": {"main": {"running": False, "pid": 41}}}},
                  {"teavpn-xray": {"instances": {"main": {"running": True, "pid": 41}}}})
        for value, expected in zip(states, (False, False, True)):
            with self.subTest(value=value), patch.object(core, "ubus", return_value=value), patch.object(worker, "process_alive", return_value=True):
                self.assertEqual(worker.service_running(), expected)
        with patch.object(core, "ubus", return_value=states[-1]), patch.object(worker, "process_alive", return_value=False):
            self.assertFalse(worker.service_running())

    def test_bus_failure_is_not_misreported_as_a_dead_process(self):
        with patch.object(core, "ubus", side_effect=core.Error("bus unavailable", 503)):
            with self.assertRaises(core.Error):
                worker.service_running()

    def test_main_deadline_cannot_be_swallowed_by_library_error_handling(self):
        with (patch.object(sys, "argv", ["worker.py", "cloud"]),
              patch.object(worker.signal, "signal") as install,
              patch.object(worker.signal, "alarm") as alarm,
              patch.object(worker, "run", side_effect=worker.WorkerTimeout)):
            with self.assertRaises(SystemExit) as exit:
                worker.main()
        self.assertEqual(exit.exception.code, 124)
        install.assert_called_once_with(worker.signal.SIGALRM, worker.timed_out)
        self.assertEqual([call.args[0] for call in alarm.call_args_list], [55, 0])

    def test_busy_main_exits_temporary_failure_instead_of_another_resident_worker(self):
        with (patch.object(sys, "argv", ["worker.py", "apply"]),
              patch.object(worker.signal, "signal"), patch.object(worker.signal, "alarm") as alarm,
              patch.object(worker, "run", side_effect=worker.WorkerBusy)):
            with self.assertRaises(SystemExit) as exit:
                worker.main()
        self.assertEqual(exit.exception.code, 75)
        self.assertEqual([call.args[0] for call in alarm.call_args_list], [55, 0])

    def test_task_deadline_unwinds_subprocess_child_cleanup(self):
        from unittest.mock import MagicMock
        process = MagicMock()
        process.__enter__.return_value = process
        process.communicate.side_effect = worker.WorkerTimeout
        with patch.object(subprocess, "Popen", return_value=process):
            with self.assertRaises(worker.WorkerTimeout):
                core.command(["synthetic-test-command"])
        process.kill.assert_called_once_with()
        process.__exit__.assert_called_once()


if __name__ == "__main__":
    unittest.main()
