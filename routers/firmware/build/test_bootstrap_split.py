"""Execute the complete first-boot shell against disposable UCI/tool fixtures.

Native UCI/radio verification remains in smoke_wifi_bootstrap.py. These tests
also run on macOS, without a Docker daemon or access to a physical router.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import wifi_profile


class SplitBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.etc = self.root / "etc"
        (self.etc / "teavpn").mkdir(parents=True)
        (self.etc / "shadow").write_text("root::20000:1:99999:7:::\nother:*:12345:2:88888:6:::\n")
        self.profile = {"version": 1, "profile_id": "0123456789abcdef", "ssid": "teavpn_5",
                        "psk": "Public-Fixture-Wifi-123", "root_password_hash": "$6$rounds=100000$salt$" + "A" * 86,
                        "lan_ip": "192.168.32.1", "country": "RU"}
        self.profile_path = self.etc / "teavpn/bootstrap.json"
        self.profile_path.write_text(json.dumps(self.profile))
        self.state_path = self.root / "uci.json"
        self.state_path.write_text(json.dumps({"wireless.radio0": "wifi-device", "wireless.radio0.band": "2g",
                                              "wireless.radio1": "wifi-device", "wireless.radio1.band": "5g",
                                              "wireless.legacy_ap": "wifi-iface", "wireless.legacy_ap.disabled": "0"}))
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.tool("uci", '''import json, os, sys
from pathlib import Path
p = Path(os.environ['TEST_UCI_STATE']); state = json.loads(p.read_text())
args = [a for a in sys.argv[1:] if a != '-q']; action = args[0]
if action == 'batch': sys.stdin.read(); sys.exit(0)
key = args[1]
if action == 'get':
    if key not in state: sys.exit(1)
    value = state[key]; print(' '.join(value) if isinstance(value, list) else value); sys.exit(0)
if action == 'delete':
    present = key in state
    state = {k: v for k, v in state.items() if k != key and not k.startswith(key + '.')}
    p.write_text(json.dumps(state)); sys.exit(0 if present else 1)
if action in ('set', 'add_list'):
    key, value = key.split('=', 1)
    if action == 'set': state[key] = value
    else: state.setdefault(key, []).append(value)
if action == 'commit' and key == os.environ.get('TEST_FAIL_COMMIT'): sys.exit(73)
p.write_text(json.dumps(state))
''')
        self.tool("jsonfilter", '''import json, sys
args = sys.argv[1:]
data = json.load(open(args[args.index('-i') + 1])); value = data[args[args.index('-e') + 1][2:]]
print(value)
''')
        self.tool("logger", "")
        functions = self.root / "functions.sh"
        functions.write_text('''config_load() { :; }
config_foreach() {
    case "$2" in
        wifi-device) "$1" radio0; "$1" radio1 ;;
        wifi-iface) "$1" legacy_ap ;;
    esac
}
''')
        source = Path(wifi_profile.__file__).with_name("bootstrap.sh").read_text()
        source = source.replace("/etc/", str(self.etc) + "/")
        source = source.replace("/lib/functions.sh", str(functions))
        self.hook_path = self.root / "bootstrap.sh"
        self.hook_path.write_text(source)
        self.hook_path.chmod(0o755)

    def tool(self, name, body):
        path = self.bin / name
        path.write_text("#!" + sys.executable + "\n" + body)
        path.chmod(0o755)

    def run_hook(self, **changes):
        result = subprocess.run(["/bin/sh", str(self.hook_path)], capture_output=True, text=True,
                                env={**os.environ, "PATH": str(self.bin) + ":" + os.environ.get("PATH", ""),
                                     "TEST_UCI_STATE": str(self.state_path), **changes}, timeout=30)
        for secret in (self.profile["psk"], self.profile["root_password_hash"]):
            if secret:
                self.assertNotIn(secret, result.stdout + result.stderr)
        return result.returncode, json.loads(self.state_path.read_text())

    def test_full_boot_creates_three_correct_bands_and_routes_and_preserves_later_custom_settings(self):
        code, state = self.run_hook()
        self.assertEqual(code, 0)
        for section, radio, network, ssid in (("teavpn_setup_5g", "radio1", "teavpn", "teavpn_5"),
                                             ("teavpn_direct_5g", "radio1", "lan", "tea_5"),
                                             ("teavpn_setup_2g", "radio0", "lan", "tea_2.4")):
            prefix = "wireless." + section + "."
            self.assertEqual([state[prefix + key] for key in ("device", "network", "ssid", "disabled")],
                             [radio, network, ssid, "0"])
            self.assertEqual(state[prefix + "key"], self.profile["psk"])
            self.assertEqual(state[prefix + "encryption"], "psk2+ccmp")
        self.assertEqual(state["wireless.legacy_ap.disabled"], "1")
        self.assertEqual(state["network.teavpn.ipaddr"], "192.168.33.1")
        self.assertEqual(state["dhcp.teavpn.dhcp_option"], ["6,192.168.33.1"])
        self.assertEqual(state["firewall.teavpn_zone.forward"], "REJECT")
        self.assertNotIn("firewall.teavpn_wan", state)
        state["wireless.teavpn_direct_5g.ssid"] = "My custom ordinary network"
        self.state_path.write_text(json.dumps(state))
        original = self.state_path.read_bytes()
        self.assertEqual(self.run_hook()[0], 0)
        self.assertEqual(self.state_path.read_bytes(), original)

    def test_explicit_open_wifi_still_protects_admin_and_a_commit_failure_disables_all_three_aps(self):
        self.profile["psk"] = ""
        self.profile_path.write_text(json.dumps(self.profile))
        code, state = self.run_hook(TEST_FAIL_COMMIT="firewall")
        self.assertNotEqual(code, 0)
        for section in ("teavpn_setup_5g", "teavpn_direct_5g", "teavpn_setup_2g"):
            prefix = "wireless." + section + "."
            self.assertEqual(state[prefix + "disabled"], "1")
            self.assertEqual(state[prefix + "encryption"], "none")
            self.assertNotIn(prefix + "key", state)
        self.assertIn("root:" + self.profile["root_password_hash"] + ":", (self.etc / "shadow").read_text())
        self.assertFalse((self.etc / "teavpn/bootstrap-applied").exists())
        code, state = self.run_hook()
        self.assertEqual(code, 0)
        self.assertEqual(state["wireless.teavpn_direct_5g.disabled"], "0")

    def test_final_defaults_leave_generic_image_wired_and_secure_personalized_image_before_migration(self):
        receipt = self.root / "migration-started"
        fleet_receipt = self.root / "fleet-enabled"
        helper = self.root / "networking.py"
        helper.write_text("from pathlib import Path\n"
                          "assert Path(" + repr(str(self.etc / "teavpn/bootstrap-applied")) + ").exists()\n"
                          "assert Path(" + repr(str(self.etc / "shadow")) + ").read_text().startswith('root:$6$')\n"
                          "Path(" + repr(str(receipt)) + ").write_text('secure')\n")
        hook = Path(wifi_profile.__file__).parents[1] / "package/files/etc/uci-defaults/90-teavpn"
        source = hook.read_text().replace("/etc/teavpn/bootstrap.json", str(self.profile_path))
        source = source.replace("/usr/lib/teavpn/bootstrap.sh", str(self.hook_path))
        source = source.replace("/usr/bin/python3", sys.executable).replace("/usr/lib/teavpn/networking.py", str(helper))
        source = source.replace("/etc/init.d/teavpn enable", "true")
        source = source.replace("/etc/teavpn/fleet.json", str(self.etc / "teavpn/fleet.json"))
        source = source.replace("/etc/init.d/teavpn-fleet enable", "touch " + str(fleet_receipt))
        final_hook = self.root / "90-teavpn"
        final_hook.write_text(source)
        environment = {**os.environ, "PATH": str(self.bin) + ":" + os.environ.get("PATH", ""),
                       "TEST_UCI_STATE": str(self.state_path)}
        self.profile_path.unlink()
        before = self.state_path.read_bytes()
        generic = subprocess.run(["/bin/sh", str(final_hook)], env=environment, capture_output=True, timeout=30)
        self.assertEqual(generic.returncode, 0)
        self.assertFalse(receipt.exists())
        self.assertFalse(fleet_receipt.exists())
        self.assertEqual(self.state_path.read_bytes(), before)
        self.assertTrue((self.etc / "shadow").read_text().startswith("root::"))
        self.profile_path.write_text(json.dumps(self.profile))
        (self.etc / "teavpn/fleet.json").write_text('{"device_token":"public-fixture-token"}\n')
        personalized = subprocess.run(["/bin/sh", str(final_hook)], env=environment, capture_output=True, timeout=30)
        self.assertEqual(personalized.returncode, 0)
        self.assertEqual(receipt.read_text(), "secure")
        self.assertTrue(fleet_receipt.exists())


if __name__ == "__main__":
    unittest.main()
