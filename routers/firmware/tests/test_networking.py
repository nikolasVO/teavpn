"""Host-only migration checks; no router commands or private credentials."""
import copy
import contextlib
import importlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"))
core = importlib.import_module("core")
engine = importlib.import_module("engine")
networking = importlib.import_module("networking")


def configuration(split=False):
    wireless = {
        "radio0": {".type": "wifi-device", "band": "2g"},
        "radio1": {".type": "wifi-device", "band": "5g"},
        "owner2": {".type": "wifi-iface", "mode": "ap", "device": "radio0", "network": "lan", "ssid": "Owner2", "encryption": "none"},
        "owner5": {".type": "wifi-iface", "mode": "ap", "device": "radio1", "network": "teavpn" if split else "lan",
                   "ssid": "OwnerVPN", "encryption": "psk2+ccmp", "key": "Synthetic-migration-key"},
    }
    if split:
        wireless["owner_direct"] = {".type": "wifi-iface", "mode": "ap", "device": "radio1", "network": ["lan"],
                                    "ssid": "Owner direct", "encryption": "none"}
    return {"wireless": wireless,
            "network": {"lan": {".type": "interface", "ipaddr": "192.168.32.1", "netmask": "255.255.255.0"},
                        "wan": {".type": "interface", "proto": "pppoe", "username": "synthetic-provider"}},
            "dhcp": {"lan": {".type": "dhcp", "interface": "lan"}},
            "firewall": {"wan": {".type": "zone", "name": "wan"}}}


def apply_to_fixture(packages, plan):
    packages = copy.deepcopy(packages)
    for config, changes in plan.items():
        for key, value in changes:
            section, separator, option = key.partition(".")
            target = packages[config].setdefault(section, {})
            if separator:
                if value is None:
                    target.pop(option, None)
                else:
                    target[option] = value
            else:
                target[".type"] = value
    return packages


class NetworkingTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        patcher = patch.object(core, "RUN", Path(self.directory.name) / "run")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_migration_creates_three_roles_and_leaves_uplink_and_lan_untouched(self):
        packages = configuration()
        original = copy.deepcopy(packages)
        plan = networking.split_plan(packages)
        migrated = apply_to_fixture(packages, plan)
        wifi = networking.wifi_roles(migrated["wireless"])
        self.assertEqual({role: value[1]["ssid"] for role, value in wifi.items()}, networking.DEFAULT_SSIDS)
        self.assertEqual(wifi["Vpn5g"][1]["network"], "teavpn")
        self.assertEqual(wifi["5g"][1]["network"], "lan")
        self.assertEqual(wifi["2g"][1]["network"], "lan")
        self.assertEqual(wifi["5g"][1]["key"], wifi["Vpn5g"][1]["key"])
        self.assertEqual(migrated["network"]["lan"], original["network"]["lan"])
        self.assertEqual(migrated["network"]["wan"], original["network"]["wan"])
        self.assertEqual(packages, original, "Planning must not mutate the live snapshot")
        self.assertEqual(migrated["dhcp"]["teavpn"]["ra"], "disabled")
        self.assertEqual(migrated["firewall"]["teavpn_wan"]["dest"], "wan")
        self.assertEqual(migrated["network"]["teavpn"]["ipaddr"], "192.168.33.1")

    def test_ensure_preserves_custom_names_and_security_on_an_existing_split(self):
        packages = configuration(split=True)
        once = apply_to_fixture(packages, networking.split_plan(packages))
        twice = apply_to_fixture(once, networking.split_plan(once))
        self.assertEqual(once, twice)
        for role, (_, value) in networking.wifi_roles(once["wireless"]).items():
            original = networking.wifi_roles(packages["wireless"])[role][1]
            self.assertEqual(value["ssid"], original["ssid"])
            self.assertEqual(value["encryption"], original["encryption"])

    def test_disabled_factory_aps_are_not_selected_or_reenabled_after_secure_bootstrap(self):
        packages = configuration(split=True)
        old = {"factory2": {".type": "wifi-iface", "mode": "ap", "device": "radio0", "network": "lan",
                            "ssid": "OpenWrt", "encryption": "none", "disabled": "1"},
               "factory5": {".type": "wifi-iface", "mode": "ap", "device": "radio1", "network": "lan",
                            "ssid": "OpenWrt", "encryption": "none", "disabled": "1"}}
        packages["wireless"] = {**old, **packages["wireless"]}
        plan = networking.split_plan(packages)
        self.assertFalse(any(key.startswith(("factory2", "factory5")) for key, value in plan["wireless"]))
        migrated = apply_to_fixture(packages, plan)
        self.assertEqual(migrated["wireless"]["factory2"]["disabled"], "1")
        self.assertEqual(migrated["wireless"]["factory5"]["disabled"], "1")
        self.assertEqual(networking.wifi_roles(migrated["wireless"])["5g"][0], "owner_direct")

    def test_vpn_subnet_avoids_an_existing_lan_subnet(self):
        packages = configuration()
        packages["network"]["lan"]["ipaddr"] = "192.168.33.1"
        plan = dict(networking.split_plan(packages)["network"])
        self.assertEqual(plan["teavpn.ipaddr"], "192.168.34.1")

    def test_missing_radio_or_colliding_section_prevents_every_write(self):
        packages = configuration()
        packages["wireless"]["teavpn_direct_5g"] = {".type": "wifi-device"}
        with self.assertRaises(core.Error):
            networking.split_plan(packages)
        packages = configuration()
        del packages["wireless"]["owner2"]
        with self.assertRaises(core.Error):
            networking.split_plan(packages)

    def test_uci_reader_works_before_rpcd_and_preserves_quoted_keys_and_lists(self):
        records = {"network": "network.lan=interface\nnetwork.lan.ipaddr='192.168.32.1'\n",
                   "dhcp": "dhcp.lan=dhcp\n", "firewall": "firewall.wan=zone\nfirewall.wan.network='wan' 'wan6'\n",
                   "wireless": "wireless.owner=wifi-iface\nwireless.owner.key='synthetic'\\''quoted'\n"}
        def command(args, **kwargs):
            self.assertEqual(args[:3], ["uci", "-q", "show"])
            return subprocess.CompletedProcess(args, 0, records[args[3]], "")
        with patch.object(networking, "command", side_effect=command):
            values = networking.read_packages()
        self.assertEqual(values["wireless"]["owner"]["key"], "synthetic'quoted")
        self.assertEqual(values["firewall"]["wan"]["network"], ["wan", "wan6"])

    def test_no_reload_commits_only_uci_for_first_boot(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory)
            for name in networking.PACKAGES:
                (config / name).write_text("original " + name)
            with (patch.object(networking, "CONFIG_DIR", config), patch.object(networking, "command") as command,
                  patch.object(networking, "reload_services") as reload, patch.object(engine, "firewall") as firewall):
                networking.apply_plan(networking.split_plan(configuration()), reload=False)
            self.assertTrue(command.called)
            self.assertTrue(all(call.args[0][0] == "uci" for call in command.call_args_list))
            self.assertEqual(sum(call.args[0][:2] == ["uci", "commit"] for call in command.call_args_list), 4)
            reload.assert_not_called()
            firewall.assert_not_called()

    def test_partial_commit_failure_restores_all_four_original_files(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory)
            originals = {name: ("private original " + name).encode() for name in networking.PACKAGES}
            for name, value in originals.items():
                (config / name).write_bytes(value)
            def command(args, **kwargs):
                if args[:2] == ["uci", "commit"]:
                    (config / args[2]).write_text("committed new config")
                    if args[2] == "dhcp":
                        raise core.Error("Synthetic disk failure", 503)
            with (patch.object(networking, "CONFIG_DIR", config), patch.object(networking, "command", side_effect=command),
                  patch.object(networking, "reload_services") as reload, patch.object(engine, "firewall") as firewall):
                with self.assertRaises(core.Error):
                    networking.apply_plan(networking.split_plan(configuration()), reload=False)
            self.assertEqual({name: (config / name).read_bytes() for name in networking.PACKAGES}, originals)
            reload.assert_not_called()
            firewall.assert_not_called()

    def test_service_reload_and_rollback_do_not_hold_state_lock_used_by_firewall_hook(self):
        held = []
        @contextlib.contextmanager
        def state_lock(name="state"):
            self.assertFalse(held, "State lock must not be entered recursively")
            held.append(name)
            try:
                yield
            finally:
                held.pop()
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory)
            for name in networking.PACKAGES:
                (config / name).write_text("original " + name)
            def reload(check=True):
                self.assertFalse(held, "fw4's synchronous firewall hook needs the state lock")
                with core.lock():
                    pass
                if check:
                    raise core.Error("Synthetic service reload failure", 503)
            with (patch.object(networking, "CONFIG_DIR", config), patch.object(networking, "command"),
                  patch.object(core, "lock", side_effect=state_lock), patch.object(core, "vpn_guard_enabled", return_value=True),
                  patch.object(networking, "reload_services", side_effect=reload) as services,
                  patch.object(engine, "firewall") as firewall):
                with self.assertRaises(core.Error):
                    networking.apply_plan(networking.split_plan(configuration()))
            self.assertEqual(services.call_count, 2)
            self.assertEqual(firewall.call_count, 2)
            self.assertTrue(all((config / name).read_text() == "original " + name for name in networking.PACKAGES))

    def test_runtime_migration_restarts_vpn_supervisor_after_wifi_reload(self):
        with patch.object(networking, "command") as command:
            networking.reload_services()
        calls = [call.args[0] for call in command.call_args_list]
        self.assertEqual(calls[-1], ["/etc/init.d/teavpn", "restart"])
        self.assertLess(calls.index(["/sbin/wifi", "reload"]), calls.index(["/etc/init.d/teavpn", "restart"]))

    def test_dhcp_recheck_uses_native_stop_and_start_without_changing_uci_or_force(self):
        with patch.object(networking, "command") as command:
            networking.recheck_dhcp()
        command.assert_called_once_with(["/etc/init.d/dnsmasq", "restart"], timeout=30)

    def test_wan_hotplug_rechecks_only_reconnected_configured_router(self):
        hook = Path(__file__).resolve().parents[1] / "package/files/etc/hotplug.d/iface/95-teavpn-dhcp-recheck"
        base = Path(self.directory.name)
        runtime = base / "networking.py"
        runtime.write_text("# public synthetic runtime fixture\n")
        python = base / "python3"
        python.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$CALL_LOG"\n')
        python.chmod(0o755)
        uci = base / "uci"
        uci.write_text('#!/bin/sh\nprintf "%s\\n" "$CONFIGURED_TYPE"\n')
        uci.chmod(0o755)
        source = hook.read_text().replace("/usr/bin/python3", str(python)).replace("/usr/lib/teavpn/networking.py", str(runtime))
        log = base / "calls"
        for action, interface, configured, expected in (
                ("ifup", "wan", "interface", True), ("ifupdate", "wan", "interface", False),
                ("ifdown", "wan", "interface", False), ("ifup", "lan", "interface", False),
                ("ifup", "teavpn", "interface", False), ("ifup", "wan", "", False)):
            with self.subTest(action=action, interface=interface, configured=configured):
                log.unlink(missing_ok=True)
                result = subprocess.run(["/bin/sh"], input=source, text=True, capture_output=True, timeout=5,
                    env={**os.environ, "PATH": str(base) + os.pathsep + os.environ["PATH"],
                         "ACTION": action, "INTERFACE": interface, "CONFIGURED_TYPE": configured, "CALL_LOG": str(log)})
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(log.exists(), expected)
                if expected:
                    self.assertEqual(log.read_text().splitlines(), [str(runtime), "--recheck-dhcp"])

