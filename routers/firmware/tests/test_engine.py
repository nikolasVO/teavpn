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
HOST_POPEN = subprocess.Popen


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
        self.stack.enter_context(patch.object(core, "vpn_device", return_value="br-lan"))
        self.stack.enter_context(patch.object(core, "lan_device", return_value="br-lan"))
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

    def test_kernel_forwarding_requires_live_capture_policy_and_local_route(self):
        nft = {"nftables": [{"set":{"name":"live_vpn","elem":[{"elem":{"val":"br-lan","expires":250}}]}},
            *[{"chain":{"name":name}} for name in ("capture","guard","lease_replies")],
            *[{"rule":{"chain":"capture","expr":[{"tproxy":{"family":"ip","port":12345}}]}} for _ in range(2)]]}
        routes = [{"type":"local","dst":"default","dev":"lo"}]
        rules = [{"priority":int(engine.PRIORITY),"table":int(engine.TABLE),"fwmark":engine.MARK}]
        def observe(args, **kwargs):
            value = nft if args[0]=='nft' else routes if 'route' in args else rules
            return subprocess.CompletedProcess(args,0,json.dumps(value),'')
        self.command.side_effect = observe
        self.assertTrue(engine.forwarding_ready('br-lan'))
        routes.clear()
        self.assertFalse(engine.forwarding_ready('br-lan'), 'SOCKS success cannot hide a missing local route')
        routes.append({"type":"local","dst":"default","dev":"lo"})
        rules.clear()
        self.assertFalse(engine.forwarding_ready('br-lan'))
        rules.append({"priority":int(engine.PRIORITY),"table":int(engine.TABLE),"fwmark":engine.MARK})
        nft['nftables'][0]['set']['elem'][0]['elem']['expires'] = 0
        self.assertFalse(engine.forwarding_ready('br-lan'))

    def test_kernel_query_failure_is_unknown_instead_of_a_confirmed_missing_route(self):
        self.command.return_value = subprocess.CompletedProcess([],1,'','Permission denied')
        self.command.side_effect = None
        self.assertIsNone(engine.forwarding_ready('br-lan'))
        self.command.return_value = subprocess.CompletedProcess([],1,'','No such file or directory')
        self.assertIs(engine.forwarding_ready('br-lan'),False)

    def test_legacy_engine_entrypoint_delegates_without_another_controller_or_xray(self):
        self.command.side_effect = None
        self.command.return_value = subprocess.CompletedProcess([], 0, "", "")
        with (patch.object(sys, "argv", ["engine.py"]),
              patch.object(engine, "Engine") as controller,
              patch.object(engine, "poll_cloud") as cloud,
              patch.object(engine, "firewall") as firewall,
              patch.object(engine.time, "sleep") as sleep):
            engine.main()
        self.command.assert_called_once_with(["/etc/init.d/teavpn", "start"])
        controller.assert_not_called()
        cloud.assert_not_called()
        firewall.assert_not_called()
        sleep.assert_not_called()
        self.popen.assert_not_called()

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

    def test_unpaired_split_vpn_network_is_protected_without_blocking_direct_lan(self):
        self.settings(enabled=False)
        controller, guards = self.controller()
        with patch.object(core, "vpn_device", return_value="br-teavpn"):
            controller.reconcile()
        self.assertEqual(guards, [(True, False)])
        self.assertIn("tea_5", core.read_json(self.run / "status.json")["error"])
        rules = engine.nft_rules("br-teavpn", intercept=False)
        self.assertNotIn('iifname "br-lan"', rules)
        self.assertIn('iifname "br-teavpn" counter drop', rules)

    def test_explicit_vpn_off_allows_direct_access_on_dedicated_vpn_network(self):
        self.settings(enabled=False, allow_vpn_direct=True)
        controller, guards = self.controller()
        with patch.object(core, "vpn_device", return_value="br-teavpn"):
            controller.reconcile()
        self.assertEqual(guards, [(False, False)])

    def test_migration_replaces_existing_all_lan_firewall_even_when_mode_is_unchanged(self):
        controller = engine.Engine()
        self.command.side_effect = lambda args, **kwargs: subprocess.CompletedProcess(args, 0, "", "")
        with patch.object(engine, "firewall") as firewall:
            controller.protect(True, False)
            with patch.object(core, "vpn_device", return_value="br-teavpn"):
                controller.protect(True, False)
        self.assertEqual(firewall.call_count, 2)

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
        self.assertEqual(self.cloud.call_args_list[-1].args[0].split('&')[0], "/config?country=NL")
        self.assertIn('fakedns-vless-domain-v1', self.cloud.call_args_list[-1].args[0])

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
        self.assertEqual(self.cloud.call_args_list[-1].args[0].split('&')[0], "/config?country=DE")
        self.assertEqual(core.read_json(self.run / "cloud.json")["config_country"], "DE")

    def test_route_outage_preserves_country_and_lease_without_switching(self):
        for countries in ([], [{"code": "DE", "name": "Германия"}]):
            with self.subTest(countries=countries):
                original = self.settings(country="NL")
                lease = self.lease(seconds=-1)
                core.write_json(self.config / "device.json", {"access_token": "unit-test-token"})
                core.write_json(self.run / "cloud.json", {})
                self.cloud.reset_mock()
                self.cloud.side_effect = None
                self.cloud.return_value = {"countries": countries, "subscription": {"status": "active"}}
                self.assertIn("временно недоступна", engine.poll_cloud())
                self.assertEqual(core.read_json(self.config / "settings.json"), original)
                self.assertEqual(core.read_json(self.run / "lease.json"), lease)
                self.cloud.assert_called_once_with("/state", token="unit-test-token")
                self.assertEqual(core.read_json(self.run / "cloud.json")["refresh_at"], self.now + 30)
                controller, guards = self.controller()
                controller.reconcile()
                self.assertFalse(core.read_json(self.run / "status.json")["connected"])
                self.popen.assert_not_called()

    def test_selected_route_recovers_after_empty_catalog(self):
        core.write_json(self.config / "device.json", {"access_token": "unit-test-token"})
        self.cloud.side_effect = [
            {"countries": [], "subscription": {"status": "active"}},
            {"countries": [{"code": "NL", "name": "Нидерланды"}], "subscription": {"status": "active"}},
            self.lease(),
        ]
        self.assertIn("временно недоступна", engine.poll_cloud())
        with patch.object(core, "xray_config", return_value={}):
            self.assertIsNone(engine.poll_cloud())
        self.assertEqual(core.settings()["country"], "NL")
        self.assertEqual(self.cloud.call_args_list[-1].args[0].split('&')[0], "/config?country=NL")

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

    def test_reconfiguration_stops_old_xray_under_guard_before_validation_allocates_another_runtime(self):
        self.lease()
        controller, guards = self.controller()
        controller.firewall_mode = (True, True)
        controller.fingerprint = "previous-config"
        controller.process = previous = self.process()
        events = []
        previous.terminate.side_effect = lambda: events.append("old-terminate")
        previous.wait.side_effect = lambda **kwargs: events.append("old-reaped")
        def command(args, **kwargs):
            if args[:3] == ["xray", "run", "-test"]:
                self.assertIsNone(controller.process)
                self.assertIsNone(controller.fingerprint)
                self.assertEqual(guards[-1], (True, False))
                events.append("validate")
            return subprocess.CompletedProcess(args, 0, "204" if args[0] == "curl" else "", "")
        def start(*args, **kwargs):
            events.append("start")
            return self.process()
        self.command.side_effect = command
        self.popen.side_effect = start
        with patch.object(core, "xray_config", return_value={"new-config": True}):
            controller.reconcile()
        self.assertEqual(events, ["old-terminate", "old-reaped", "validate", "start"])
        self.assertEqual(guards[-1], (True, True))

    def test_failed_validation_keeps_guard_and_retries_without_old_process_or_stale_fingerprint(self):
        self.lease()
        controller, guards = self.controller()
        controller.firewall_mode = (True, True)
        controller.fingerprint = "previous-config"
        controller.process = previous = self.process()
        self.command.side_effect = core.Error("Synthetic validation failure", 503)
        with patch.object(core, "xray_config", return_value={"new-config": True}):
            with self.assertRaises(core.Error):
                controller.reconcile()
            previous.terminate.assert_called_once()
            previous.wait.assert_called_once_with(timeout=3)
            self.assertIsNone(controller.process)
            self.assertIsNone(controller.fingerprint)
            self.assertEqual(guards[-1], (True, False))
            self.assertEqual(controller.retry_at, self.now + 5)
            self.command.reset_mock()
            controller.reconcile()
            self.command.assert_not_called()
            self.popen.assert_not_called()
            self.command.side_effect = lambda args, **kwargs: subprocess.CompletedProcess(args, 0, "204" if args[0] == "curl" else "", "")
            self.popen.side_effect = None
            self.popen.return_value = self.process()
            with patch.object(engine.time, "time", return_value=self.now + 6):
                controller.reconcile()
        self.popen.assert_called_once()
        self.assertEqual(guards[-1], (True, True))

    def test_failed_guard_prevents_stopping_old_xray_or_starting_validator(self):
        self.lease()
        controller = engine.Engine()
        controller.firewall_mode = (True, True)
        controller.fingerprint = "previous-config"
        controller.process = previous = self.process()
        with (patch.object(core, "xray_config", return_value={"new-config": True}),
              patch.object(controller, "protect", side_effect=core.Error("Synthetic guard failure", 503))):
            with self.assertRaises(core.Error):
                controller.reconcile()
        previous.terminate.assert_not_called()
        self.command.assert_not_called()
        self.popen.assert_not_called()

    def test_procd_supplies_soft_go_budget_to_the_supervised_engine(self):
        service = LIB.parents[2] / "etc/init.d/teavpn"
        # Execute the actual service function, with shell stubs for all writes
        # and procd calls. No router service or host configuration is touched.
        stubs = '''
mkdir() { :; }
chmod() { :; }
procd_open_instance() { :; }
procd_set_param() { printf '%s\\n' "$*"; }
procd_close_instance() { :; }
start_service
'''
        with patch.object(subprocess, "Popen", HOST_POPEN):
            result = subprocess.run(["/bin/sh"], input=service.read_text() + stubs, text=True,
                                    capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertIn("command /usr/bin/ucode -S /usr/lib/teavpn/controller.uc", lines)
        self.assertIn("env GOMEMLIMIT=64MiB GOGC=50", lines)

    def test_xray_runtime_keeps_the_daemon_budget_and_unrelated_environment(self):
        self.lease()
        controller, _ = self.controller()
        self.command.side_effect = lambda args, **kwargs: subprocess.CompletedProcess(args, 0, "204" if args[0] == "curl" else "", "")
        self.popen.side_effect = None
        self.popen.return_value = self.process()
        inherited = {"GOMEMLIMIT": "64MiB", "GOGC": "50", "TEAVPN_TEST_ENV": "synthetic-preserved"}
        with patch.dict(engine.os.environ, inherited), patch.object(core, "xray_config", return_value={"synthetic": True}):
            controller.reconcile()
            self.assertTrue(all(engine.os.environ[key] == value for key, value in inherited.items()))
        environment = self.popen.call_args.kwargs["env"]
        self.assertTrue(all(environment[key] == value for key, value in inherited.items()))
        self.assertEqual(environment["XRAY_LOCATION_ASSET"], "/usr/share/xray")
        validator = next(call for call in self.command.call_args_list if call.args[0][:3] == ["xray", "run", "-test"])
        self.assertNotIn("env", validator.kwargs, "Validator must retain subprocess' inherited daemon environment")


if __name__ == "__main__":
    unittest.main()
