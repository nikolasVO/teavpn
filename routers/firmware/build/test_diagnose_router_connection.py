"""Focused offline tests for diagnostic privacy, direct routes and SSH pinning."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

import diagnose_router_connection as diagnostic

IFCONFIG = "en0: flags=8863\n\tether aa:bb:cc:dd:ee:ff\n\tinet 192.168.1.252 netmask 0xffffff00\n\tstatus: active\nutun9: flags=8051\n\tinet 10.8.0.2 netmask 0xffffffff\n"
ROUTE = "destination: 192.168.1.1\ngateway: aa:bb:cc:dd:ee:ff\ninterface: en0\nflags: <UP,HOST,DONE,LLINFO>\n"


class DiagnosticTests(unittest.TestCase):
    def test_snapshot_parsers_keep_only_ipv4_route_and_dhcp_values(self):
        interfaces = diagnostic.parse_interfaces(IFCONFIG)
        route = diagnostic.parse_route(ROUTE)
        dhcp = diagnostic.parse_dhcp("chaddr = aa:bb:cc:dd:ee:ff\nyiaddr = 192.168.1.252\nserver_identifier (ip): 192.168.1.1\nrouter (ip_mult): {192.168.1.1}\nsubnet_mask (ip): 255.255.255.0\n")
        self.assertTrue(diagnostic.direct_route("192.168.1.1", route, interfaces))
        self.assertEqual(dhcp["server_identifier"], "192.168.1.1")
        self.assertNotIn("aa:bb", json.dumps([interfaces, route, dhcp]))
        for change in ({"interface": "utun9"}, {"flags": ["UP", "GATEWAY"]}, {"flags": []}):
            self.assertFalse(diagnostic.direct_route("192.168.1.1", {**route, **change}, interfaces))
        self.assertFalse(diagnostic.direct_route("192.168.32.1", route, interfaces))

    def test_tunnel_route_never_connects_or_reads_password(self):
        with patch.object(diagnostic.socket, "create_connection") as connect, patch.object(diagnostic, "read_password") as password:
            result = diagnostic.ssh_probe("192.168.32.1", {"interface": "utun9", "flags": ["UP"]}, diagnostic.parse_interfaces(IFCONFIG), Path("pin"), Path("card"))
        self.assertFalse(result["attempted"])
        connect.assert_not_called()
        password.assert_not_called()

    def test_home_router_key_mismatch_prevents_authentication(self):
        key = b"synthetic-pilot-key"
        fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(key).digest()).decode().rstrip("=")
        pin = {"host": diagnostic.HOST, "fingerprint": fingerprint, "factory_sha256": diagnostic.FACTORY_SHA256,
               "physical_factory_bytes_match_verified_backup": True}
        transport = Mock()
        transport.get_remote_server_key.return_value.asbytes.return_value = b"different-home-router"
        paramiko = types.SimpleNamespace(Transport=Mock(return_value=transport))
        with patch.object(diagnostic, "FINAL_FINGERPRINT", fingerprint), patch.object(diagnostic, "read_json", return_value=pin), patch.object(diagnostic.socket, "create_connection"), patch.dict(sys.modules, {"paramiko": paramiko}), patch.object(diagnostic, "read_password") as password:
            result = diagnostic.ssh_probe("192.168.1.1", diagnostic.parse_route(ROUTE), diagnostic.parse_interfaces(IFCONFIG), Path("pin"), Path("card"))
        self.assertFalse(result["pilot_key_matches"])
        password.assert_not_called()
        transport.auth_password.assert_not_called()
        transport.close.assert_called_once()

    def test_router_facts_sanitize_logs_and_never_request_wifi_or_pppoe_credentials(self):
        calls = []
        def run(args, **kwargs):
            calls.append(args)
            value = ""
            if args == ["ubus", "call", "system", "board"]:
                value = json.dumps({"board_name": "xiaomi,mi-router-ax3000t", "rootfs_type": "squashfs", "kernel": "6.12.112", "release": {"version": "25.12.6"}, "serial": "PRIVATE-SERIAL"})
            elif args[0] == "logread":
                value = "Secure first-boot setup incomplete; token=PRIVATE-TOKEN MAC=aa:bb:cc:dd:ee:ff"
            elif args[:3] == ["uci", "-q", "get"]:
                value = {"network.wan.proto": "pppoe", "network.wan.device": "wan", "network.lan.ipaddr": "192.168.32.1", "network.@device[0].name": "br-lan", "network.@device[0].ports": "lan1 lan2 lan3"}.get(args[3], "")
            return subprocess.CompletedProcess(args, 0, value, "PRIVATE-STDERR")
        with patch.object(diagnostic.subprocess, "run", side_effect=run):
            facts = diagnostic.router_facts()
        raw = json.dumps(facts)
        for secret in ("PRIVATE-SERIAL", "PRIVATE-TOKEN", "PRIVATE-STDERR", "aa:bb"):
            self.assertNotIn(secret, raw)
        self.assertEqual(facts["networks"]["wan"]["proto"], "pppoe")
        self.assertIn("bootstrap_incomplete", facts["log_categories"])
        self.assertEqual(facts["bridges"][0]["ports"], ["lan1", "lan2", "lan3"])
        self.assertIn("links", facts)
        self.assertFalse(any("wireless" in " ".join(args) or "password" in " ".join(args) or "username" in " ".join(args) for args in calls))
        compile(diagnostic.python_call(diagnostic.router_facts), "remote-diagnostic", "exec")

    def test_http_probe_is_head_only_and_does_not_read_response_body(self):
        connection = Mock()
        connection.getresponse.return_value.status = 200
        with patch.object(diagnostic.http.client, "HTTPConnection", return_value=connection):
            self.assertEqual(diagnostic.http_probe("192.168.1.1"), {"reachable": True, "status": 200})
        connection.request.assert_called_once_with("HEAD", "/teavpn/")
        connection.getresponse.return_value.read.assert_not_called()

    def test_prepare_launcher_is_offline_and_cannot_flash(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(diagnostic, "diagnose") as diagnose:
            output = Path(folder).resolve() / "latest-connection-diagnostics.json"
            self.assertEqual(diagnostic.main(["--prepare-launcher", "--output", str(output)]), 0)
            launcher = output.parent / "Diagnose-Router.command"
            self.assertFalse(launcher.stat().st_mode & 0o077)
            self.assertNotIn("--apply", launcher.read_text())
            diagnose.assert_not_called()


if __name__ == "__main__":
    unittest.main()
