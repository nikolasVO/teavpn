"""Run without router/network: python3 -m unittest discover -s routers/firmware/tests."""
import copy
from datetime import datetime, timedelta, timezone
import importlib
import json
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

RUNTIME = Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"
sys.path.insert(0, str(RUNTIME))
core = importlib.import_module("core")


def lease(**changes):
    value = {
        "version": 1, "country": "NL",
        "valid_until": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
        "outbound": {"tag": "server-tag", "protocol": "vless",
                     "settings": {"vnext": [{"address": "vpn.example.com", "port": 443,
                                              "users": [{"id": "11111111-1111-4111-8111-111111111111", "encryption": "none"}]}]},
                     "streamSettings": {"network": "xhttp", "security": "tls", "tlsSettings": {"serverName": "vpn.example.com"}}},
    }
    return {**value, **changes}


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config = Path(self.temp.name) / "etc"
        self.run = Path(self.temp.name) / "run"
        self.patches = [patch.object(core, "CONFIG", self.config), patch.object(core, "RUN", self.run)]
        for p in self.patches:
            p.start()
        core.write_json(self.config / "defaults.json", {"website_url": "https://vpntea.store", "api_url": "https://vpntea.store/api/router/v1"})

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def test_pairing_resume_exposes_only_public_device_identity(self):
        core.write_json(self.config / "device.json", {"access_token": "private-router-token", "id": "12345678-1234-4234-8234-123456789abc"})
        state = core.local_vpn_state()
        self.assertEqual(state["pairing"]["deviceId"], "12345678-1234-4234-8234-123456789abc")
        self.assertNotIn("private-router-token", json.dumps(state))
        core.write_json(self.config / "device.json", {"access_token": "private-router-token", "id": "not-a-public-device-id"})
        self.assertNotIn("deviceId", core.local_vpn_state()["pairing"])

    def test_observed_reserve_never_overwrites_preference_and_stale_receipts_expire(self):
        core.write_json(self.config / 'settings.json', {**core.DEFAULT_SETTINGS, 'enabled': True, 'country': 'DE'})
        remote = lease(country='DE', effective_country='NL',
                       route_observed_at=datetime.now(timezone.utc).isoformat())
        core.write_json(self.run / 'lease.json', remote)
        state = core.local_vpn_state()
        self.assertEqual(state['selectedCountry'], 'DE')
        self.assertEqual(state['effectiveCountry'], 'NL')
        self.assertTrue(state['failoverActive'])
        remote['route_observed_at'] = (datetime.now(timezone.utc) - timedelta(minutes=4)).isoformat()
        core.write_json(self.run / 'lease.json', remote)
        self.assertIsNone(core.local_vpn_state()['effectiveCountry'])
        remote['route_observed_at'] = datetime.now(timezone.utc).isoformat()
        remote['country'] = 'PL'
        core.write_json(self.run / 'lease.json', remote)
        self.assertIsNone(core.local_vpn_state()['effectiveCountry'])

    def test_domain_idna_and_suffix_rules(self):
        self.assertEqual(core.domain_name(" Пример.РФ. "), "xn--e1afmkfd.xn--p1ai")
        self.assertEqual(core.domain_name("WWW.Example.com"), "www.example.com")
        config = core.xray_config(lease(), ["example.com"])
        rule = next(r for r in config["routing"]["rules"] if "domain" in r)
        self.assertEqual(rule, {"type": "field", "domain": ["domain:example.com"], "outboundTag": "direct"})

    def test_nested_tls_keeps_destination_while_sniffed_names_can_select_rules(self):
        remote = lease()
        before = copy.deepcopy(remote)
        config = core.xray_config(remote, ["example.com"])
        transparent = next(i for i in config["inbounds"] if i["tag"] == "transparent")
        # Replacing a literal ingress IP with its certificate's SNI sends a
        # nested VPN to the website instead: the production regression gave
        # an HTTPS 404 rather than reaching the authenticated VPN listener.
        self.assertTrue(transparent["sniffing"]["routeOnly"])
        self.assertTrue(transparent["sniffing"]["enabled"])
        self.assertIn("tls", transparent["sniffing"]["destOverride"])
        self.assertTrue(any(r.get("domain") == ["domain:example.com"] for r in config["routing"]["rules"]))
        self.assertEqual(remote, before)

    def test_domain_rejects_paths_ips_wildcards_and_shell_syntax(self):
        for domain in (None, "", "https://a.com", "a.com/path", "a.com:443", "*.a.com", "127.0.0.1", "a..com",
                       "a.com\n;reboot", "$(reboot).com", "a.com?x=1", "localhost", "a." + "x" * 64):
            with self.subTest(domain=domain), self.assertRaises(core.Error):
                core.domain_name(domain)

    def test_atomic_private_settings(self):
        path = self.config / "device.json"
        core.write_json(path, {"access_token": "private"})
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
        self.assertEqual(core.read_json(path), {"access_token": "private"})
        self.assertFalse(list(path.parent.glob(".write-*")))

    def test_native_ubus_void_reply_is_valid_but_malformed_json_is_not(self):
        for output in ("", "\n", "{}\n"):
            with self.subTest(output=output), patch.object(core, "command", return_value=SimpleNamespace(returncode=0, stdout=output)):
                self.assertEqual(core.ubus("session", "destroy", {"ubus_rpc_session": "synthetic"}), {})
        with patch.object(core, "command", return_value=SimpleNamespace(returncode=0, stdout="invalid-json")):
            with self.assertRaises(core.Error):
                core.ubus("session", "destroy")

    def test_rejects_expired_and_unbounded_cloud_leases(self):
        for expiry in ("garbage", "2020-01-01T00:00:00Z", datetime.now(timezone.utc).isoformat(),
                       (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()):
            with self.subTest(expiry=expiry), self.assertRaises(core.Error):
                core.xray_config(lease(valid_until=expiry), [])

    def test_validates_proxy_shape_and_keeps_cloud_routing_out(self):
        remote = lease()
        original = copy.deepcopy(remote)
        remote.update(inbounds=[{"port": 22}], routing={"rules": [{"outboundTag": "direct"}]}, dns={"servers": ["localhost"]})
        config = core.xray_config(remote, [])
        self.assertEqual(config["outbounds"][0]["tag"], "proxy")
        self.assertEqual(config["dns"]["servers"], ["https://1.1.1.1/dns-query"])
        self.assertEqual(config["routing"]["rules"][-1]["outboundTag"], "proxy")
        self.assertEqual([i["port"] for i in config["inbounds"]], [12345, 10808])
        self.assertEqual(remote["outbound"], original["outbound"])

    def test_rejects_local_destinations_insecure_tls_and_invalid_uuid(self):
        paths = [
            ("settings", "vnext", 0, "address", "192.168.1.1"),
            ("settings", "vnext", 0, "address", "localhost"),
            ("settings", "vnext", 0, "port", 0),
            ("settings", "vnext", 0, "users", 0, "id", "not-a-uuid"),
            ("streamSettings", "security", "none"),
            ("streamSettings", "network", "ws"),
            ("streamSettings", "tlsSettings", "allowInsecure", True),
        ]
        for path in paths:
            with self.subTest(path=path), self.assertRaises(core.Error):
                value = lease()
                target = value["outbound"]
                for key in path[:-2]:
                    target = target[key]
                target[path[-2]] = path[-1]
                core.xray_config(value, [])

    def test_dns_and_probe_cannot_be_accidentally_bypassed(self):
        config = core.xray_config(lease(), ["gstatic.com", "cloudflare-dns.com"])
        rules = config["routing"]["rules"]
        self.assertEqual(rules[0]["port"], "53")
        self.assertEqual(rules[0]["outboundTag"], "dns-out")
        self.assertEqual(rules[1]["inboundTag"], ["dns-internal", "probe"])
        self.assertEqual(rules[1]["outboundTag"], "proxy")
        self.assertLess(rules.index(rules[1]), next(i for i, r in enumerate(rules) if r.get("outboundTag") == "direct"))

    def test_unpaired_unknown_never_fakes_unpaid_or_connection(self):
        state = core.local_vpn_state()
        self.assertEqual(state["subscription"]["status"], "unknown")
        self.assertFalse(state["connected"])
        self.assertFalse(state["pairing"]["paired"])

    def test_only_explicit_lifetime_and_annual_labels_are_mapped(self):
        for code, expected in (("max_forever", "lifetime"), ("max_12m", "annual"), ("max_term", "active")):
            core.write_json(self.run / "cloud.json", {"subscription": {"status": "active", "plan_code": code}})
            self.assertEqual(core.local_vpn_state()["subscription"]["status"], expected)
        core.write_json(self.run / "cloud.json", {"subscription": {"status": "active", "plan_code": "max_12m", "expires_at": "2020-01-01T00:00:00Z"}})
        self.assertEqual(core.local_vpn_state()["subscription"]["status"], "unpaid")

    def test_expired_access_preserves_its_label_and_pairing(self):
        core.write_json(self.config / "device.json", {"access_token": "synthetic-private-token"})
        core.write_json(self.run / "cloud.json", {"subscription": {"status": "active", "label": "Тестовый доступ",
                                                                 "expires_at": "2020-01-01T00:00:00Z"}})
        state = core.local_vpn_state()
        self.assertTrue(state["subscription"]["expired"])
        self.assertEqual(state["subscription"]["label"], "Тестовый доступ")
        self.assertTrue(state["pairing"]["paired"])

    def test_vpn_interface_is_read_before_rpcd_without_falling_back_to_lan(self):
        def command(args, **kwargs):
            value = "interface\n" if args[-1] == "network.teavpn" else "br-teavpn\n"
            return SimpleNamespace(returncode=0, stdout=value)
        with patch.object(core, "command", side_effect=command), patch.object(core, "lan_device") as lan:
            self.assertEqual(core.vpn_device(), "br-teavpn")
            lan.assert_not_called()
        with patch.object(core, "command", return_value=SimpleNamespace(returncode=1, stdout="")), patch.object(core, "lan_device", return_value="br-lan"):
            self.assertEqual(core.vpn_device(), "br-lan")

    def test_no_device_token_or_code_disclosed_to_ui(self):
        core.write_json(self.config / "device.json", {"access_token": "SECRET_ACCESS", "device_code": "SECRET_DEVICE",
                                                        "user_code": "1234-ABCD", "expires_at": core.time.time() + 60})
        serialized = json.dumps(core.local_vpn_state())
        self.assertNotIn("SECRET_ACCESS", serialized)
        self.assertNotIn("SECRET_DEVICE", serialized)
        self.assertIn("1234-ABCD", serialized)

    def test_old_health_cannot_show_connected(self):
        core.write_json(self.config / "settings.json", {"enabled": True})
        core.write_json(self.run / "status.json", {"connected": True, "checked_at": core.time.time() - 100})
        self.assertFalse(core.local_vpn_state()["connected"])


if __name__ == "__main__":
    unittest.main()
