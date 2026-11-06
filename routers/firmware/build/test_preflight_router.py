import json
import io
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import preflight_router as preflight


class ReadonlyGateTests(unittest.TestCase):
    def test_direct_ethernet_is_required_and_tun_or_wifi_are_rejected(self):
        ports = {"en0": "Wi-Fi", "en7": "USB 10/100/1000 LAN"}
        interface = "\tinet 192.168.31.2 netmask 0xffffff00 broadcast 192.168.31.255\n\tstatus: active\n"
        for name, flags, expected in (("en7", "<UP,HOST,LLINFO>", True), ("en0", "<UP,HOST,LLINFO>", False), ("utun225", "<UP,GATEWAY,HOST>", False), ("en7", "<UP,GATEWAY>", False)):
            result = preflight.evaluate_direct_ethernet(ports, {"interface": name, "flags": flags}, interface)
            self.assertEqual(result["ready"], expected)

    def test_unrelated_lan_and_inactive_cable_are_rejected(self):
        ports = {"en7": "USB Ethernet"}
        route = {"interface": "en7", "flags": "<UP,HOST,LLINFO>"}
        for text in ("inet 192.168.1.22 netmask 0xffffff00\nstatus: active", "\tinet 192.168.31.2 netmask 0xffffff00\nstatus: inactive"):
            self.assertFalse(preflight.evaluate_direct_ethernet(ports, route, text)["ready"])

    def test_direct_wifi_requires_explicit_selection_and_never_accepts_a_vpn_gateway(self):
        ports = {"en0": "Wi-Fi", "en7": "USB Ethernet"}
        interface = "\tinet 192.168.31.20 netmask 0xffffff00\n\tstatus: active\n"
        route = {"interface": "en0", "flags": "<UP,HOST,LLINFO>"}
        self.assertFalse(preflight.evaluate_direct_network(ports, route, interface)["ready"])
        self.assertTrue(preflight.evaluate_direct_network(ports, route, interface, "wifi")["ready"])
        for changed in ({"interface": "utun12", "flags": "<UP,HOST>"},
                        {"interface": "en0", "flags": "<UP,GATEWAY,HOST>"},
                        {"interface": "en0", "flags": "<UP,REJECT,HOST>"},
                        {"interface": "en7", "flags": "<UP,HOST>"}):
            self.assertFalse(preflight.evaluate_direct_wifi(ports, changed, interface)["ready"])

    def test_wifi_on_another_network_or_with_an_overbroad_mask_is_rejected(self):
        ports = {"en0": "Wi-Fi"}
        route = {"interface": "en0", "flags": "<UP,HOST,LLINFO>"}
        for address, mask in (("192.168.1.20", "0xffffff00"), ("192.168.31.20", "0xffff0000"),
                              ("192.168.31.1", "0xffffff00"), ("192.168.31.255", "0xffffff00")):
            interface = "\tinet " + address + " netmask " + mask + "\n\tstatus: active\n"
            self.assertFalse(preflight.evaluate_direct_wifi(ports, route, interface)["ready"])

    def test_explicit_wifi_audit_rechecks_route_and_identity_without_mutating_network(self):
        commands = []

        def command(args):
            commands.append(args)
            if args == ["networksetup", "-listallhardwareports"]:
                return SimpleNamespace(stdout="Hardware Port: Wi-Fi\nDevice: en0\n")
            if args == ["route", "-n", "get", preflight.ROUTER_IP]:
                return SimpleNamespace(stdout=" interface: en0\n flags: <UP,HOST,LLINFO>\n")
            if args == ["ifconfig", "en0"]:
                return SimpleNamespace(stdout="\tinet 192.168.31.20 netmask 0xffffff00\n\tstatus: active\n")
            if args[0] == "lsof":
                return SimpleNamespace(stdout="")
            raise AssertionError("Unexpected network command")

        with patch.object(preflight.sys, "platform", "darwin"), patch.object(preflight, "command", side_effect=command), patch.object(preflight, "public_identity", return_value={"ready": True, "model": "RD23", "firmware": "1.0.90"}) as identity:
            report = preflight.audit(transport="wifi")
        self.assertTrue(report["ready"])
        self.assertTrue(report["network"]["route_stable"])
        self.assertEqual(report["transport"], "wifi")
        self.assertFalse(report["flash_authorized"])
        self.assertEqual(commands.count(["route", "-n", "get", preflight.ROUTER_IP]), 2)
        identity.assert_called_once()

    def test_audit_never_queries_router_over_unselected_wifi_and_detects_late_vpn_route_change(self):
        network = {"ready": True, "interface": "en0", "ipv4": ["192.168.31.20"]}
        with patch.object(preflight.sys, "platform", "darwin"), patch.object(preflight, "command", return_value=SimpleNamespace(stdout="")), patch.object(preflight, "network_facts", return_value={"ready": False}) as facts, patch.object(preflight, "public_identity") as identity:
            self.assertFalse(preflight.audit()["ready"])
            facts.assert_called_once_with({}, "ethernet")
            identity.assert_not_called()
        with patch.object(preflight.sys, "platform", "darwin"), patch.object(preflight, "command", return_value=SimpleNamespace(stdout="")), patch.object(preflight, "network_facts", side_effect=[network, {"ready": False, "interface": "utun1", "ipv4": []}]), patch.object(preflight, "public_identity", return_value={"ready": True}):
            report = preflight.audit(transport="wifi")
        self.assertFalse(report["ready"])
        self.assertFalse(report["network"]["route_stable"])

    def test_wifi_unlock_gate_still_requires_callback_port_free(self):
        network = {"ready": True, "interface": "en0", "ipv4": ["192.168.31.20"]}
        with patch.object(preflight.sys, "platform", "darwin"), patch.object(preflight, "command", side_effect=[SimpleNamespace(stdout=""), SimpleNamespace(stdout="cOtherListener\n")]), patch.object(preflight, "network_facts", side_effect=[dict(network), dict(network)]), patch.object(preflight, "public_identity", return_value={"ready": True}):
            report = preflight.audit(transport="wifi")
        self.assertFalse(report["ready"])
        self.assertFalse(report["callback_tcp_8080_free"])

    def test_cli_wifi_alias_is_explicit_and_default_stays_ethernet(self):
        for args, expected in (([], {}), (["--transport", "wifi"], {"transport": "wifi"}), (["--allow-wifi"], {"transport": "wifi"})):
            with self.subTest(args=args), patch.object(preflight.sys, "argv", ["preflight_router.py"] + args), patch.object(preflight, "audit", return_value={"ready": True}) as audit, patch.object(preflight.sys, "stdout", new=io.StringIO()):
                self.assertEqual(preflight.main(), 0)
            audit.assert_called_once_with(**expected)

    def test_exact_public_model_version_and_initialized_state_are_required(self):
        data = {"code": 0, "hardware": "RD23", "romversion": "1.0.90", "inited": 1, "routerId": "PRIVATE-ID", "password": "PRIVATE-PASSWORD"}
        result = preflight.identity_from_public_info(data)
        self.assertTrue(result["ready"])
        self.assertNotIn("PRIVATE", json.dumps(result))
        for key, value in (("hardware", "RD03v2"), ("romversion", "1.0.76"), ("inited", 0), ("code", 1)):
            self.assertFalse(preflight.identity_from_public_info({**data, key: value})["ready"])

    def test_route_parser_does_not_output_mac_or_gateway_identifiers(self):
        text = "gateway: aa:bb:cc:dd:ee:ff\n interface: en7\n flags: <UP,HOST,LLINFO>\n"
        result = preflight.parse_route(text)
        self.assertEqual(set(result), {"interface", "flags"})
        self.assertNotIn("aa:bb", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
