"""Offline reflash gates; no test can contact or flash a real router."""
import base64
import hashlib
import io
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tarfile
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

import reflash_pilot as reflash


def board():
    return {"board_name": reflash.BOARD, "rootfs_type": "squashfs", "kernel": "6.12.112",
            "release": {"version": "25.12.6", "target": "mediatek/filogic"}}


def mtd():
    return ("dev: size erasesize name\n" + "\n".join(f'mtd{i}: {size:08x} 00020000 "{name}"'
            for i, (name, size, _) in enumerate(reflash.MTD_LAYOUT)) + "\n").encode()


class ReflashTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.write("etc/teavpn/device.json", json.dumps({"id": reflash.DEVICE_ID, "access_token": "synthetic-secret"}).encode())
        self.write("etc/teavpn/settings.json", b'{"enabled":false,"country":"nl","allow_vpn_direct":true}')
        self.write("etc/teavpn/fleet.json", b'{"agent_token":"synthetic-management"}')
        self.write("etc/teavpn/fleet-jobs.json", b'{"job-one":"done"}')
        self.write("etc/dropbear/dropbear_ed25519_host_key", b"synthetic-host-key")

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(0o600)
        return path

    def test_whitelist_preserves_binding_hostkey_fleet_and_resets_only_vpn_flags(self):
        original = (self.root / "etc/teavpn/settings.json").read_bytes()
        value = reflash.snapshot(reflash.DEVICE_ID, str(self.root))
        archive = reflash.preservation_archive(value)
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as reader:
            self.assertEqual(set(reader.getnames()), set(reflash.PRESERVED) | {"etc/dropbear/dropbear_ed25519_host_key"})
            self.assertTrue(all(item.mode == 0o600 and item.uid == item.gid == 0 and item.isfile() for item in reader.getmembers()))
            settings = json.load(reader.extractfile("etc/teavpn/settings.json"))
            self.assertEqual(settings, {"enabled": True, "country": "nl", "allow_vpn_direct": False})
            self.assertEqual(json.load(reader.extractfile("etc/teavpn/device.json"))["access_token"], "synthetic-secret")
        self.assertEqual((self.root / "etc/teavpn/settings.json").read_bytes(), original)

    def test_wrong_binding_symlink_and_missing_hostkeys_rejected(self):
        with self.assertRaisesRegex(ValueError, "wrong_pilot_binding"):
            reflash.snapshot("other", str(self.root))
        key = self.root / "etc/dropbear/dropbear_ed25519_host_key"
        key.unlink()
        with self.assertRaisesRegex(ValueError, "missing_preserved_hostkeys"):
            reflash.snapshot(reflash.DEVICE_ID, str(self.root))
        key.symlink_to(self.root / "etc/teavpn/settings.json")
        with self.assertRaisesRegex(ValueError, "preservation_symlink"):
            reflash.snapshot(reflash.DEVICE_ID, str(self.root))

    def test_network_config_bootstrap_markers_and_traversal_cannot_enter_archive(self):
        for name in ("etc/config/network", "etc/teavpn/bootstrap-applied", "../etc/shadow"):
            value = reflash.snapshot(reflash.DEVICE_ID, str(self.root))
            value["files"][name] = {"data": base64.b64encode(b"unwanted").decode(), "sha256": hashlib.sha256(b"unwanted").hexdigest()}
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "preservation_path_forbidden"):
                reflash.preservation_archive(value)

    def test_exact_installed_board_and_layout_required(self):
        reflash.validate_board(board())
        reflash.validate_mtd(mtd())
        for field, value in (("board_name", "other"), ("rootfs_type", "initramfs"), ("kernel", "6.6.1")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                reflash.validate_board({**board(), field: value})
        with self.assertRaises(ValueError):
            reflash.validate_mtd(mtd().replace(b'"Factory"', b'"other"'))

    def test_default_cli_checks_locally_without_connecting_or_waiting(self):
        with patch.object(reflash, "load_bundle", return_value={}), patch.object(reflash, "apply") as apply, patch.object(reflash, "pinned_connect") as connect, patch.object(reflash, "wait_for_router") as wait:
            self.assertEqual(reflash.main(["--bundle", str(self.root)]), 0)
        apply.assert_not_called()
        connect.assert_not_called()
        wait.assert_not_called()

    def test_snapshot_serializer_runs_in_fresh_offline_interpreter(self):
        result = subprocess.run([sys.executable, "-"], input=reflash.python_call(reflash.snapshot, reflash.DEVICE_ID, str(self.root)), capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        value = json.loads(result.stdout)
        self.assertIn("etc/teavpn/device.json", value["files"])

    def test_repeat_apply_refused_before_connecting(self):
        self.write("run-state.json", b'{"stage":"launch_pending"}')
        with patch.object(reflash, "pinned_connect") as connect, self.assertRaisesRegex(ValueError, "already_staged"):
            reflash.apply(self.root, {}, Path("pin"), Path("card"))
        connect.assert_not_called()

    def test_pin_checked_before_credentials_or_route(self):
        pin = self.write("pin.json", json.dumps({"fingerprint": "other"}).encode())
        with patch.object(reflash, "connect") as connect, patch.object(reflash, "direct_network") as route:
            with self.assertRaisesRegex(ValueError, "final_pilot_pin_required"):
                reflash.pinned_connect(pin, Path("card"))
        connect.assert_not_called()
        route.assert_not_called()

    def test_prepare_launchers_are_offline_private_and_need_no_extra_confirmation(self):
        image = {"name": "fixture-squashfs-sysupgrade.bin", "sha256": "a" * 64, "size": 2 * 1024 * 1024}
        self.write("release/release.json", b"{}")
        with patch.object(reflash, "verify_release", return_value=({"profile_id": "b" * 16}, image)), patch.object(reflash, "verify_backup", return_value="c" * 64), patch.object(reflash, "load_bundle", return_value={}):
            reflash.prepare(self.root / "bundle", self.root / "release", self.root / "backup")
        launcher = self.root / "bundle/Reflash-Router.command"
        text = launcher.read_text()
        self.assertIn("--apply --wait-for-router 600", text)
        self.assertNotIn("INSTALL TEAVPN", text)
        self.assertFalse(launcher.stat().st_mode & 0o077)

    def test_vpn_subnet_never_allowed_for_apply_or_arbitrary_other_hosts(self):
        for host, postboot in ((reflash.VPN_HOST, False), ("192.168.1.1", True), ("192.168.34.1", True)):
            with self.subTest(host=host, postboot=postboot), patch.object(reflash, "read_json") as read:
                with self.assertRaisesRegex(ValueError, "pilot_target_address_forbidden"):
                    reflash.pinned_connect(Path("pin"), Path("card"), host, postboot)
            read.assert_not_called()

    def test_postboot_vpn_subnet_retains_exact_pin_before_reading_password(self):
        transport = Mock()
        key = b"synthetic-preserved-key"
        transport.get_remote_server_key.return_value.asbytes.return_value = key
        fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(key).digest()).decode().rstrip("=")
        pin = self.write("pin.json", json.dumps({"host": reflash.HOST, "fingerprint": fingerprint,
            "factory_sha256": reflash.FACTORY_SHA256, "physical_factory_bytes_match_verified_backup": True}).encode())
        paramiko = types.SimpleNamespace(Transport=Mock(return_value=transport))
        with patch.object(reflash, "FINAL_FINGERPRINT", fingerprint), patch.object(reflash, "direct_network") as route, patch.object(reflash.socket, "create_connection") as connection, patch.object(reflash, "read_password", return_value="synthetic-password") as password, patch.dict(sys.modules, {"paramiko": paramiko}):
            self.assertIs(reflash.pinned_connect(pin, Path("card"), reflash.VPN_HOST, True), transport)
            route.assert_called_once_with(reflash.VPN_HOST)
            connection.assert_called_once_with((reflash.VPN_HOST, 22), timeout=8)
            password.assert_called_once()
            transport.auth_password.assert_called_once_with("root", "synthetic-password")
            transport.reset_mock()
            password.reset_mock()
            transport.get_remote_server_key.return_value.asbytes.return_value = b"untrusted-key"
            with self.assertRaisesRegex(ValueError, "postboot_ssh_hostkey_changed"):
                reflash.pinned_connect(pin, Path("card"), reflash.VPN_HOST, True)
            password.assert_not_called()
            transport.auth_password.assert_not_called()
            transport.close.assert_called_once()

    def test_waiter_reports_wrong_subnet_then_returns_vpn_alias_for_check_only(self):
        with patch.object(reflash, "reachable_host", side_effect=[None, reflash.VPN_HOST]) as reachable, patch.object(reflash, "local_ipv4_addresses", return_value="en0 192.168.1.252"), patch.object(reflash.time, "sleep"), patch("builtins.print") as printer:
            self.assertEqual(reflash.wait_for_router(30, postboot=True), reflash.VPN_HOST)
        self.assertTrue(all(call.args == (True,) for call in reachable.call_args_list))
        text = " ".join(call.args[0] for call in printer.call_args_list)
        for expected in ("192.168.1.252", "tea_5", "teavpn_5", "192.168.32.x", "192.168.33.x"):
            self.assertIn(expected, text)
        with patch.object(reflash, "direct_network", side_effect=ValueError("wrong route")) as route:
            self.assertIsNone(reflash.reachable_host(postboot=False))
        route.assert_called_once_with(reflash.HOST)

    def test_mac_ipv4_readout_omits_inactive_and_vpn_interfaces(self):
        text = "en0: flags=8863\n\tinet 192.168.1.252 netmask 0xffffff00\n\tstatus: active\nen1: flags=8863\n\tinet 192.168.32.4 netmask 0xffffff00\n\tstatus: inactive\nutun2: flags=8863\n\tinet 10.0.0.4 netmask 0xffffff00\n\tstatus: active\n"
        with patch.object(reflash.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, text)):
            self.assertEqual(reflash.local_ipv4_addresses(), "en0 192.168.1.252")

    def test_readonly_postboot_uses_alias_and_cannot_reuse_old_success(self):
        self.write("run-state.json", b'{"stage":"verified","preserved":{}}')
        transport = Mock()
        result = {"retained_identity": True, "three_networks": True, "wan_up": False}
        with patch.object(reflash, "reachable_host", return_value=reflash.VPN_HOST), patch.object(reflash, "pinned_connect", return_value=transport) as connect, patch.object(reflash, "remote", side_effect=[json.dumps(board()).encode(), json.dumps(result).encode()]) as remote, patch.object(reflash, "apply") as apply:
            self.assertEqual(reflash.verify_postboot(self.root, Path("pin"), Path("card")), 2)
        connect.assert_called_once_with(Path("pin"), Path("card"), reflash.VPN_HOST, postboot=True)
        self.assertEqual([call.args[1] for call in remote.call_args_list], ["ubus call system board", "/usr/bin/python3 -"])
        self.assertEqual(json.loads((self.root / "postboot-result.json").read_text())["checked_via"], reflash.VPN_HOST)
        apply.assert_not_called()


