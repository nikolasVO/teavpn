"""Offline tests; shell transactions run against fake commands and sysfs only."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import install_rd23_final as final


class FinalEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.release = self.root / "release"
        self.release.mkdir(mode=0o700)
        self.image = self.release / final.IMAGE_NAME
        self.image.write_bytes(b"final-fixture")
        self.image.chmod(0o600)
        self.size, self.sha = len(b"final-fixture"), hashlib.sha256(b"final-fixture").hexdigest()
        self.metadata = {"images": [{"name": final.IMAGE_NAME, "size": self.size, "sha256": self.sha,
            "role": "teavpn-secure-wifi-sysupgrade"}]}
        self.save()
        for patch in (mock.patch.object(final, "IMAGE_SIZE", self.size),
                      mock.patch.object(final, "IMAGE_SHA256", self.sha),
                      mock.patch.object(final, "check_initial", return_value={"release": self.release})):
            patch.start()
            self.addCleanup(patch.stop)

    def save(self):
        path = self.release / "release.json"
        path.write_text(json.dumps(self.metadata))
        path.chmod(0o600)

    def test_checks_final_hash_and_preserves_initial_backup_validation(self):
        context = final.check_local(self.root / "backup", self.release)
        final.check_initial.assert_called_once_with(self.root / "backup", self.release)
        self.assertEqual(context["image"], self.image)
        self.assertEqual(context["image_md5"], hashlib.md5(b"final-fixture").hexdigest())

    def test_corrupted_final_file_rejected(self):
        self.image.write_bytes(b"corrupt")
        with self.assertRaisesRegex(final.InstallFailure, "final_image_readback_failed"):
            final.check_local(self.root, self.release)

    def test_initial_role_cannot_be_flushed_as_final(self):
        self.metadata["images"][0]["role"] = "teavpn-secure-wifi-initial-install"
        self.save()
        with self.assertRaises(final.InstallFailure):
            final.check_local(self.root, self.release)

    def test_symlink_final_image_rejected(self):
        source = self.release / "other.bin"
        self.image.rename(source)
        self.image.symlink_to(source)
        with self.assertRaises(final.InstallFailure):
            final.check_local(self.root, self.release)

    def test_default_check_is_local_only(self):
        with mock.patch.object(final, "direct_wifi_ready") as network, mock.patch.object(final, "install") as install:
            with mock.patch("builtins.print"):
                self.assertEqual(final.main(["--backup-dir", str(self.root), "--release-dir", str(self.release)]), 0)
            network.assert_not_called()
            install.assert_not_called()


def good_board():
    return {"board_name": final.BOARD, "kernel": "6.12.112", "rootfs_type": "initramfs",
        "release": {"version": "25.12.6", "target": "mediatek/filogic"}}


class RuntimeIdentityTests(unittest.TestCase):
    def test_exact_initramfs_board_accepted(self):
        final.check_board(good_board())

    def test_final_squashfs_or_different_board_kernel_version_rejected(self):
        for field, value in (("rootfs_type", "squashfs"), ("board_name", "other"), ("kernel", "6.6.1")):
            with self.subTest(field=field):
                data = good_board()
                data[field] = value
                with self.assertRaises(final.InstallFailure):
                    final.check_board(data)
        for field, value in (("version", "25.12.5"), ("target", "mediatek/other")):
            data = good_board()
            data["release"][field] = value
            with self.assertRaises(final.InstallFailure):
                final.check_board(data)

    def test_requires_an_active_radio(self):
        final.check_wifi({"radio0": {"up": True, "disabled": False}})
        for value in ({}, {"radio0": {"up": False}}, {"radio0": {"up": True, "disabled": True}}):
            with self.assertRaises(final.InstallFailure):
                final.check_wifi(value)

    def test_direct_wifi_accepts_only_new_subnet_and_no_gateway(self):
        ports = {"en0": "Wi-Fi"}
        route = {"interface": "en0", "flags": "<UP,HOST,DONE,LLINFO>"}
        text = "inet 192.168.32.92 netmask 0xffffff00\nstatus: active\n"
        self.assertTrue(final.evaluate_network(ports, route, text))
        self.assertFalse(final.evaluate_network(ports, {**route, "flags": "<UP,GATEWAY>"}, text))
        self.assertFalse(final.evaluate_network(ports, route, text.replace("32.92", "31.92")))
        self.assertFalse(final.evaluate_network({"en0": "Ethernet"}, route, text))

    def test_wrong_key_rejected_without_creating_trust_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            session = mock.Mock()
            session.hostkey.return_value = (b"untrusted", 6)
            with self.assertRaisesRegex(final.InstallFailure, "initial_stage_hostkey_failed"):
                final.verify_hostkey(session, Path(temporary))
            self.assertEqual(list(Path(temporary).iterdir()), [])

    def test_correct_pinned_key_stored_separately_and_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            session = mock.Mock()
            key = b"test-ed25519-key"
            session.hostkey.return_value = (key, 6)
            fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(key).digest()).decode().rstrip("=")
            with mock.patch.object(final, "FINGERPRINT", fingerprint):
                final.verify_hostkey(session, root)
                path = root / "ssh-initial-openwrt-hostkey-pin.json"
                self.assertEqual(json.loads(path.read_text())["host"], "192.168.32.1")
                data = json.loads(path.read_text())
                data["fingerprint"] = "changed"
                path.write_text(json.dumps(data))
                with self.assertRaises(final.InstallFailure):
                    final.verify_hostkey(session, root)


class FinalTransactionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.bin, self.job = self.root / "bin", self.root / "job"
        self.bin.mkdir()
        self.job.mkdir()
        self.events = self.root / "events"
        self.env = {**os.environ, "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
            "FAKE_EVENTS": str(self.events), "FAKE_ROOT": str(self.root)}
        self.command("ubus", '/bin/cat "$FAKE_ROOT/board.json"')
        self.command("wifi", '/bin/cat "$FAKE_ROOT/wifi.json"')
        self.command("sleep", ':')
        self.command("sync", ':')
        self.command("sha256sum", 'printf "' + "a" * 64 + '  %s\\n" "$1"')
        self.command("md5sum", 'printf "' + "b" * 32 + '  %s\\n" "$1"')
        self.command("sysupgrade", '''printf 'SYSUPGRADE:%s\\n' "$*" >> "$FAKE_EVENTS"
case "$1" in
-T) test "${FAIL_COMPATIBILITY:-0}" = 0;;
-n) test "${FAIL_UPGRADE:-0}" = 0;;
*) exit 90;; esac''')
        path = self.bin / "jsonfilter"
        path.write_text("#!" + sys.executable + '''
import json, sys
data=json.load(sys.stdin)
expression=sys.argv[2]
if expression == '@.*.up':
    for radio in data.values():
        print(json.dumps(radio.get('up')))
else:
    for field in expression[2:].split('.'):
        data=data[field]
    print(data)
''')
        path.chmod(0o700)
        (self.root / "board.json").write_text(json.dumps(good_board()))
        (self.root / "wifi.json").write_text(json.dumps({"radio0": {"up": True}}))
        self.mtd_raw = ("dev: size erasesize name\n" + "\n".join(
            f'mtd{i}: {size:08x} 00020000 "{name}"' for i, (name, size, _) in enumerate(final.MTD_LAYOUT)) + "\n").encode()
        self.write("proc/mtd", self.mtd_raw)
        self.table = final.validate_mtd(self.mtd_raw)
        for index, (name, size, offset) in enumerate(final.MTD_LAYOUT):
            for key, value in (("name", name), ("size", size), ("offset", offset), ("erasesize", 131072)):
                self.write(f"sys/class/mtd/mtd{index}/{key}", str(value).encode())
        (self.job / "final.bin").write_bytes(b"x" * 16)
        self.context = {"image_md5": "b" * 32}

    def command(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o700)

    def write(self, relative, data):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def script(self):
        with mock.patch.object(final, "IMAGE_SIZE", 16), mock.patch.object(final, "IMAGE_SHA256", "a" * 64):
            script = final.transaction_script(self.context, self.mtd_raw, self.table, str(self.job))
        return script.replace("/sys/class", str(self.root / "sys/class")).replace("/proc/mtd", str(self.root / "proc/mtd")).replace("/sbin/sysupgrade", str(self.bin / "sysupgrade"))

    def run_script(self):
        return subprocess.run(["/bin/sh", "-c", self.script()], env=self.env, capture_output=True, timeout=10)

    def event_text(self):
        return self.events.read_text() if self.events.exists() else ""

    def test_sysupgrade_test_must_precede_only_nonpreserving_install(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = self.event_text().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("SYSUPGRADE:-T "))
        self.assertTrue(lines[1].startswith("SYSUPGRADE:-n "))
        self.assertNotIn("ubiformat", self.script())
        self.assertNotIn(" -F", self.script())
        self.assertEqual((self.job / "status").read_text(), "RETURNED\n")

    def test_failed_compatibility_never_starts_install(self):
        self.env["FAIL_COMPATIBILITY"] = "1"
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertNotIn("SYSUPGRADE:-n", self.event_text())
        self.assertEqual((self.job / "status").read_text(), "FAILED:COMPATIBILITY\n")

    def test_runtime_squashfs_blocks_repeated_final_install(self):
        data = good_board()
        data["rootfs_type"] = "squashfs"
        (self.root / "board.json").write_text(json.dumps(data))
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual(self.event_text(), "")

    def test_changed_mtd_offset_or_no_radio_blocks_upgrade(self):
        path = self.root / "sys/class/mtd/mtd9/offset"
        path.write_text("0")
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual(self.event_text(), "")
        path.write_text("41943040")
        (self.root / "wifi.json").write_text('{"radio0":{"up":false}}')
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual(self.event_text(), "")

    def test_corrupt_image_digest_stops_before_compatibility(self):
        self.context["image_md5"] = "c" * 32
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual(self.event_text(), "")
        self.assertEqual((self.job / "status").read_text(), "FAILED:IMAGE\n")

    def test_sysupgrade_returning_error_is_recorded_as_failed(self):
        self.env["FAIL_UPGRADE"] = "1"
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual((self.job / "status").read_text(), "FAILED:SYSUPGRADE\n")

    def test_changed_partition_table_is_rejected(self):
        with self.assertRaises(final.InstallFailure):
            final.validate_mtd(self.mtd_raw.replace(b'"ubi_kernel"', b'"ubi1"'))

    def test_connection_loss_does_not_retry_or_claim_completion(self):
        with mock.patch.object(final, "remote", side_effect=OSError("disconnect")) as remote:
            self.assertEqual(final.poll_status(object(), "/tmp/teavpn-final.test"), "UNKNOWN")
            self.assertEqual(remote.call_count, 1)
        with mock.patch.object(final, "remote", return_value=b"UPGRADING\n"):
            self.assertEqual(final.poll_status(object(), "/tmp/teavpn-final.test"), "UPGRADING")


if __name__ == "__main__":
    unittest.main()
