"""Device policy validation, inventory and atomic kernel rule regressions."""
import contextlib
import importlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"))
core = importlib.import_module("core")
devices = importlib.import_module("devices")

MAC = "02:ab:22:33:44:55"
OTHER = "04:11:22:33:44:55"
NATIVE_DENIED = "06:11:22:33:44:55"


class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.folder = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stack.enter_context(patch.multiple(core, CONFIG=self.folder / "etc", RUN=self.folder / "run"))
        self.command = self.stack.enter_context(patch.object(devices, "command", side_effect=AssertionError("Unexpected router command")))
        self.stack.enter_context(patch.object(core, "command", side_effect=AssertionError("Unexpected system command")))
        self.stack.enter_context(patch.object(core, "ubus", side_effect=AssertionError("Unexpected ubus command")))

    def test_name_roundtrip_unicode_and_private_atomic_persistence(self):
        value = devices.validate_update(MAC.upper(), {"name": "  Телефон мамы  "})
        devices.save_policies({MAC.upper(): value})
        self.assertEqual(devices.policies(), {MAC: {"name": "Телефон мамы", "internetBlocked": False, "allowedWifi": list(devices.ROLES)}})
        self.assertEqual(os.stat(devices.policy_path()).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(devices.policy_path().parent).st_mode & 0o777, 0o700)

    def test_invalid_addresses_cannot_become_firewall_syntax(self):
        for value in ("ff:ff:ff:ff:ff:ff", "01:11:22:33:44:55", "00:00:00:00:00:00", "02:11:22:33:44", MAC + "; drop", 123, None):
            with self.subTest(value=value), self.assertRaises(core.Error):
                devices.validate_update(value, {"name": "Phone"})

    def test_invalid_update_is_rejected_before_writes(self):
        for value in ({}, [], {"name": "a" * 65}, {"name": "bad\nname"}, {"name": "bad\u202ename"},
                      {"internetBlocked": 1}, {"internetBlocked": "false"}, {"allowedWifi": "5g"},
                      {"allowedWifi": ["5g", "5g"]}, {"allowedWifi": ["6g"]}, {"allowedWifi": [True]}, {"unexpected": True}):
            with self.subTest(value=value), self.assertRaises(core.Error):
                devices.validate_update(MAC, value)
        self.assertFalse(devices.policy_path().exists())

    def test_partial_updates_retain_unmodified_settings_and_allow_empty_network_selection(self):
        previous = devices.validate_update(MAC, {"name": "TV", "internetBlocked": True, "allowedWifi": ["5g"]})
        value = devices.validate_update(MAC, {"allowedWifi": []}, previous)
        self.assertEqual(value, {"name": "TV", "internetBlocked": True, "allowedWifi": []})
        self.assertEqual(previous["allowedWifi"], ["5g"])

    def test_corrupt_storage_fails_closed_and_duplicate_normalized_mac_is_rejected(self):
        core.write_json(devices.policy_path(), {"version": 1, "devices": {MAC: {"name": "X"}}})
        with self.assertRaises(core.Error) as caught:
            devices.policies()
        self.assertEqual(caught.exception.status, 503)
        with self.assertRaises(core.Error):
            devices.save_policies({MAC: {"name": "One"}, MAC.upper(): {"name": "Two"}})

    def test_device_limit_prevents_unbounded_config_growth(self):
        values = {"02:00:00:00:%02x:%02x" % (index // 256, index % 256): {"name": "X"} for index in range(257)}
        with self.assertRaises(core.Error):
            devices.save_policies(values)
        self.assertFalse(devices.policy_path().exists())

    def test_inventory_deduplicates_macs_prefers_ipv4_and_retains_offline_policies(self):
        configured = {MAC: devices.validate_update(MAC, {"name": "Мой Mac", "internetBlocked": True}),
                      OTHER: devices.validate_update(OTHER, {"name": "Телевизор", "allowedWifi": []})}
        rows = devices.merge_inventory([
            {"mac": MAC.upper(), "ip": "fe80::1", "name": "Device", "online": False},
            {"mac": MAC, "ip": "192.168.33.122", "name": "MacBook", "online": True},
            {"mac": MAC, "wifiRole": "Vpn5g", "connection": "Wi-Fi · teavpn_5", "online": True},
            {"mac": "ff:ff:ff:ff:ff:ff", "ip": "192.168.33.255"}], configured, "192.168.33.122")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["ip"], "192.168.33.122")
        self.assertEqual(rows[0]["ips"], ["192.168.33.122", "fe80::1"])
        self.assertEqual(rows[0]["name"], "Мой Mac")
        self.assertTrue(rows[0]["isCurrent"])
        self.assertEqual(rows[0]["connection"], "Wi-Fi · teavpn_5")
        self.assertFalse(rows[1]["online"])
        self.assertEqual(rows[1]["allowedWifi"], [])

    def test_inventory_does_not_trust_invalid_addresses_and_no_current_ip_does_not_match_offline(self):
        rows = devices.merge_inventory([{"mac": MAC, "ips": ["bad", "0.0.0.0", "ff02::1", "::", "fe80::123"]}], {}, None)
        self.assertEqual(rows[0]["ips"], ["fe80::123"])
        self.assertFalse(rows[0]["isCurrent"])

    def test_association_snapshot_is_shared_between_tabs_and_expires(self):
        wifi = {"2g": ("owner2", {}), "5g": ("owner5", {})}
        responses = {"hostapd.phy0-ap0": {"clients": {MAC: {"assoc": True}}}, "hostapd.phy1-ap1": {"clients": {}}}
        with patch.object(devices, "runtime_access_points", return_value={"2g": "phy0-ap0", "5g": "phy1-ap1"}) as access_points, \
                patch.object(core, "ubus", side_effect=lambda obj, method, **kw: responses[obj]) as ubus, \
                patch.object(devices.time, "monotonic", side_effect=[100, 105, 111]):
            first = devices.association_records(wifi)
            second = devices.association_records(wifi)
            third = devices.association_records(wifi)
        self.assertEqual(first, [{"mac": MAC, "wifiRole": "2g", "online": True}])
        self.assertEqual(first, second)
        self.assertEqual(first, third)
        self.assertEqual(ubus.call_count, 4)
        self.assertEqual(access_points.call_count, 2)

    def test_wifi_role_discovery_uses_runtime_uci_section_not_phy_number(self):
        wifi = {"Vpn5g": ("vpn_custom", {}), "5g": ("direct_custom", {})}
        snapshot = {"radio1": {"interfaces": [{"section": "direct_custom", "ifname": "phy4-ap0"},
                                                {"section": "vpn_custom", "ifname": "phy4-ap2"}]}}
        with patch.object(core, "ubus", return_value=snapshot):
            self.assertEqual(devices.runtime_access_points(wifi), {"5g": "phy4-ap0", "Vpn5g": "phy4-ap2"})

    def test_internet_block_precedes_vpn_tproxy_and_covers_direct_ipv4_ipv6(self):
        policy = {MAC: devices.validate_update(MAC, {"internetBlocked": True})}
        rules = devices.nft_rules(policy, ["br-lan", "br-teavpn"])
        self.assertIn("priority -152", rules)
        self.assertIn("type ether_addr; elements = { " + MAC, rules)
        self.assertLess(rules.index("th dport 53 counter drop"), rules.index("fib daddr type local return"))
        self.assertIn('fib daddr oifname { "br-lan", "br-teavpn" } return', rules)
        self.assertIn("hook forward priority -20", rules)
        self.assertIn('iifname { "br-lan", "br-teavpn" } ether saddr @internet_blocked counter drop', rules)
        self.assertNotIn("meta nfproto ipv4 counter drop", rules, "direct drop must cover IPv6 too")
        self.assertNotIn("flush ruleset", rules)

    def test_invalid_interface_never_reaches_nft(self):
        for interfaces in ([], ["bad\"; drop"], ["a" * 16], [None]):
            with self.subTest(value=interfaces), self.assertRaises(core.Error):
                devices.nft_rules({}, interfaces)

    def test_firewall_validates_same_atomic_batch_and_only_replaces_its_own_table(self):
        self.command.side_effect = lambda args, **kwargs: subprocess.CompletedProcess(args, 0, "{}" if args[:2] == ["nft", "-j"] else "", "")
        with patch.object(core, "lan_device", return_value="br-lan"), patch.object(core, "vpn_device", return_value="br-teavpn"), \
                patch.object(devices, "connected_prefixes", return_value={4: ["192.168.32.0/24", "192.168.33.0/24"], 6: ["fe80::/10"]}):
            devices.apply_firewall({MAC: devices.validate_update(MAC, {"internetBlocked": True})})
        calls = [call for call in self.command.call_args_list if call.args[0][:2] in (["nft", "-c"], ["nft", "-f"])]
        self.assertEqual(calls[0].args[0], ["nft", "-c", "-f", "-"])
        self.assertEqual(calls[1].args[0], ["nft", "-f", "-"])
        self.assertEqual(calls[0].kwargs["data"], calls[1].kwargs["data"])
        self.assertTrue(calls[1].kwargs["data"].startswith("delete table inet teavpn_devices\n"))
        self.assertIn("table netdev teavpn_devices", calls[1].kwargs["data"])
        self.assertNotIn("delete table inet teavpn\n", calls[1].kwargs["data"])

    def test_invalid_nft_transaction_never_replaces_previous_rules(self):
        def run(args, **kwargs):
            if args[:2] == ["nft", "-c"]:
                raise core.Error("synthetic validator failure", 503)
            return subprocess.CompletedProcess(args, 0, "", "")
        self.command.side_effect = run
        with patch.object(core, "lan_device", return_value="br-lan"), patch.object(core, "vpn_device", return_value="br-teavpn"):
            with self.assertRaises(core.Error):
                devices.apply_firewall({})
        self.assertFalse(any(call.args[0][:2] == ["nft", "-f"] for call in self.command.call_args_list))

    def test_egress_blocks_reply_streams_by_mac_with_only_actual_lan_prefix_exemptions(self):
        rules = devices.nft_egress_rules({MAC: devices.validate_update(MAC, {"internetBlocked": True})},
                                          ["br-lan", "br-teavpn"], {4: ["192.168.32.0/24", "192.168.33.0/24"], 6: ["fe80::/10", "fd12::/64"]})
        self.assertIn('hook egress device "br-lan"', rules)
        self.assertIn('hook egress device "br-teavpn"', rules)
        self.assertIn("ether daddr @internet_blocked ether type { ip, ip6 } counter drop", rules)
        self.assertIn("ip saddr { 192.168.32.0/24, 192.168.33.0/24 } return", rules)
        self.assertNotIn("10.0.0.0/8", rules)
        self.assertNotIn("fc00::/7", rules)

    def test_flow_offload_cannot_silently_bypass_device_block(self):
        def run(args, **kwargs):
            return subprocess.CompletedProcess(args, 0, "firewall.@defaults[0].flow_offloading='1'\n" if args[0] == "uci" else "", "")
        self.command.side_effect = run
        with patch.object(core, "lan_device", return_value="br-lan"), patch.object(core, "vpn_device", return_value="br-teavpn"):
            with self.assertRaises(core.Error) as caught:
                devices.apply_firewall({MAC: devices.validate_update(MAC, {"internetBlocked": True})})
        self.assertEqual(caught.exception.status, 409)
        self.assertFalse(any(call.args[0][:2] == ["nft", "-f"] for call in self.command.call_args_list))

    def test_boot_reconcile_rebuilds_both_kernel_tables_from_persistent_policy_without_vpn_state(self):
        devices.save_policies({MAC: devices.validate_update(MAC, {"name": "Phone", "internetBlocked": True})})
        sysfs = self.folder / "sysfs"
        for interface in ("br-lan", "br-teavpn"):
            (sysfs / interface).mkdir(parents=True)
        def run(args, **kwargs):
            if args[:3] == ["ip", "-j", "addr"]:
                address = "192.168.33.1" if args[-1] == "br-teavpn" else "192.168.32.1"
                return subprocess.CompletedProcess(args, 0, json.dumps([{"addr_info": [{"family": "inet", "local": address, "prefixlen": 24}]}]), "")
            if args[:2] == ["nft", "-j"]:
                return subprocess.CompletedProcess(args, 0, '{"nftables":[]}', "")
            if args[:3] == ["nft", "list", "table"]:
                return subprocess.CompletedProcess(args, 1, "", "")
            return subprocess.CompletedProcess(args, 0, "", "")
        self.command.side_effect = run
        with patch.object(core, "lan_device", return_value="br-lan"), patch.object(core, "vpn_device", return_value="br-teavpn"), \
                patch.object(devices, "NET_DEVICES", sysfs), \
                patch.object(core, "settings", side_effect=AssertionError("Device guard must not depend on VPN state")):
            devices.reconcile()
        applied = next(call.kwargs["data"] for call in self.command.call_args_list if call.args[0][:2] == ["nft", "-f"])
        self.assertIn("table inet teavpn_devices", applied)
        self.assertIn("table netdev teavpn_devices", applied)
        self.assertIn(MAC, applied)
        self.assertIn("192.168.32.0/24", applied)
        self.assertIn("192.168.33.0/24", applied)
        self.assertNotIn("tproxy", applied)


class DeviceTransactionTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.folder = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stack.enter_context(patch.multiple(core, CONFIG=self.folder / "etc", RUN=self.folder / "run"))
        self.stack.enter_context(patch.multiple(devices, ACL_DIR=self.folder / "public-acl", HOSTAPD_RUN=self.folder / "hostapd-run",
                                               WIRELESS_CONFIG=self.folder / "wireless"))
        devices.HOSTAPD_RUN.mkdir()
        devices.WIRELESS_CONFIG.write_bytes(b"Original wireless configuration\n")
        self.wifi = {"2g": ("owner2", {"macfilter": "allow", "maclist": [MAC, OTHER]}),
                     "5g": ("owner5", {}), "Vpn5g": ("ownervpn", {})}
        self.aps = {"2g": "phy0-ap0", "5g": "phy1-ap1", "Vpn5g": "phy1-ap0"}
        self.runtime = devices.HOSTAPD_RUN / "hostapd-phy0.conf"
        self.runtime.write_bytes(b"interface=phy0-ap0\nssid=Native2\naccept_mac_file=/native-original-file\n"
                                 b"bss=untouched0\nssid=Untouched\nwpa_passphrase=SyntheticPrivateValue\n")
        (devices.HOSTAPD_RUN / "hostapd-phy1.conf").write_bytes(b"interface=phy1-ap0\nssid=VPN\nbss=phy1-ap1\nssid=Direct\n")
        self.acls = {ifname: {"ACCEPT": {}, "DENY": {}} for ifname in self.aps.values()}
        self.acls["phy0-ap0"] = {"ACCEPT": {MAC: MAC + " VLAN_ID=7", OTHER: OTHER + " VLAN_ID=0"},
                                "DENY": {NATIVE_DENIED: NATIVE_DENIED + " VLAN_ID=9"}}
        self.command = self.stack.enter_context(patch.object(devices, "command", side_effect=lambda args, **kw: subprocess.CompletedProcess(args, 0, "", "")))
        self.stack.enter_context(patch.object(core, "command", side_effect=AssertionError("Unexpected system command")))
        self.stack.enter_context(patch.object(core, "ubus", side_effect=AssertionError("Unexpected ubus call")))
        self.stack.enter_context(patch.object(devices, "runtime_access_points", return_value=self.aps))
        self.guard = self.stack.enter_context(patch.object(devices, "apply_firewall"))
        networking = importlib.import_module("networking")
        def set_option(config, target, value):
            section, option = target.split(".", 1)
            for _, (key, values) in self.wifi.items():
                if key == section:
                    values[option] = list(value) if isinstance(value, list) else value
            devices.WIRELESS_CONFIG.write_bytes(b"Changed wireless configuration\n")
        self.stack.enter_context(patch.object(networking, "_set", side_effect=set_option))
        self.commands, self.fail_command = [], None
        owner = self
        class Control:
            def __init__(self, ifname):
                self.ifname = ifname
            def __enter__(self):
                return self
            def __exit__(self, *_):
                pass
            def request(self, text):
                owner.commands.append((self.ifname, text))
                if owner.fail_command and owner.fail_command(self.ifname, text):
                    owner.fail_command = None
                    raise core.Error("Synthetic lost response", 503)
                kind, action, *rest = text.split()
                kind = kind.replace("_ACL", "")
                current = owner.acls[self.ifname][kind]
                if action == "SHOW":
                    return "".join(line + "\n" for line in current.values())
                if action == "DEL_MAC":
                    current.pop(rest[0], None)
                else:
                    current[rest[0]] = " ".join(rest)
                return "OK\n"
        self.stack.enter_context(patch.object(devices, "HostapdControl", Control))

    def test_restrict_and_release_preserves_native_allow_deny_and_vlan(self):
        original_unrelated = self.runtime.read_bytes().split(b"bss=untouched0", 1)[1]
        result = devices.update_device(MAC, {"name": "Phone", "allowedWifi": ["5g", "Vpn5g"]}, wifi=self.wifi)
        self.assertTrue(result["ok"])
        self.assertNotIn(MAC, self.acls["phy0-ap0"]["ACCEPT"])
        self.assertIn(MAC, self.acls["phy0-ap0"]["DENY"])
        self.assertIn(OTHER, self.acls["phy0-ap0"]["ACCEPT"])
        self.assertIn(NATIVE_DENIED, self.acls["phy0-ap0"]["DENY"])
        self.assertEqual(self.runtime.read_bytes().split(b"bss=untouched0", 1)[1], original_unrelated)
        self.assertEqual((devices.ACL_DIR / "owner2.accept").read_text(), "-" + MAC + "\n")
        self.assertEqual(os.stat(devices.ACL_DIR).st_mode & 0o777, 0o755)
        self.assertEqual(os.stat(devices.ACL_DIR / "owner2.accept").st_mode & 0o777, 0o644)
        self.assertEqual(os.stat(core.CONFIG / "devices-acl-state.json").st_mode & 0o777, 0o600)
        devices.update_device(MAC, {"allowedWifi": list(devices.ROLES)}, wifi=self.wifi)
        self.assertEqual(self.acls["phy0-ap0"]["ACCEPT"][MAC], MAC + " VLAN_ID=7")
        self.assertNotIn(MAC, self.acls["phy0-ap0"]["DENY"])
        self.assertEqual(self.acls["phy0-ap0"]["DENY"][NATIVE_DENIED], NATIVE_DENIED + " VLAN_ID=9")
        self.assertEqual((devices.ACL_DIR / "owner2.accept").read_text(), "")
        self.assertEqual(self.wifi["2g"][1]["hostapd_bss_options"], devices._overlay_lines("owner2"))
        self.assertFalse(any("reload" in word for _, text in self.commands for word in text.split()))

    def test_rename_only_avoids_daemon_and_firewall_work(self):
        devices.update_device(MAC, {"name": "Новый телефон"}, wifi=self.wifi)
        self.assertEqual(devices.policies()[MAC]["name"], "Новый телефон")
        self.assertEqual(self.commands, [])
        self.guard.assert_not_called()

    def test_native_acl_change_is_rejected_before_any_live_or_persistent_mutation(self):
        devices.update_device(MAC, {"allowedWifi": ["5g", "Vpn5g"]}, wifi=self.wifi)
        before = devices.policy_path().read_bytes()
        self.wifi["2g"][1]["maclist"].append("08:00:00:00:00:01")
        self.commands.clear()
        with self.assertRaises(core.Error) as caught:
            devices.update_device(MAC, {"allowedWifi": list(devices.ROLES)}, wifi=self.wifi)
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(devices.policy_path().read_bytes(), before)
        self.assertEqual(self.commands, [])

    def test_failure_during_second_ap_rolls_back_first_ap_files_and_policy(self):
        import copy
        initial_acls = copy.deepcopy(self.acls)
        original_runtime = self.runtime.read_bytes()
        self.fail_command = lambda ifname, text: ifname == "phy1-ap1" and text.startswith("DENY_ACL ADD_MAC")
        with self.assertRaises(core.Error):
            devices.update_device(MAC, {"internetBlocked": True, "allowedWifi": ["Vpn5g"]}, wifi=self.wifi)
        self.assertEqual(self.acls, initial_acls)
        self.assertEqual(devices.policies(), {})
        self.assertEqual(self.runtime.read_bytes(), original_runtime)
        self.assertEqual(devices.WIRELESS_CONFIG.read_bytes(), b"Original wireless configuration\n")
        self.assertFalse((devices.ACL_DIR / "owner2.accept").exists())
        self.assertEqual(self.guard.call_count, 2)
        self.assertEqual(self.guard.call_args.args[0], {})

    def test_current_wifi_role_cannot_be_removed_but_self_internet_can_be_blocked(self):
        row = {"mac": MAC, "isCurrent": True}
        with patch.object(devices, "collect_inventory", return_value=[row]), \
                patch.object(devices, "association_records", return_value=[{"mac": MAC, "wifiRole": "Vpn5g"}]):
            with self.assertRaises(core.Error) as caught:
                devices.update_device(MAC, {"allowedWifi": ["2g", "5g"]}, current_ip="192.168.33.122", wifi=self.wifi)
            self.assertEqual(caught.exception.status, 409)
            devices.update_device(MAC, {"internetBlocked": True}, current_ip="192.168.33.122", wifi=self.wifi)
        self.assertTrue(devices.policies()[MAC]["internetBlocked"])

    def test_runtime_bss_patch_is_idempotent_and_does_not_capture_next_bss(self):
        raw = self.runtime.read_bytes()
        lines = devices._overlay_lines("owner2")
        first = devices._patch_runtime_bss(raw, "phy0-ap0", lines)
        second = devices._patch_runtime_bss(first, "phy0-ap0", lines)
        self.assertEqual(first, second)
        self.assertLess(first.index(lines[0].encode()), first.index(b"bss=untouched0"))

    def test_large_native_acl_snapshot_is_rejected_instead_of_losing_foreign_entries(self):
        class Control:
            def request(self, text):
                return "02:00:00:00:00:01 VLAN_ID=0\n" * 350
        with self.assertRaises(core.Error) as caught:
            devices._acl_entries(Control(), "DENY")
        self.assertEqual(caught.exception.status, 409)

    def test_normal_reboot_restores_policy_and_original_acl_without_volatile_state(self):
        """A clean hostapd must reconstruct restrictions solely from kept files."""
        devices.update_device(MAC, {"name": "Телефон", "internetBlocked": True, "allowedWifi": ["5g", "Vpn5g"]}, wifi=self.wifi)
        persisted_policy = devices.policy_path().read_bytes()
        persisted_originals = (core.CONFIG / "devices-acl-state.json").read_bytes()
        shutil.rmtree(core.RUN)
        # Simulate hostapd starting afresh: native rules load first, followed
        # by the UCI-owned accept/deny overlays, exactly as in hostapd.sh.
        rebooted = {"ACCEPT": {MAC: MAC + " VLAN_ID=7", OTHER: OTHER + " VLAN_ID=0"},
                    "DENY": {NATIVE_DENIED: NATIVE_DENIED + " VLAN_ID=9"}}
        for option in self.wifi["2g"][1]["hostapd_bss_options"]:
            kind, _, filename = option.partition("=")
            target = rebooted["ACCEPT" if kind == "accept_mac_file" else "DENY"]
            for line in Path(filename).read_text().splitlines():
                if line.startswith("-"):
                    target.pop(line[1:], None)
                else:
                    mac, *vlan = line.split()
                    target[mac] = mac + " VLAN_ID=" + (vlan[0] if vlan else "0")
        self.acls["phy0-ap0"] = rebooted
        self.assertNotIn(MAC, rebooted["ACCEPT"])
        self.assertIn(MAC, rebooted["DENY"])
        self.assertIn(OTHER, rebooted["ACCEPT"])
        self.assertEqual(rebooted["DENY"][NATIVE_DENIED], NATIVE_DENIED + " VLAN_ID=9")
        devices.reconcile()
        self.guard.assert_called_with()
        self.assertEqual(devices.policy_path().read_bytes(), persisted_policy)
        self.assertEqual((core.CONFIG / "devices-acl-state.json").read_bytes(), persisted_originals)
        restored = devices.policies()[MAC]
        self.assertEqual(restored, {"name": "Телефон", "internetBlocked": True, "allowedWifi": ["5g", "Vpn5g"]})
        # Releasing after reboot must restore the original VLAN, using only
        # private persistent metadata rather than a cached running daemon.
        devices.update_device(MAC, {"allowedWifi": list(devices.ROLES)}, wifi=self.wifi)
        self.assertEqual(self.acls["phy0-ap0"]["ACCEPT"][MAC], MAC + " VLAN_ID=7")
        self.assertNotIn(MAC, self.acls["phy0-ap0"]["DENY"])
        self.assertEqual(self.acls["phy0-ap0"]["DENY"][NATIVE_DENIED], NATIVE_DENIED + " VLAN_ID=9")
        self.assertTrue(devices.policies()[MAC]["internetBlocked"])


class DeviceLifecycleTests(unittest.TestCase):
    """Exercise real lifecycle shell gates without invoking router binaries."""
    FILES = Path(__file__).resolve().parents[1] / "package/files"

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.folder = Path(self.directory.name)
        self.policy = self.folder / "devices.json"
        self.calls = self.folder / "calls"

    def run_hook(self, relative, **variables):
        raw = (self.FILES / relative).read_text()
        raw = raw.replace("/usr/bin/python3", "teavpn_test_python")
        raw = raw.replace("/etc/teavpn/devices.json", shlex.quote(str(self.policy)))
        stubs = '''teavpn_test_python() {
 printf '%s\\n' "$*" >> "$TEST_CALLS"
 case "$1" in
  /usr/lib/teavpn/engine.py) return "${TEST_ENGINE_RESULT:-0}" ;;
  /usr/lib/teavpn/devices.py) return "${TEST_DEVICE_RESULT:-0}" ;;
  *) return 99 ;;
 esac
}
'''
        self.calls.unlink(missing_ok=True)
        result = subprocess.run(["/bin/sh", "-c", stubs + raw], capture_output=True, text=True,
                                env={**os.environ, "TEST_CALLS": str(self.calls), **variables}, timeout=5)
        calls = self.calls.read_text().splitlines() if self.calls.exists() else []
        return result, calls

    def test_iface_hook_reapplies_after_reconnect_but_skips_unrelated_events(self):
        self.policy.write_text('{"version":1,"devices":{}}')
        for interface in ("lan", "teavpn", "wan"):
            with self.subTest(interface=interface):
                result, calls = self.run_hook("etc/hotplug.d/iface/96-teavpn-devices", ACTION="ifup", INTERFACE=interface)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, ["/usr/lib/teavpn/devices.py --firewall"])
        for action, interface in (("ifdown", "lan"), ("ifupdate", "wan"), ("ifupdate", "lan"), ("ifup", "loopback")):
            with self.subTest(action=action, interface=interface):
                result, calls = self.run_hook("etc/hotplug.d/iface/96-teavpn-devices", ACTION=action, INTERFACE=interface)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, [])

    def test_local_prefix_updates_refresh_egress_exemptions_but_routes_and_dns_changes_do_not(self):
        self.policy.write_text('{"version":1,"devices":{}}')
        for interface, flags in (("lan", {"IFUPDATE_ADDRESSES": "1"}), ("teavpn", {"IFUPDATE_PREFIXES": "1"})):
            with self.subTest(interface=interface, flags=flags):
                result, calls = self.run_hook("etc/hotplug.d/iface/96-teavpn-devices", ACTION="ifupdate", INTERFACE=interface, **flags)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, ["/usr/lib/teavpn/devices.py --firewall"])
        for interface, flags in (("lan", {"IFUPDATE_ROUTES": "1", "IFUPDATE_DATA": "1"}), ("wan", {"IFUPDATE_ADDRESSES": "1"})):
            with self.subTest(interface=interface, flags=flags):
                result, calls = self.run_hook("etc/hotplug.d/iface/96-teavpn-devices", ACTION="ifupdate", INTERFACE=interface, **flags)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, [])

    def test_unconfigured_router_skips_device_python_process(self):
        result, calls = self.run_hook("etc/hotplug.d/iface/96-teavpn-devices", ACTION="ifup", INTERFACE="wan")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, [])
        self.policy.write_text("")
        result, calls = self.run_hook("etc/hotplug.d/iface/96-teavpn-devices", ACTION="ifup", INTERFACE="lan")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, [])

    def test_firewall_hook_restores_vpn_and_device_policy_without_reloading_services(self):
        result, calls = self.run_hook("usr/lib/teavpn/firewall-hook")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ["/usr/lib/teavpn/engine.py --firewall"])
        self.policy.write_text('{"version":1,"devices":{}}')
        result, calls = self.run_hook("usr/lib/teavpn/firewall-hook")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ["/usr/lib/teavpn/devices.py --firewall", "/usr/lib/teavpn/engine.py --firewall"])

    def test_firewall_hook_attempts_both_guards_and_reports_either_failure(self):
        self.policy.write_text('{"version":1,"devices":{}}')
        for variables in ({"TEST_DEVICE_RESULT": "2"}, {"TEST_ENGINE_RESULT": "2"}):
            with self.subTest(variables=variables):
                result, calls = self.run_hook("usr/lib/teavpn/firewall-hook", **variables)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(calls, ["/usr/lib/teavpn/devices.py --firewall", "/usr/lib/teavpn/engine.py --firewall"])

    def test_sysupgrade_keeps_policy_original_acl_metadata_and_public_acl_files(self):
        entries = {line.strip() for line in (self.FILES / "lib/upgrade/keep.d/teavpn").read_text().splitlines()
                   if line.strip() and not line.lstrip().startswith("#")}
        self.assertTrue({"/etc/teavpn/devices.json", "/etc/teavpn/devices-acl-state.json", "/etc/teavpn-device-acl/"} <= entries)


if __name__ == "__main__":
    unittest.main()
