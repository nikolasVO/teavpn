import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from teavpn_station import StationError, network


class NetworkDiagnosticsTest(unittest.TestCase):
    target = {"ip": "192.168.32.1", "interface": "en0", "transport": "wifi"}

    def mac_run(self, *, address="192.168.1.22", route_interface="utun225", gateway=True):
        calls = []

        def run(args):
            calls.append(args)
            if args == ["route", "-n", "get", "192.168.32.1"]:
                return (f"interface: {route_interface}\n"
                        f"flags: <UP,{'GATEWAY,' if gateway else ''}HOST,DONE>\n")
            if args == ["networksetup", "-listallhardwareports"]:
                return "Hardware Port: Wi-Fi\nDevice: en0\nEthernet Address: 00:00:00:00:00:00\n"
            if args == ["ifconfig", "en0"]:
                return f"en0: flags=8863<UP,BROADCAST>\n inet {address} netmask 0xffffff00\n status: active\n"
            raise AssertionError(args)

        return run, calls

    def test_macos_explains_wrong_subnet_and_vpn_without_authorizing_it(self):
        run, calls = self.mac_run()
        with patch.object(network.sys, "platform", "darwin"), patch.object(network, "run", side_effect=run):
            facts = network.diagnose(self.target)
            with self.assertRaisesRegex(StationError, "DIRECT_ISOLATED_LAN_REQUIRED"):
                network.audit(self.target)
        self.assertEqual(facts, {
            "target": "192.168.32.1", "interface": "en0", "addresses": ["192.168.1.22/24"],
            "route_interface": "utun225", "route_via_gateway": True, "vpn_route": True, "indirect_route": True,
        })
        self.assertEqual({tuple(args) for args in calls}, {
            ("route", "-n", "get", "192.168.32.1"),
            ("networksetup", "-listallhardwareports"), ("ifconfig", "en0"),
        })

    def test_macos_direct_new_router_is_not_reported_as_vpn_or_indirect(self):
        run, _ = self.mac_run(address="192.168.32.92", route_interface="en0", gateway=False)
        with patch.object(network.sys, "platform", "darwin"), patch.object(network, "run", side_effect=run):
            facts = network.diagnose(self.target)
            self.assertTrue(network.audit(self.target)["verified"])
        self.assertEqual(facts["addresses"], ["192.168.32.92/24"])
        for key in ("vpn_route", "indirect_route", "route_via_gateway"):
            self.assertFalse(facts[key])

    def test_macos_wrong_physical_network_reports_gateway_without_claiming_vpn(self):
        run, _ = self.mac_run(route_interface="en0")
        with patch.object(network.sys, "platform", "darwin"), patch.object(network, "run", side_effect=run):
            facts = network.diagnose(self.target)
        self.assertTrue(facts["route_via_gateway"])
        self.assertTrue(facts["indirect_route"])
        self.assertFalse(facts["vpn_route"])

    @staticmethod
    def windows_data():
        return {
            "routes": [{"DestinationPrefix": "192.168.32.0/24", "InterfaceAlias": "Wi-Fi",
                        "RouteMetric": 10, "InterfaceMetric": 5, "NextHop": "0.0.0.0"}],
            "addresses": [{"InterfaceAlias": "Wi-Fi", "IPAddress": "192.168.32.20", "PrefixLength": 24}],
            "adapters": [{"Name": "Wi-Fi", "InterfaceDescription": "Intel Wireless",
                          "HardwareInterface": True, "Virtual": False, "Status": "Up"}],
        }

    def windows_diagnose(self, data):
        with patch.object(network.sys, "platform", "win32"), patch.object(network, "run", return_value=json.dumps(data)):
            return network.diagnose({**self.target, "interface": "Wi-Fi"})

    def test_windows_specific_tunnel_route_wins_over_direct_subnet(self):
        data = self.windows_data()
        data["routes"].append({"DestinationPrefix": "192.168.32.1/32", "InterfaceAlias": "Work connection",
                               "RouteMetric": 999, "NextHop": "0.0.0.0"})
        data["adapters"].append({"Name": "Work connection", "InterfaceDescription": "WireGuard Tunnel",
                                 "HardwareInterface": False, "Virtual": True, "Status": "Up"})
        facts = self.windows_diagnose(data)
        self.assertEqual(facts["addresses"], ["192.168.32.20/24"])
        self.assertEqual(facts["route_interface"], "Work connection")
        self.assertTrue(facts["vpn_route"])
        self.assertTrue(facts["indirect_route"])
        self.assertFalse(facts["route_via_gateway"])
        with self.assertRaisesRegex(StationError, "DIRECT_ISOLATED_LAN_REQUIRED"):
            network.evaluate_windows("192.168.32.1", "Wi-Fi", data)

    def test_windows_ambiguous_equal_routes_stay_blocked(self):
        data = self.windows_data()
        data["routes"].append(dict(data["routes"][0]))
        facts = self.windows_diagnose(data)
        self.assertTrue(facts["indirect_route"])
        with self.assertRaisesRegex(StationError, "DIRECT_ISOLATED_LAN_REQUIRED"):
            network.evaluate_windows("192.168.32.1", "Wi-Fi", data)

    def test_windows_direct_route_and_no_matching_route_are_distinguished(self):
        data = self.windows_data()
        facts = self.windows_diagnose(data)
        self.assertFalse(facts["indirect_route"])
        self.assertFalse(facts["vpn_route"])
        data["routes"] = []
        facts = self.windows_diagnose(data)
        self.assertIsNone(facts["route_interface"])
        self.assertTrue(facts["indirect_route"])

    def test_windows_only_configured_interface_addresses_are_returned(self):
        data = self.windows_data()
        data["addresses"].extend([
            {"InterfaceAlias": "Other", "IPAddress": "10.1.2.3", "PrefixLength": 24},
            {"InterfaceAlias": "Wi-Fi", "IPAddress": "invalid", "PrefixLength": 24},
        ])
        self.assertEqual(self.windows_diagnose(data)["addresses"], ["192.168.32.20/24"])

    def test_inspection_failure_remains_an_error(self):
        with patch.object(network.sys, "platform", "darwin"), patch.object(network, "run", side_effect=StationError("LOCAL_NETWORK_INSPECTION_FAILED")):
            with self.assertRaisesRegex(StationError, "LOCAL_NETWORK_INSPECTION_FAILED"):
                network.diagnose(self.target)
        with patch.object(network.sys, "platform", "win32"), patch.object(network, "run", return_value='{"routes":null}'):
            with self.assertRaisesRegex(StationError, "LOCAL_NETWORK_INSPECTION_FAILED"):
                network.diagnose(self.target)

    def test_invalid_target_is_rejected_before_commands(self):
        with patch.object(network, "run") as run:
            with self.assertRaisesRegex(StationError, "TARGET_PRIVATE_IPV4_REQUIRED"):
                network.diagnose({**self.target, "ip": "192.168.32.1; reboot"})
            with self.assertRaisesRegex(StationError, "LOCAL_INTERFACE_REQUIRED"):
                network.diagnose({**self.target, "interface": "en0\npassword"})
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
