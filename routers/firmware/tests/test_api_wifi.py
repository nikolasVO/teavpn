"""Wi-Fi mode changes at the CGI boundary; no host router commands execute."""
from contextlib import ExitStack
import copy
import importlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"))
api = importlib.import_module("api")
core = importlib.import_module("core")
devices = importlib.import_module("devices")


def configuration(mode="protected", *, stale_key=False):
    return {band: ("ap_" + band, {"device": "radio" + str(index), "ssid": "Owner " + band,
                                "encryption": "none" if mode == "open" else "sae-mixed",
                                **({"key": "Private-Fixture-Original-Key", "ieee80211w": "1"}
                                   if mode == "protected" or stale_key else {})})
            for index, band in enumerate(("2g", "5g"))}


class WifiApiTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack(); self.addCleanup(self.stack.close)
        self.wifi = configuration()
        self.stack.enter_context(patch.object(api, "wireless_config", side_effect=lambda: self.wifi))
        self.commands = self.stack.enter_context(patch.object(api, "command", side_effect=AssertionError("Router commands are forbidden")))
        self.applied = self.stack.enter_context(patch.object(api, "apply_uci"))

    def body(self, **changes):
        return {"ssid2g": "Owner 2 GHz", "ssid5g": "Owner 5 GHz", **changes}

    def changed(self):
        config, changes, reload_args = self.applied.call_args.args
        self.assertEqual(config, "wireless")
        self.assertEqual(reload_args, ["/sbin/wifi", "reload"])
        return dict(changes)

    def test_explicit_open_removes_both_wpa_keys_and_pmf_without_changing_admin_settings(self):
        api.update_wifi(self.body(security="open"))
        changes = self.changed()
        for band in ("2g", "5g"):
            self.assertEqual(changes["ap_" + band + ".encryption"], "none")
            self.assertIsNone(changes["ap_" + band + ".key"])
            self.assertIsNone(changes["ap_" + band + ".ieee80211w"])
        self.assertNotIn("password", json.dumps(changes).lower())
        self.commands.assert_not_called()

    def test_open_save_and_legacy_omitted_security_keep_network_open(self):
        self.wifi = configuration("open")
        for security in ({}, {"security": "open"}):
            with self.subTest(security=security):
                api.update_wifi(self.body(**security))
                changes = self.changed()
                self.assertEqual(changes["ap_2g.encryption"], "none")
                self.assertIsNone(changes["ap_2g.key"])

    def test_open_to_protected_requires_new_key_even_if_stale_key_remains(self):
        self.wifi = configuration("open", stale_key=True)
        with self.assertRaises(core.Error):
            api.update_wifi(self.body(security="protected"))
        self.applied.assert_not_called()
        api.update_wifi(self.body(security="protected", password="12345678"))
        changes = self.changed()
        for band in ("2g", "5g"):
            self.assertEqual(changes["ap_" + band + ".encryption"], "psk2+ccmp")
            self.assertEqual(changes["ap_" + band + ".key"], "12345678")
            self.assertEqual(changes["ap_" + band + ".ieee80211w"], "1")

    def test_protected_save_retains_existing_key_and_legacy_mode_without_exposing_it(self):
        api.update_wifi(self.body())
        changes = self.changed()
        self.assertEqual(changes["ap_2g.encryption"], "sae-mixed")
        self.assertEqual(changes["ap_2g.key"], self.wifi["2g"][1]["key"])
        api.update_wifi(self.body(security="protected"))
        self.assertEqual(self.changed()["ap_2g.encryption"], "psk2+ccmp")

    def test_mixed_band_modes_are_preserved_when_no_explicit_mode_is_selected(self):
        self.wifi["5g"] = configuration("open")["5g"]
        api.update_wifi(self.body())
        changes = self.changed()
        self.assertEqual(changes["ap_2g.encryption"], "sae-mixed")
        self.assertEqual(changes["ap_5g.encryption"], "none")
        self.assertIsNone(changes["ap_5g.key"])

    def test_short_or_ambiguous_mode_changes_never_reach_uci(self):
        payloads = [self.body(security="protected", password=value)
                    for value in ("1234567", "", " trailing", "trailing ", "bad\n12345678", "A" * 64)]
        payloads += [self.body(security=value) for value in (None, "none", "", True, [], {})]
        payloads += [self.body(security="open", password="12345678")]
        for payload in payloads:
            with self.subTest(payload=payload), self.assertRaises(core.Error): api.update_wifi(payload)
        self.applied.assert_not_called()
        self.commands.assert_not_called()

    def test_missing_second_band_or_invalid_ssid_blocks_entire_change(self):
        for payload in (self.body(ssid5g="bad\nname"), self.body(ssid2g="Я" * 17), self.body(ssid5g="bad\x85name")):
            with self.subTest(payload=payload), self.assertRaises(core.Error): api.update_wifi(payload)
        self.wifi.pop("5g")
        with self.assertRaises(core.Error): api.update_wifi(self.body(security="open"))
        self.applied.assert_not_called()

    def test_status_exposes_mode_and_key_presence_without_any_password(self):
        self.wifi["5g"] = configuration("open", stale_key=True)["5g"]
        self.commands.side_effect = None
        self.commands.return_value = SimpleNamespace(stdout="[]")
        with (patch.object(api, "ubus", return_value={}), patch.object(core, "lan_device", return_value="br-lan"),
              patch.object(core, "defaults", return_value={"model": "RD23", "version": "test"}),
              patch.object(devices, "collect_inventory", return_value=[]),
              patch.object(api.Path, "read_text", return_value="")):
            state = api.router_status()
        wifi = state["wifi"]
        self.assertEqual(wifi["security2g"], "protected")
        self.assertEqual(wifi["security5g"], "open")
        self.assertTrue(wifi["hasPassword2g"])
        self.assertFalse(wifi["hasPassword5g"])
        self.assertNotIn("Private-Fixture-Original-Key", json.dumps(state))
        self.assertNotIn("key", wifi)

    def split(self):
        self.wifi["Vpn5g"] = ("ap_vpn", {**configuration()["5g"][1], "network": "teavpn", "ssid": "teavpn_5"})
        return self.wifi

    def test_three_networks_have_independent_modes_and_keys(self):
        self.split()
        api.update_wifi(self.body(ssidVpn5g="Private VPN", securityVpn5g="protected", passwordVpn5g="Synthetic-VPN-key",
                                  security5g="open", security2g="protected", password2g="Synthetic-2g-key"))
        changes = self.changed()
        self.assertEqual(changes["ap_vpn.key"], "Synthetic-VPN-key")
        self.assertEqual(changes["ap_2g.key"], "Synthetic-2g-key")
        self.assertEqual(changes["ap_5g.encryption"], "none")
        self.assertIsNone(changes["ap_5g.key"])
        self.assertNotIn("ap_vpn.network", changes, "Editing Wi-Fi cannot change the fixed VPN role")

    def test_legacy_two_name_edit_preserves_the_separate_vpn_ssid(self):
        self.split()
        api.update_wifi(self.body())
        self.assertEqual(self.changed()["ap_vpn.ssid"], "teavpn_5")

    def test_indistinguishable_vpn_and_direct_names_never_reach_uci(self):
        self.split()
        for name in ("Owner 2 GHz", "Owner 5 GHz"):
            with self.subTest(name=name), self.assertRaises(core.Error):
                api.update_wifi(self.body(ssidVpn5g=name))
        self.applied.assert_not_called()

    def test_split_status_reports_vpn_clients_without_keys_and_distinguishes_wan_from_internet(self):
        self.split()
        self.commands.side_effect = None
        self.commands.return_value = SimpleNamespace(stdout='[{"dst":"192.168.33.100","lladdr":"02:00:00:00:00:01","state":["REACHABLE"]}]')
        wan = {"up": True, "proto": "pppoe", "ipv4-address": [{"address": "192.0.2.9"}], "dns-server": ["192.0.2.1"],
               "route": [{"target": "0.0.0.0", "mask": 0, "nexthop": "192.0.2.1"}]}
        with (patch.object(api, "ubus", return_value=wan), patch.object(core, "lan_device", return_value="br-lan"),
              patch.object(core, "vpn_device", return_value="br-teavpn"),
              patch.object(core, "defaults", return_value={"model": "RD23", "version": "test"}),
              patch.object(devices, "command", return_value=self.commands.return_value),
              patch.object(devices, "association_records", return_value=[]),
              patch.object(devices, "policies", return_value={}),
              patch.object(api.Path, "read_text", return_value="")):
            state = api.router_status()
        self.assertTrue(state["wifi"]["splitConfigured"])
        self.assertEqual(state["wifi"]["ssidVpn5g"], "teavpn_5")
        self.assertTrue(state["wifi"]["hasPasswordVpn5g"])
        self.assertNotIn("Private-Fixture-Original-Key", json.dumps(state))
        self.assertTrue(state["router"]["online"])
        self.assertFalse(state["router"]["internetVerified"])
        self.assertEqual(state["router"]["wanGateway"], "192.0.2.1")
        self.assertEqual(state["router"]["wanDns"], ["192.0.2.1"])
        self.assertTrue(any(device["connection"] == "Wi-Fi · VPN" for device in state["devices"]))


if __name__ == "__main__": unittest.main()
