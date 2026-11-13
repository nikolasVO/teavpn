"""Host-only CGI security checks; no real passwords, router commands or network."""
import contextlib
import importlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

RUNTIME = Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"
sys.path.insert(0, str(RUNTIME))
core = importlib.import_module("core")
api = importlib.import_module("api")
engine = importlib.import_module("engine")


class ApiSecurityTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        directory = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.config, self.run = directory / "etc", directory / "run"
        for module in (core, api, engine):
            self.stack.enter_context(patch.multiple(module, CONFIG=self.config, RUN=self.run))
        self.commands = self.stack.enter_context(patch.object(api, "command", side_effect=AssertionError("Unexpected router command")))
        self.stack.enter_context(patch.object(core, "command", side_effect=AssertionError("Unexpected core command")))
        self.bus = self.stack.enter_context(patch.object(api, "ubus", side_effect=AssertionError("Unexpected ubus call")))
        self.cloud = self.stack.enter_context(patch.object(core, "cloud", side_effect=AssertionError("Unexpected cloud call")))
        self.guard = self.stack.enter_context(patch.object(engine, "firewall", side_effect=AssertionError("Unexpected firewall update")))
        self.stack.enter_context(patch.object(core, "vpn_device", return_value="br-lan"))
        self.stack.enter_context(patch.object(core, "lan_device", return_value="br-lan"))
        core.write_json(self.config / "defaults.json", {
            "website_url": "https://vpntea.store", "model": "Xiaomi AX3000T RD23", "version": "test",
        })
        self.sid = "ab" * 16
        self.environment = {
            "REQUEST_METHOD": "POST", "PATH_INFO": "/vpn", "HTTP_HOST": "192.168.1.1",
            "REMOTE_ADDR": "192.168.1.7", "HTTP_ORIGIN": "http://192.168.1.1",
            "HTTP_COOKIE": "teavpn_session=" + self.sid, "HTTP_X_CSRF_TOKEN": api.csrf(self.sid),
        }

    def test_origin_checks_reject_rebinding_cross_site_and_public_clients(self):
        for changes in (
            {"HTTP_HOST": "evil.example"}, {"HTTP_ORIGIN": "https://evil.example"},
            {"HTTP_SEC_FETCH_SITE": "cross-site"}, {"REMOTE_ADDR": "8.8.8.8"},
            {"HTTP_HOST": "router.lan@evil.example"}, {"HTTP_HOST": "192.168.1.1/path"},
        ):
            with self.subTest(changes=changes), self.assertRaises(core.Error) as exc:
                api.handle({**self.environment, **changes}, {"enabled": False})
            self.assertEqual(exc.exception.status, 403)
        self.commands.assert_not_called()
        self.bus.assert_not_called()

    def test_shared_bypass_add_remove_preserves_other_settings_and_limit(self):
        values = {"enabled": False, "country": "DE", "bypass_domains": []}
        core.write_json(self.config / "settings.json", values)
        with patch.object(api, "authenticated", return_value=True):
            added, _ = api.handle({**self.environment, "PATH_INFO": "/bypass"}, {"domain": "ПРИМЕР.рф"})
            self.assertEqual(added["bypassDomains"], ["xn--e1afmkfd.xn--p1ai"])
            api.update_bypass("bypass_add", {"domain": "xn--e1afmkfd.xn--p1ai"})
            removed, _ = api.handle({**self.environment, "PATH_INFO": "/bypass", "REQUEST_METHOD": "DELETE"}, {"domain": "пример.рф"})
        self.assertEqual(removed["bypassDomains"], [])
        self.assertEqual(core.settings()["country"], "DE")
        full = {**values, "bypass_domains": ["site" + str(index) + ".example.org" for index in range(100)]}
        core.write_json(self.config / "settings.json", full)
        with self.assertRaises(core.Error):
            api.update_bypass("bypass_add", {"domain": "new.example.org"})
        self.assertEqual(core.settings(), {**core.DEFAULT_SETTINGS, **full})

    def test_origin_checks_allow_same_origin_private_ipv4_ipv6_and_known_router_name(self):
        for host, address in (("192.168.1.1", "192.168.1.7"), ("[fd00::1]", "fd00::2"), ("miwifi.com", "192.168.31.5")):
            with self.subTest(host=host):
                api.origin_check({"HTTP_HOST": host, "REMOTE_ADDR": address, "HTTP_ORIGIN": "http://" + host})

    def test_cgi_status_line_includes_reason_required_by_real_uhttpd(self):
        output = io.StringIO()
        with patch.object(api, "handle", side_effect=core.Error("Synthetic unauthorized", 401)), \
                patch.object(api.sys, "stdin", io.StringIO("")), patch.object(api.sys, "stdout", output), \
                patch.dict(api.os.environ, {"CONTENT_LENGTH": "0"}):
            api.main()
        self.assertTrue(output.getvalue().startswith("Status: 401 Unauthorized\r\n"))
        self.assertEqual(json.loads(output.getvalue().split("\r\n\r\n", 1)[1])["error"]["message"], "Synthetic unauthorized")

    def test_csrf_is_bound_to_session_and_required_before_mutation(self):
        self.assertNotEqual(api.csrf(self.sid), api.csrf("cd" * 16))
        for value in ("", "bad", api.csrf("cd" * 16)):
            with self.subTest(token=value), self.assertRaises(core.Error) as exc:
                api.handle({**self.environment, "HTTP_X_CSRF_TOKEN": value}, {"enabled": False})
            self.assertEqual(exc.exception.status, 403)
        self.bus.assert_not_called()
        self.assertFalse((self.config / "settings.json").exists())

    def test_session_must_be_native_rpcd_root_identity(self):
        for response in ({}, {"ubus_rpc_session": self.sid, "data": {"username": "guest"}},
                         {"ubus_rpc_session": "cd" * 16, "data": {"username": "root"}}):
            with self.subTest(response=response):
                self.bus.side_effect = None
                self.bus.return_value = response
                with self.assertRaises(core.Error) as exc:
                    api.handle(self.environment, {"enabled": False})
                self.assertEqual(exc.exception.status, 401)
        self.bus.return_value = {"ubus_rpc_session": self.sid, "data": {"username": "root"}}
        self.assertTrue(api.authenticated(self.sid))
        self.bus.assert_called_with("session", "list", {"ubus_rpc_session": self.sid}, check=False)

    def test_json_csrf_works_with_uhttpd_fixed_header_whitelist(self):
        environment = {key: value for key, value in self.environment.items() if key != "HTTP_X_CSRF_TOKEN"}
        self.guard.side_effect = None
        with patch.object(api, "authenticated", return_value=True):
            response, _ = api.handle(environment, {"enabled": False, "_csrf": api.csrf(self.sid)})
        self.assertFalse(response["enabled"])
        self.guard.assert_called_once_with(False)
        for token in (None, "invalid", [], {}, 123):
            with self.subTest(token=token), self.assertRaises(core.Error) as exc:
                api.handle(environment, {"enabled": False, "_csrf": token})
            self.assertEqual(exc.exception.status, 403)

    def test_successful_login_rotates_session_without_persisting_password(self):
        password, new_sid = "synthetic-password-never-real", "cd" * 16
        self.bus.side_effect = None
        self.bus.return_value = {"ubus_rpc_session": new_sid}
        with patch.object(api, "setup_required", return_value=False):
            response, sid = api.handle({**self.environment, "PATH_INFO": "/login"}, {"password": password})
        self.assertEqual(sid, new_sid)
        self.assertEqual(response["csrfToken"], api.csrf(new_sid))
        self.assertNotEqual(response["csrfToken"], self.environment["HTTP_X_CSRF_TOKEN"])
        self.bus.assert_called_once_with("session", "login", {"username": "root", "password": password, "timeout": 1800}, check=False)
        self.assertNotIn(password, json.dumps(response))
        for filename in self.run.glob("*.json"):
            self.assertNotIn(password, filename.read_text())

    def test_login_throttling_stops_password_checks(self):
        for _ in range(10):
            api.rate_limit(self.environment)
        with self.assertRaises(core.Error) as exc:
            api.rate_limit(self.environment)
        self.assertEqual(exc.exception.status, 429)
        self.bus.assert_not_called()

    def test_logout_rotates_anonymous_csrf_so_login_works_without_reloading(self):
        self.bus.side_effect = None
        self.bus.return_value = {}
        with patch.object(api, "authenticated", return_value=True):
            response, sid = api.handle({**self.environment, "PATH_INFO": "/logout"}, {})
        self.assertFalse(response["authenticated"])
        self.assertNotEqual(sid, self.sid)
        self.assertEqual(response["csrfToken"], api.csrf(sid))
        self.bus.assert_called_once_with("session", "destroy", {"ubus_rpc_session": self.sid})
        logged_out_env = {**self.environment, "PATH_INFO": "/login", "HTTP_COOKIE": "teavpn_session=" + sid,
                          "HTTP_X_CSRF_TOKEN": response["csrfToken"]}
        self.bus.return_value = {"ubus_rpc_session": "ef" * 16}
        with patch.object(api, "setup_required", return_value=False):
            login, new_sid = api.handle(logged_out_env, {"password": "synthetic-password"})
        self.assertTrue(login["authenticated"])
        self.assertEqual(new_sid, "ef" * 16)

    def test_enabling_vpn_requires_a_real_paired_paid_state(self):
        for state in ({"pairing": {"paired": False}, "subscription": {"status": "annual"}},
                      {"pairing": {"paired": True}, "subscription": {"status": "unpaid"}},
                      {"pairing": {"paired": True}, "subscription": {"status": "unknown"}}):
            with self.subTest(state=state), patch.object(api, "authenticated", return_value=True), patch.object(core, "local_vpn_state", return_value=state):
                with self.assertRaises(core.Error) as exc:
                    api.handle(self.environment, {"enabled": True})
                self.assertEqual(exc.exception.status, 403)
        self.guard.assert_not_called()
        self.assertFalse((self.config / "settings.json").exists())

    def test_enable_installs_blocking_guard_before_enabled_setting_is_persisted(self):
        core.write_json(self.config / "settings.json", {"enabled": False, "country": "NL"})
        state = {"pairing": {"paired": True}, "subscription": {"status": "annual"}, "countries": [{"id": "NL"}]}

        def guard(enabled, intercept):
            self.assertTrue(enabled)
            self.assertFalse(intercept)
            self.assertFalse(core.settings()["enabled"], "Guard must precede desired enabled state")

        self.guard.side_effect = guard
        with patch.object(api, "authenticated", return_value=True), patch.object(core, "local_vpn_state", return_value=state):
            api.handle(self.environment, {"enabled": True})
        self.guard.assert_called_once_with(True, intercept=False)
        self.assertTrue(core.settings()["enabled"])

    def test_guard_failure_cannot_leave_desired_enabled_state(self):
        core.write_json(self.config / "settings.json", {"enabled": False, "country": "NL"})
        state = {"pairing": {"paired": True}, "subscription": {"status": "annual"}}
        self.guard.side_effect = core.Error("Synthetic firewall failure", 503)
        with patch.object(api, "authenticated", return_value=True), patch.object(core, "local_vpn_state", return_value=state):
            with self.assertRaises(core.Error):
                api.handle(self.environment, {"enabled": True})
        self.assertFalse(core.settings()["enabled"])

    def test_vpn_off_restores_direct_routing_without_a_running_supervisor_after_persisting_false(self):
        self.prepare_paired_router()

        def clear_guard(enabled, intercept=False):
            self.assertFalse(enabled)
            self.assertFalse(core.settings()["enabled"], "Persist desired off state before removing protection")
            self.assertEqual(core.read_json(self.config / "device.json")["access_token"], "synthetic-private-router-token")

        self.guard.side_effect = clear_guard
        with patch.object(api, "authenticated", return_value=True), patch.object(engine, "Engine", side_effect=AssertionError("No supervisor may be started by the API")):
            state, _ = api.handle(self.environment, {"enabled": False})
        self.guard.assert_called_once_with(False)
        self.assertFalse(state["enabled"])
        self.assertFalse(state["connected"])
        self.cloud.assert_not_called()

    def test_repeated_explicit_vpn_off_can_retry_after_a_failed_guard_removal(self):
        core.write_json(self.config / "settings.json", {"enabled": True, "country": "NL"})
        self.guard.side_effect = [core.Error("Synthetic guard removal failure", 503), None]
        with patch.object(api, "authenticated", return_value=True):
            with self.assertRaises(core.Error):
                api.handle(self.environment, {"enabled": False})
            self.assertFalse(core.settings()["enabled"])
            state, _ = api.handle(self.environment, {"enabled": False})
        self.assertEqual(self.guard.call_count, 2)
        self.assertTrue(all(call.args == (False,) for call in self.guard.call_args_list))
        self.assertFalse(state["enabled"])

    def test_bad_wifi_and_wan_values_never_reach_commands(self):
        with patch.object(api, "wireless_config", return_value={}):
            for payload in ({"ssid2g": "a\nreboot", "ssid5g": "safe"}, {"ssid2g": "safe", "ssid5g": "safe", "password": "x\n12345678"}):
                with self.subTest(payload=payload), self.assertRaises(core.Error):
                    api.update_wifi(payload)
        for payload in ({"mode": "dhcp;reboot"}, {"mode": "pppoe", "username": "test", "password": "x\nreboot"}):
            with self.subTest(payload=payload), self.assertRaises(core.Error):
                api.update_wan(payload)
        self.commands.assert_not_called()

    def test_wan_configuration_rechecks_dhcp_only_after_network_reload_succeeds(self):
        events = []
        def applied(config, changes, reload_args):
            self.assertEqual(config, "network")
            self.assertEqual(reload_args, ["ubus", "call", "network", "reload"])
            self.assertEqual(dict(changes)["wan.proto"], "pppoe")
            self.assertTrue(all(key.startswith("wan.") for key, value in changes))
            events.append("network-reloaded")
        with (patch.object(api, "apply_uci", side_effect=applied),
              patch("networking.recheck_dhcp", side_effect=lambda: events.append("dhcp-reprobed"))):
            result = api.update_wan({"mode": "pppoe", "username": "Synthetic-provider", "password": "Synthetic-password"})
        self.assertEqual(result, {"ok": True})
        self.assertEqual(events, ["network-reloaded", "dhcp-reprobed"])

    def test_failed_wan_change_does_not_recheck_dhcp_or_override_conflict_protection(self):
        with (patch.object(api, "apply_uci", side_effect=core.Error("Synthetic reload failure", 503)),
              patch("networking.recheck_dhcp") as recheck):
            with self.assertRaises(core.Error):
                api.update_wan({"mode": "dhcp"})
        recheck.assert_not_called()

    def test_pairing_rejects_an_external_verification_website(self):
        self.cloud.side_effect = None
        self.cloud.return_value = {
            "device_code": "private-code", "user_code": "1234-ABCD", "expires_in": 600,
            "verification_uri": "https://vpntea.store.evil.example/router/activate",
            "verification_uri_complete": "https://evil.example/?code=1234-ABCD",
        }
        with self.assertRaises(core.Error) as exc:
            api.start_pairing()
        self.assertEqual(exc.exception.status, 503)
        self.assertFalse((self.config / "device.json").exists())


    def prepare_paired_router(self):
        core.write_json(self.config / "settings.json", {"enabled": True, "country": "NL", "bypass_domains": []})
        core.write_json(self.config / "device.json", {"access_token": "synthetic-private-router-token", "id": "router-one"})
        for filename in ("cloud.json", "lease.json", "status.json", "pair-poll.json"):
            core.write_json(self.run / filename, {"synthetic_cached_state": True})

    def test_unpair_waits_for_remote_revoke_before_erasing_private_credentials(self):
        self.prepare_paired_router()

        def acknowledged_revoke(path, token, method):
            self.assertEqual((path, token, method), ("/device", "synthetic-private-router-token", "DELETE"))
            self.assertEqual(core.read_json(self.config / "device.json")["access_token"], token)
            self.assertTrue(core.settings()["enabled"], "Do not report unpaired before cloud acknowledges release")
            return {"status": "revoked", "device_id": "router-one"}

        self.cloud.side_effect = acknowledged_revoke

        def clear_guard(enabled, intercept=False):
            self.assertFalse(enabled)
            self.assertFalse(core.settings()["enabled"])
            self.assertEqual(core.read_json(self.config / "device.json"), {})
            self.cloud.assert_called_once()

        self.guard.side_effect = clear_guard
        with patch.object(api, "authenticated", return_value=True):
            state, _ = api.handle({**self.environment, "PATH_INFO": "/unpair"}, {})
        self.cloud.assert_called_once_with("/device", token="synthetic-private-router-token", method="DELETE")
        self.assertEqual(core.read_json(self.config / "device.json"), {})
        self.assertFalse(state["enabled"])
        self.assertFalse(state["pairing"]["paired"])
        self.assertIsNone(state["selectedCountry"])
        self.guard.assert_called_once_with(False, intercept=False)
        for filename in ("cloud.json", "lease.json", "status.json", "pair-poll.json"):
            self.assertFalse((self.run / filename).exists())

    def test_unpair_offline_error_preserves_credentials_and_state_for_retry(self):
        self.prepare_paired_router()
        self.cloud.side_effect = core.Error("Synthetic offline failure", 503)
        before_device = (self.config / "device.json").read_bytes()
        before_settings = (self.config / "settings.json").read_bytes()
        with patch.object(api, "authenticated", return_value=True), self.assertRaises(core.Error) as exc:
            api.handle({**self.environment, "PATH_INFO": "/unpair"}, {})
        self.assertEqual(exc.exception.status, 503)
        self.assertEqual((self.config / "device.json").read_bytes(), before_device)
        self.assertEqual((self.config / "settings.json").read_bytes(), before_settings)
        self.guard.assert_not_called()
        for filename in ("cloud.json", "lease.json", "status.json", "pair-poll.json"):
            self.assertTrue((self.run / filename).exists())

    def test_unpair_already_revoked_credential_allows_local_cleanup(self):
        self.prepare_paired_router()
        self.cloud.side_effect = core.Error("Device token already revoked", 401)
        self.guard.side_effect = None
        with patch.object(api, "authenticated", return_value=True):
            state, _ = api.handle({**self.environment, "PATH_INFO": "/unpair"}, {})
        self.cloud.assert_called_once_with("/device", token="synthetic-private-router-token", method="DELETE")
        self.assertEqual(core.read_json(self.config / "device.json"), {})
        self.assertFalse(state["enabled"])
        self.assertFalse(state["pairing"]["paired"])
        self.assertIsNone(state["selectedCountry"])
        self.assertFalse((self.run / "lease.json").exists())
        self.guard.assert_called_once_with(False, intercept=False)

    def test_unpair_on_split_network_retains_protection_only_for_vpn_ssid(self):
        self.prepare_paired_router()
        self.cloud.side_effect = None
        self.guard.side_effect = None
        with patch.object(api, "authenticated", return_value=True), patch.object(core, "vpn_device", return_value="br-teavpn"):
            api.handle({**self.environment, "PATH_INFO": "/unpair"}, {})
        self.assertFalse(core.settings()["allow_vpn_direct"])
        self.guard.assert_called_once_with(True, intercept=False)

    def test_explicit_off_is_the_only_disabled_state_allowing_direct_vpn_network(self):
        self.guard.side_effect = None
        self.assertFalse(core.local_vpn_state()["directAllowed"])
        state = api.update_vpn({"enabled": False})
        self.assertTrue(state["directAllowed"])
        self.assertTrue(core.settings()["allow_vpn_direct"])

    def test_installer_can_stop_vpn_without_allowing_an_unpaired_vpn_network_direct_access(self):
        self.guard.side_effect = None
        with patch.object(core, "vpn_device", return_value="br-teavpn"):
            state = api.update_vpn({"enabled": False, "allowDirect": False})
        self.assertFalse(state["directAllowed"])
        self.guard.assert_called_once_with(True, intercept=False)

    def test_invalid_allow_direct_intent_cannot_reach_settings_or_firewall(self):
        for payload in ({"enabled": False, "allowDirect": "false"}, {"enabled": True, "allowDirect": True}, {"allowDirect": False}):
            with self.subTest(payload=payload), self.assertRaises(core.Error):
                api.update_vpn(payload)
        self.guard.assert_not_called()
        self.assertFalse((self.config / "settings.json").exists())

    def test_split_migration_requires_authenticated_root_and_csrf(self):
        with patch("networking.ensure_split_networks", return_value={"ok": True, "splitConfigured": True}) as ensure:
            with patch.object(api, "authenticated", return_value=False), self.assertRaises(core.Error):
                api.handle({**self.environment, "PATH_INFO": "/wifi/ensure"}, {})
            ensure.assert_not_called()
            with patch.object(api, "authenticated", return_value=True):
                state, _ = api.handle({**self.environment, "PATH_INFO": "/wifi/ensure"}, {})
            self.assertTrue(state["splitConfigured"])
            ensure.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
