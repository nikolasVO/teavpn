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
              patch.object(api.Path, "read_text", return_value="")):
            state = api.router_status()
        wifi = state["wifi"]
        self.assertEqual(wifi["security2g"], "protected")
        self.assertEqual(wifi["security5g"], "open")
        self.assertTrue(wifi["hasPassword2g"])
        self.assertFalse(wifi["hasPassword5g"])
        self.assertNotIn("Private-Fixture-Original-Key", json.dumps(state))
        self.assertNotIn("key", wifi)


if __name__ == "__main__": unittest.main()
