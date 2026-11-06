"""Host-only regressions for fail-closed routing; never execute router commands."""
import contextlib
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


LIB = Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"
sys.path.insert(0, str(LIB))
core = importlib.import_module("core")
engine = importlib.import_module("engine")


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.directory = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.config = self.directory / "etc"
        self.run = self.directory / "run"
        self.now = 1_800_000_000
        self.stack.enter_context(patch.multiple(core, CONFIG=self.config, RUN=self.run))
        self.stack.enter_context(patch.multiple(engine, CONFIG=self.config, RUN=self.run))
        self.stack.enter_context(patch.object(engine.time, "time", return_value=self.now))
        # Deny unexpected process/network activity even when a test misses a branch.
        self.command = self.stack.enter_context(patch.object(engine, "command", side_effect=AssertionError("Unexpected router command")))
        self.cloud = self.stack.enter_context(patch.object(engine, "cloud", side_effect=AssertionError("Unexpected cloud request")))
        self.stack.enter_context(patch.object(core, "command", side_effect=AssertionError("Unexpected core command")))
        self.stack.enter_context(patch.object(core, "cloud", side_effect=AssertionError("Unexpected network request")))
        self.popen = self.stack.enter_context(patch.object(engine.subprocess, "Popen", side_effect=AssertionError("Unexpected process")))
        self.settings(enabled=True)
        core.write_json(self.config / "defaults.json", {"probe_url": "https://probe.example/204"})

    def settings(self, **changes):
        value = {"enabled": True, "country": "NL", "bypass_domains": ["example.com"]}
        value.update(changes)
        core.write_json(self.config / "settings.json", value)
        return value

    def lease(self, seconds=300, country="NL"):
        value = {"version": 1, "country": country,
                 "valid_until": datetime.fromtimestamp(self.now + seconds, timezone.utc).isoformat()}
        core.write_json(self.run / "lease.json", value)
        return value

    def controller(self):
        controller = engine.Engine()
        guards = []

        def protect(enabled, intercept=False):
            guards.append((enabled, intercept))
            controller.firewall_mode = (enabled, intercept)

        self.stack.enter_context(patch.object(controller, "protect", side_effect=protect))
        return controller, guards

    def process(self):
        process = Mock()
        process.poll.return_value = None
        return process

    def test_capture_intercepts_dns_before_private_network_exemption(self):
        rules = engine.nft_rules("br-lan")
        capture = rules.split("chain capture {", 1)[1].split("chain guard", 1)[0]
        private = capture.index("ip daddr " + engine.PRIVATE + " return")
        self.assertLess(capture.index("meta nfproto ipv4 meta l4proto { tcp, udp } th dport 53"), private)
        self.assertLess(capture.index("meta nfproto ipv6 meta l4proto { tcp, udp } th dport 53 drop"), private)
        self.assertIn("th dport 53 meta mark set 0x5445 tproxy ip to :12345 accept", capture)

    def test_down_guard_drops_dns_before_allowing_private_lan(self):
        rules = engine.nft_rules("br-lan", intercept=False)
        capture = rules.split("chain capture {", 1)[1].split("chain guard", 1)[0]
        dns = capture.index("meta nfproto ipv4 meta l4proto { tcp, udp } th dport 53 drop")
        self.assertLess(dns, capture.index("ip daddr " + engine.PRIVATE + " return"))
        self.assertNotIn("tproxy", rules)

    def test_ipv6_cannot_bypass_the_ipv4_only_tunnel(self):
        for intercept in (False, True):
            with self.subTest(intercept=intercept):
                rules = engine.nft_rules("br-lan", intercept)
                guard = rules.split("chain guard {", 1)[1]
                self.assertIn('iifname "br-lan" meta nfproto ipv6 counter drop', guard)
                self.assertLess(guard.index("meta nfproto ipv6 counter drop"), guard.index("ip daddr"))
                self.assertIn('iifname "br-lan" counter drop', guard)

    def test_invalid_interface_never_becomes_nft_syntax(self):
        for interface in ('br-lan"; flush ruleset', "br-lan\n", "", "x" * 16):
            with self.subTest(interface=interface), self.assertRaises(core.Error):
                engine.nft_rules(interface)
        self.command.assert_not_called()

    def test_firewall_replaces_its_own_table_atomically_without_touching_fw4(self):
        def command(args, **kwargs):
            if args == ["nft", "list", "table", "inet", "teavpn"]:
                return subprocess.CompletedProcess(args, 0, "", "")
            if args == ["ip", "-j", "rule", "show"]:
                existing = [{"priority": int(engine.PRIORITY), "table": int(engine.TABLE), "fwmark": int(engine.MARK, 16)}]
                return subprocess.CompletedProcess(args, 0, json.dumps(existing), "")
            return subprocess.CompletedProcess(args, 0, "", "")

        self.command.side_effect = command
        with patch.object(core, "lan_device", return_value="br-lan"):
            engine.firewall(True, intercept=True)
        calls = self.command.call_args_list
        batches = [call for call in calls if call.args[0][:2] == ["nft", "-c"] or call.args[0][:2] == ["nft", "-f"]]
        self.assertEqual(len(batches), 2)
        self.assertEqual(batches[0].args[0], ["nft", "-c", "-f", "-"])
        self.assertEqual(batches[1].args[0], ["nft", "-f", "-"])
        self.assertEqual(batches[0].kwargs["data"], batches[1].kwargs["data"])
        self.assertTrue(batches[1].kwargs["data"].startswith("delete table inet teavpn\ntable inet teavpn {"))
        for call in calls:
            serialized = json.dumps([call.args, call.kwargs])
            self.assertNotIn("fw4", serialized)
            self.assertNotIn("flush ruleset", serialized)
        self.assertFalse(any(call.args[0][:3] == ["ip", "rule", "add"] for call in calls), "Existing owned rule must not be duplicated")

    def test_disabling_firewall_removes_only_its_table_rule_and_routes(self):
        self.command.side_effect = lambda args, **kwargs: subprocess.CompletedProcess(args, 0, "", "")
        engine.firewall(False)
        self.assertEqual([call.args[0] for call in self.command.call_args_list], [
            ["nft", "list", "table", "inet", "teavpn"],
            ["nft", "delete", "table", "inet", "teavpn"],
            ["ip", "rule", "del", "priority", engine.PRIORITY, "fwmark", engine.MARK + "/0xffff", "lookup", engine.TABLE],
            ["ip", "route", "flush", "table", engine.TABLE],
        ])

    def test_startup_installs_kill_switch_before_polling_cloud(self):
        events, handlers = [], {}
        real = engine.Engine()
        self.stack.enter_context(patch.object(real, "protect", side_effect=lambda enabled, intercept=False: events.append(("guard", enabled, intercept))))
        self.stack.enter_context(patch.object(engine, "Engine", return_value=real))
        self.stack.enter_context(patch.object(engine, "firewall", side_effect=lambda enabled, intercept=True: events.append(("final", enabled, intercept))))
        self.stack.enter_context(patch.object(engine.signal, "signal", side_effect=lambda number, handler: handlers.__setitem__(number, handler)))
        self.stack.enter_context(patch.object(engine.time, "sleep", side_effect=lambda _: handlers[signal.SIGTERM](None, None)))
        self.stack.enter_context(patch.object(sys, "argv", ["engine.py"]))
        self.cloud.side_effect = AssertionError("No credential means no network request")
        with patch.object(engine, "poll_cloud", side_effect=lambda: events.append(("cloud",))):
            engine.main()
        first_cloud = events.index(("cloud",))
        self.assertIn(("guard", True, False), events[:first_cloud])
        self.assertEqual(events[-1], ("final", True, False), "Stopping the daemon must retain the desired kill switch")

    def test_expired_lease_stops_xray_and_retains_a_drop_guard(self):
        self.lease(seconds=-1)
        controller, guards = self.controller()
        controller.process = process = self.process()
        controller.fingerprint = "previous"
        controller.firewall_mode = (True, True)
        controller.reconcile()
        process.terminate.assert_called_once_with()
        process.wait.assert_called_once_with(timeout=3)
        self.assertIsNone(controller.process)
        self.assertIsNone(controller.fingerprint)
        self.assertEqual(guards[-1], (True, False))
        status = core.read_json(self.run / "status.json")
        self.assertFalse(status["connected"])
        self.assertTrue(status["error"])
        self.popen.assert_not_called()
        self.cloud.assert_not_called()

    def test_country_mismatch_fails_closed_before_config_render_or_start(self):
        self.lease(country="DE")
        controller, guards = self.controller()
        controller.process = process = self.process()
        with patch.object(core, "xray_config") as render:
            controller.reconcile()
        process.terminate.assert_called_once()
        render.assert_not_called()
        self.popen.assert_not_called()
        self.assertEqual(guards[-1], (True, False))
        self.assertFalse(core.read_json(self.run / "status.json")["connected"])

    def test_disabled_desired_state_stops_xray_and_removes_guard(self):
        self.settings(enabled=False)
        self.lease()
        controller, guards = self.controller()
        controller.process = process = self.process()
        controller.reconcile()
        process.terminate.assert_called_once()
        self.assertEqual(guards, [(False, False)])
        self.assertFalse(core.read_json(self.run / "status.json")["connected"])
        self.cloud.assert_not_called()
        self.popen.assert_not_called()

    def test_entitlement_rejections_invalidate_existing_lease_immediately(self):
        for status in (401, 403):
            with self.subTest(status=status):
                self.lease()
                core.write_json(self.config / "device.json", {"access_token": "unit-test-token"})
                core.write_json(self.run / "cloud.json", {})
                self.cloud.side_effect = core.Error("Доступ отозван", status)
                self.assertEqual(engine.poll_cloud(), "Доступ отозван")
                self.assertFalse((self.run / "lease.json").exists())
                cached = core.read_json(self.run / "cloud.json")
                self.assertEqual(cached["error"], "Доступ отозван")
                self.assertEqual(cached["refresh_at"], self.now + 30)

    def test_configuration_rejection_also_invalidates_a_previously_valid_lease(self):
        self.lease()
        core.write_json(self.config / "device.json", {"access_token": "unit-test-token"})
        self.cloud.side_effect = [
            {"countries": [{"code": "NL", "name": "Нидерланды"}], "subscription": {"status": "active"}},
            core.Error("Подписка истекла", 403),
        ]
        self.assertEqual(engine.poll_cloud(), "Подписка истекла")
        self.assertFalse((self.run / "lease.json").exists())
        self.assertEqual(self.cloud.call_args_list[-1].args, ("/config?country=NL",))

    def test_cloud_unpaid_state_invalidates_lease_without_requesting_config(self):
        self.lease()
        core.write_json(self.config / "device.json", {"access_token": "unit-test-token"})
        self.cloud.side_effect = None
        self.cloud.return_value = {"countries": [{"code": "NL", "name": "Нидерланды"}], "subscription": {"status": "unpaid"}}
        self.assertIsNone(engine.poll_cloud())
        self.assertFalse((self.run / "lease.json").exists())
        self.cloud.assert_called_once_with("/state", token="unit-test-token")

    def test_country_change_bypasses_cached_cloud_refresh_and_requests_matching_lease(self):
        self.settings(country="DE")
        core.write_json(self.config / "device.json", {"access_token": "unit-test-token"})
        core.write_json(self.run / "cloud.json", {"refresh_at": self.now + 299, "config_country": "NL"})
        lease = self.lease(country="DE")
        self.cloud.side_effect = [
            {"countries": [{"code": "NL", "name": "Нидерланды"}, {"code": "DE", "name": "Германия"}], "subscription": {"status": "active"}},
            lease,
        ]
        with patch.object(core, "xray_config", return_value={}) as render:
            self.assertIsNone(engine.poll_cloud())
        render.assert_called_once_with(lease, ["example.com"])
        self.assertEqual(self.cloud.call_args_list[-1].args, ("/config?country=DE",))
        self.assertEqual(core.read_json(self.run / "cloud.json")["config_country"], "DE")

    def test_unconfirmed_probe_does_not_report_connected(self):
        self.lease()
        controller, guards = self.controller()
        self.popen.side_effect = None
        self.popen.return_value = self.process()
        self.command.side_effect = lambda args, **kwargs: subprocess.CompletedProcess(args, 0, "200" if args[0] == "curl" else "", "")
        with patch.object(core, "xray_config", return_value={"unit-test": True}):
            controller.reconcile()
        self.assertEqual(guards[-1], (True, True))
        status = core.read_json(self.run / "status.json")
        self.assertFalse(status["connected"], "A running Xray process is insufficient; the probe must return 204")
        curl = next(call.args[0] for call in self.command.call_args_list if call.args[0][0] == "curl")
        self.assertIn("socks5h://127.0.0.1:10808", curl)
        self.assertIn("=https", curl)


if __name__ == "__main__":
    unittest.main()