class LanRoutingTests(unittest.TestCase):
    def fixture(self):
        packages = apply_to_fixture(configuration(), networking.split_plan(configuration()))
        packages['network']['lan']['device'] = 'br-lan'
        packages['network']['lan_bridge'] = {'.type': 'device', 'type': 'bridge', 'name': 'br-lan', 'ports': ['lan1', 'lan2', 'lan3']}
        packages['network']['wan']['device'] = 'wan'
        return packages

    def test_lan_modes_move_only_wired_ports_and_preserve_three_ssids_uplink_and_addresses(self):
        packages = self.fixture()
        original = copy.deepcopy(packages)
        direct, protected, ports, enabled = networking.lan_layout(packages)
        self.assertFalse(enabled)
        moved = apply_to_fixture(packages, {'network': [(direct + '.ports', []), (protected + '.ports', ports)]})
        self.assertTrue(networking.lan_layout(moved)[3])
        self.assertEqual(moved['wireless'], original['wireless'])
        self.assertEqual(moved['network']['wan'], original['network']['wan'])
        self.assertEqual(moved['network']['lan'], original['network']['lan'])
        self.assertEqual(moved['network']['teavpn'], original['network']['teavpn'])
        restored = apply_to_fixture(moved, {'network': [(direct + '.ports', ports), (protected + '.ports', [])]})
        self.assertFalse(networking.lan_layout(restored)[3])
        self.assertEqual(restored['network'][direct]['ports'], ['lan1', 'lan2', 'lan3'])

    def test_lan_rejects_uplink_unknown_ports_mixed_bridges_and_unsplit_router(self):
        for kind in ('wan', 'unknown', 'mixed', 'unsplit'):
            packages = self.fixture()
            if kind == 'wan': packages['network']['wan']['device'] = 'lan1'
            if kind == 'unknown': packages['network']['lan_bridge']['ports'].append('eth0')
            if kind == 'mixed': packages['network']['teavpn_bridge']['ports'] = ['lan4']
            if kind == 'unsplit': del packages['wireless']['teavpn_direct_5g']
            with self.subTest(kind=kind), self.assertRaises(core.Error):
                networking.lan_layout(packages)

    def test_report_requires_actual_kernel_bridge_membership(self):
        packages = self.fixture()
        with tempfile.TemporaryDirectory() as directory, patch.object(networking, 'SYS_NET', Path(directory)):
            root = Path(directory)
            self.assertIsNone(networking.network_status(packages)['lan_vpn'])
            for port in ('lan1', 'lan2', 'lan3'):
                (root / port).mkdir()
                (root / port / 'master').symlink_to(root / 'br-lan')
            self.assertIs(networking.network_status(packages)['lan_vpn'], False)
            (root / 'lan1' / 'master').unlink()
            (root / 'lan1' / 'master').symlink_to(root / 'br-teavpn')
            self.assertIsNone(networking.network_status(packages)['lan_vpn'])

    def test_failed_reload_rolls_back_network_and_keeps_vpn_guard_without_restarting_supervisor(self):
        packages = self.fixture()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'network').write_text('synthetic original')
            with (patch.object(networking, 'CONFIG_DIR', root), patch.object(core, 'RUN', root / 'run'),
                  patch.object(networking, 'read_packages', return_value=packages), patch.object(networking, 'command'),
                  patch.object(core, 'vpn_guard_enabled', return_value=True), patch.object(engine, 'firewall') as firewall,
                  patch.object(networking, 'reload_lan_services', side_effect=[core.Error('failure', 503), None]) as reload):
                with self.assertRaises(core.Error): networking.set_lan_vpn(True)
                self.assertEqual((root / 'network').read_text(), 'synthetic original')
                self.assertEqual(reload.call_count, 2)
                self.assertEqual(firewall.call_count, 2)
                self.assertTrue(all(call.kwargs.get('intercept') is False for call in firewall.call_args_list))

    def test_owner_revocation_prevents_network_writes(self):
        def rejected(): raise core.Error('Owner changed', 403)
        with tempfile.TemporaryDirectory() as directory, patch.object(core, 'RUN', Path(directory)), patch.object(networking, 'command') as command:
            with self.assertRaises(core.Error): networking.set_lan_vpn(True, owner_check=rejected)
            command.assert_not_called()


if __name__ == "__main__":
    unittest.main()
