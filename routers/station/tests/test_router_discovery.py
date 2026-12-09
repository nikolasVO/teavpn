"""Connected gateway discovery uses only local facts and direct physical routes."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from teavpn_station import StationError, network


PORTS = """Hardware Port: Wi-Fi
Device: en0
Ethernet Address: 00:11:22:33:44:55

Hardware Port: USB 10/100/1000 LAN
Device: en7
Ethernet Address: 00:11:22:33:44:66

Hardware Port: Thunderbolt Bridge
Device: bridge0
Ethernet Address: 00:11:22:33:44:77
"""


class RouterDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.dhcp = {"en0": "192.168.50.1", "en7": ""}
        self.scoped = {}
        self.route_interface = "en0"
        self.route_flags = "<UP,HOST,DONE,LLINFO>"

    def run_command(self, args):
        self.calls.append(args)
        if args == ["networksetup", "-listallhardwareports"]:
            return PORTS
        if args[:2] == ["ipconfig", "getoption"]:
            value = self.dhcp[args[2]]
            if not value:
                raise StationError("LOCAL_NETWORK_INSPECTION_FAILED")
            return value + "\n"
        if args[:4] == ["route", "-n", "get", "-ifscope"]:
            value = self.scoped.get(args[4])
            if not value:
                raise StationError("LOCAL_NETWORK_INSPECTION_FAILED")
            return "gateway: " + value + "\n"
        if args[:3] == ["route", "-n", "get"]:
            return "interface: " + self.route_interface + "\nflags: " + self.route_flags + "\n"
        if args[0] == "ifconfig":
            return "\tinet 192.168.50.12 netmask 0xffffff00\n\tstatus: active\n"
        raise AssertionError(args)

    def discover(self):
        with patch.object(network.sys, "platform", "darwin"), patch.object(network, "run", side_effect=self.run_command):
            return network.connected_router_targets()

    def test_dhcp_gateway_with_nondefault_subnet_needs_no_user_input_or_scan(self):
        self.assertEqual(self.discover(), [{"ip": "192.168.50.1", "interface": "en0", "transport": "wifi"}])
        self.assertFalse(any(args == ["route", "-n", "get", "default"] for args in self.calls))
        self.assertTrue(all(args[0] in ("networksetup", "ipconfig", "route", "ifconfig") for args in self.calls))

    def test_static_ethernet_uses_scoped_gateway_when_dhcp_is_absent(self):
        self.dhcp = {"en0": "", "en7": ""}
        self.scoped = {"en7": "192.168.50.1"}
        self.route_interface = "en7"
        self.assertEqual(self.discover(), [{"ip": "192.168.50.1", "interface": "en7", "transport": "ethernet"}])

    def test_vpn_route_does_not_authorize_a_gateway_probe(self):
        self.route_interface = "utun225"
        self.assertEqual(self.discover(), [])

    def test_indirect_gateway_does_not_authorize_a_probe(self):
        self.route_flags = "<UP,GATEWAY,HOST,DONE>"
        self.assertEqual(self.discover(), [])

    def test_nonprivate_and_duplicate_dhcp_values_do_not_add_targets(self):
        self.dhcp["en0"] = "8.8.8.8 192.168.50.1 192.168.50.1 malformed"
        self.assertEqual(self.discover(), [{"ip": "192.168.50.1", "interface": "en0", "transport": "wifi"}])
        self.assertNotIn(["route", "-n", "get", "8.8.8.8"], self.calls)

    def test_manually_entered_ip_resolves_ethernet_and_still_requires_a_direct_route(self):
        self.route_interface = "en7"
        with patch.object(network.sys, "platform", "darwin"), patch.object(network, "run", side_effect=self.run_command):
            self.assertEqual(network.router_target("192.168.50.1"), {
                "ip": "192.168.50.1", "interface": "en7", "transport": "ethernet"})
            self.route_flags = "<UP,GATEWAY,HOST,DONE>"
            with self.assertRaisesRegex(StationError, "DIRECT_ISOLATED_LAN_REQUIRED"):
                network.router_target("192.168.50.1")


if __name__ == "__main__":
    unittest.main()