class DetachedGates(ReflashTests):
    def setUp(self):
        super().setUp()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.job = self.root / "job"
        self.job.mkdir()
        self.write("proc/mtd", mtd())
        self.write("board.json", json.dumps(board()).encode())
        self.factory = b"synthetic-factory"
        self.write("dev/mtd3", self.factory)
        for index, (name, size, offset) in enumerate(reflash.MTD_LAYOUT):
            for field, value in (("name", name), ("size", size), ("offset", offset), ("erasesize", 131072)):
                self.write(f"sys/class/mtd/mtd{index}/{field}", str(value).encode())
        self.image = b"synthetic-image"
        self.plan = {"image": {"sha256": hashlib.sha256(self.image).hexdigest(), "size": len(self.image)}}
        self.value = reflash.snapshot(reflash.DEVICE_ID, str(self.root))
        self.archive = reflash.preservation_archive(self.value)
        self.write("job/image.bin", self.image)
        self.write("job/preserve.tar.gz", self.archive)
        self.command("ubus", "cat " + shlex.quote(str(self.root / "board.json")))
        self.command("sysupgrade", "printf '%s\\n' \"$*\" >> " + shlex.quote(str(self.root / "events")))
        self.command("sleep", ":")
        self.command("sync", ":")
        self.command("jsonfilter", "exec " + shlex.quote(sys.executable) + " " + shlex.quote(str(self.root / "jsonfilter.py")) + ' "$@"')
        self.write("jsonfilter.py", b"import json,sys\nv=json.load(sys.stdin)\nfor k in sys.argv[2][2:].split('.'):\n v=v[k]\nprint(v)\n")
        self.command("sha256sum", "exec " + shlex.quote(sys.executable) + " " + shlex.quote(str(self.root / "hash.py")) + ' "$@"')
        self.write("hash.py", b"import hashlib,sys\nprint(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest()+'  '+sys.argv[1])\n")

    def command(self, name, text):
        path = self.bin / name
        path.write_text("#!/bin/sh\nset -eu\n" + text + "\n")
        path.chmod(0o700)

    def run_transaction(self):
        with patch.object(reflash, "FACTORY_SHA256", hashlib.sha256(self.factory).hexdigest()):
            script = reflash.transaction_script(self.plan, mtd(), str(self.job), self.value, hashlib.sha256(self.archive).hexdigest())
        for name in ("/sys/class/mtd/", "/proc/mtd", "/dev/mtd3", "/etc/teavpn/", "/etc/dropbear/"):
            script = script.replace(name, str(self.root) + name)
        script = script.replace("/sbin/sysupgrade", str(self.bin / "sysupgrade"))
        # Shell PATH gets fake service commands, never host service commands.
        return subprocess.run(["/bin/sh", "-c", script], env={"PATH": str(self.bin) + ":/usr/bin:/bin"}, capture_output=True)

    def test_compatibility_then_clean_whitelist_upgrade_and_return_is_failure(self):
        result = self.run_transaction()
        self.assertNotEqual(result.returncode, 0)
        events = (self.root / "events").read_text().splitlines()
        self.assertEqual(events, [f"-T -f {self.job}/preserve.tar.gz {self.job}/image.bin", f"-n -f {self.job}/preserve.tar.gz {self.job}/image.bin"])
        self.assertNotEqual((self.job / "status").read_text().strip(), "UPGRADING")

    def test_tampered_image_archive_identity_factory_and_board_never_upgrade(self):
        for target, raw in (("job/image.bin", b"tampered"), ("job/preserve.tar.gz", b"tampered"),
                            ("etc/teavpn/device.json", b"tampered"), ("dev/mtd3", b"wrong-physical-router"),
                            ("board.json", json.dumps({**board(), "rootfs_type": "initramfs"}).encode())):
            path = self.root / target
            original = path.read_bytes()
            path.write_bytes(raw)
            with self.subTest(target=target):
                self.assertNotEqual(self.run_transaction().returncode, 0)
                self.assertFalse((self.root / "events").exists())
            path.write_bytes(original)


if __name__ == "__main__":
    unittest.main()
