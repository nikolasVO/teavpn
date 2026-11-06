"""Local-only installer tests. Fake commands never access network or NAND."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import install_rd23_initial as installer


class LocalEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name).resolve()
        self.backup, self.release = root / "backup", root / "release"
        self.backup.mkdir(mode=0o700)
        self.release.mkdir(mode=0o700)
        small = [(name, 131072) for name, _ in installer.EXPECTED]
        self.patches = [mock.patch.object(installer, "EXPECTED", small),
                        mock.patch.object(installer, "STATIC_HASHES", {}),
                        mock.patch.object(installer, "IMAGE_SIZE", 16),
                        mock.patch.object(installer, "IMAGE_SHA256", hashlib.sha256(b"x" * 16).hexdigest())]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)
        partitions = []
        for entry in installer.expected_table():
            path = self.backup / (entry["device"] + ".bin")
            path.write_bytes(b"b" * entry["size"])
            path.chmod(0o600)
            partitions.append({**entry, "complete": True, "bytes": entry["size"], "file": path.name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "local_readback_sha256_matches": True,
                "remote_hash_matches": True, "remote_hash_algorithm": "md5"})
        self.report = {"target": installer.ROUTER_IP, "model": "RD23", "factory_firmware": "1.0.90",
            "remote_hostkey": installer.FINGERPRINT, "complete": True, "read_only": True,
            "missing_expected_partition_names": [], "partitions": partitions}
        self.metadata = {"bootloader": "xiaomi-stock", "profile": "xiaomi_mi-router-ax3000t",
            "profile_id": installer.PROFILE, "lan_ip": installer.NEW_IP, "ssid": installer.SSID,
            "personalized_private_image": True, "images": [{"name": installer.IMAGE_NAME,
            "role": "teavpn-secure-wifi-initial-install", "size": 16, "sha256": installer.IMAGE_SHA256}]}
        self.save(self.backup / "diagnostics.json", self.report)
        self.save(self.release / "release.json", self.metadata)
        image = self.release / installer.IMAGE_NAME
        image.write_bytes(b"x" * 16)
        image.chmod(0o600)

    def save(self, path, value):
        path.write_text(json.dumps(value))
        path.chmod(0o600)

    def check(self):
        return installer.check_local(self.backup, self.release)

    def test_every_partition_readback_and_initial_image(self):
        result = self.check()
        self.assertEqual(len(result["partition_md5"]), 13)
        self.assertEqual(result["image_md5"], hashlib.md5(b"x" * 16).hexdigest())

    def test_corrupted_backup_is_rejected(self):
        (self.backup / "mtd9.bin").write_bytes(b"z" * 131072)
        with self.assertRaisesRegex(installer.InstallFailure, "backup_readback_failed"):
            self.check()

    def test_wrong_instance_key_is_rejected(self):
        self.report["remote_hostkey"] = "SHA256:other"
        self.save(self.backup / "diagnostics.json", self.report)
        with self.assertRaises(installer.InstallFailure):
            self.check()

    def test_incomplete_backup_and_unverified_partition_rejected(self):
        for field in ("complete", "remote_hash_matches", "local_readback_sha256_matches"):
            with self.subTest(field=field):
                self.report["partitions"][0][field] = False
                self.save(self.backup / "diagnostics.json", self.report)
                with self.assertRaises(installer.InstallFailure):
                    self.check()
                self.report["partitions"][0][field] = True

    def test_final_image_role_cannot_be_used_as_initial(self):
        self.metadata["images"][0]["role"] = "teavpn-secure-wifi-sysupgrade"
        self.save(self.release / "release.json", self.metadata)
        with self.assertRaises(installer.InstallFailure):
            self.check()

    def test_symlinked_file_or_parent_rejected(self):
        alias = self.backup.parent / "alias"
        alias.symlink_to(self.backup, target_is_directory=True)
        with self.assertRaises(installer.InstallFailure):
            installer.check_local(alias, self.release)
        original = self.backup / "mtd0.bin"
        original.rename(self.backup / "other.bin")
        original.symlink_to(self.backup / "other.bin")
        with self.assertRaises(installer.InstallFailure):
            self.check()

    def test_default_check_never_audits_authenticates_or_installs(self):
        with mock.patch.object(installer, "audit") as audit, mock.patch.object(installer, "install") as install:
            with mock.patch("builtins.print"):
                result = installer.main(["--backup-dir", str(self.backup), "--release-dir", str(self.release)])
            self.assertEqual(result, 0)
            audit.assert_not_called()
            install.assert_not_called()


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.job = self.root / "job"
        self.job.mkdir()
        self.nvram = self.root / "nvram"
        self.nvram.mkdir()
        self.events = self.root / "events"
        self.env = {**os.environ, "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
            "FAKE_NVRAM": str(self.nvram), "FAKE_EVENTS": str(self.events)}
        for key, value in installer.FLAGS.items():
            (self.nvram / key).write_text(value)
        self.command("nvram", '''case "$1" in
get) /bin/cat "$FAKE_NVRAM/$2";;
set) printf 'NVRAM:%s\\n' "$2" >> "$FAKE_EVENTS"; key=${2%%=*}; printf '%s' "${2#*=}" > "$FAKE_NVRAM/$key";;
commit) printf 'COMMIT\\n' >> "$FAKE_EVENTS"; test "${FAIL_COMMIT:-0}" = 0;;
*) exit 1;; esac''')
        self.command("ubiformat", 'printf "FLASH:%s\\n" "$*" >> "$FAKE_EVENTS"; test "${FAIL_FLASH:-0}" = 0')
        self.command("reboot", 'printf "REBOOT\\n" >> "$FAKE_EVENTS"')
        self.command("sync", ':')
        self.command("sleep", ':')
        self.command("md5sum", 'printf "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa  %s\\n" "$1"')
        self.mtd_raw = ("dev:    size   erasesize  name\n" + "\n".join(
            f'mtd{i}: {size:08x} 00020000 "{name}"' for i, (name, size) in enumerate(installer.EXPECTED)) + "\n").encode()
        self.write("proc/mtd", self.mtd_raw)
        self.write("proc/cmdline", b"console=ttyS0 firmware=0 rootfstype=squashfs\n")
        for name, value in (("mtd0/type", "nand"), ("mtd0/bad_blocks", "0"),
                            ("mtd9/name", "ubi1"), ("mtd9/size", "35651584"),
                            ("mtd9/erasesize", "131072"), ("mtd9/offset", "41943040")):
            self.write("sys/class/mtd/" + name, value.encode())
        self.write("sys/class/ubi/ubi0/mtd_num", b"8")
        self.write("sys/class/ubi/ubi1/mtd_num", b"10")
        self.context = {"image_md5": "a" * 32, "partition_md5": {"mtd" + str(i): "a" * 32 for i in range(13)}}
        (self.job / "initial.ubi").write_bytes(b"x" * 16)

    def command(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o700)

    def write(self, relative, value):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)

    def script(self):
        with mock.patch.object(installer, "IMAGE_SIZE", 16):
            script = installer.transaction_script(self.context, self.mtd_raw, str(self.job))
        return script.replace("/sys/class", str(self.root / "sys/class")).replace("/proc/", str(self.root / "proc") + "/")

    def run_script(self):
        return subprocess.run(["/bin/sh", "-c", self.script()], env=self.env, capture_output=True, timeout=10)

    def event_text(self):
        return self.events.read_text() if self.events.exists() else ""

    def test_success_has_exact_target_then_flags_commit_and_reboot(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        events = self.event_text()
        self.assertTrue(events.startswith("FLASH:/dev/mtd9 -y -f "))
        self.assertLess(events.index("FLASH:"), events.index("NVRAM:flag_boot_rootfs=1"))
        self.assertLess(events.index("COMMIT"), events.index("REBOOT"))
        self.assertEqual((self.job / "status").read_text(), "REBOOTING\n")

    def test_flash_failure_never_changes_flags_or_reboots(self):
        self.env["FAIL_FLASH"] = "1"
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertNotIn("NVRAM:", self.event_text())
        self.assertNotIn("REBOOT", self.event_text())
        self.assertEqual((self.job / "status").read_text(), "FAILED:FLASH\n")

    def test_commit_failure_never_reboots(self):
        self.env["FAIL_COMMIT"] = "1"
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertNotIn("REBOOT", self.event_text())
        self.assertEqual((self.job / "status").read_text(), "FAILED:FLAGS\n")

    def test_attached_target_cannot_be_masked_by_later_ubi(self):
        self.write("sys/class/ubi/ubi0/mtd_num", b"9")
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual(self.event_text(), "")

    def test_duplicate_firmware_token_is_rejected(self):
        self.write("proc/cmdline", b"firmware=0 firmware=0\n")
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual(self.event_text(), "")

    def test_badblocks_or_different_bootbank_blocks_flash(self):
        for relative, value in (("sys/class/mtd/mtd0/bad_blocks", b"1"),
                                ("proc/cmdline", b"firmware=1\n")):
            with self.subTest(relative=relative):
                old = (self.root / relative).read_bytes()
                self.write(relative, value)
                self.assertNotEqual(self.run_script().returncode, 0)
                self.assertEqual(self.event_text(), "")
                self.write(relative, old)

    def test_changed_inactive_bank_digest_blocks_retry(self):
        self.context["partition_md5"]["mtd9"] = "b" * 32
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertEqual(self.event_text(), "")

    def test_exact_wrapped_background_command_parses_and_runs(self):
        marker = self.root / "background-marker"
        command = "( trap '' HUP; printf complete > " + str(marker) + " ) </dev/null >/dev/null 2>&1 &"
        wrapped = installer.wrap_command(command)
        syntax = subprocess.run(["/bin/sh", "-n", "-c", wrapped], capture_output=True)
        self.assertEqual(syntax.returncode, 0, syntax.stderr)
        result = subprocess.run(["/bin/sh", "-c", wrapped], capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0)
        self.assertIn(b"TEAVPN_RC=0", result.stderr)
        for _ in range(100):
            if marker.exists():
                break
            import time
            time.sleep(.01)
        self.assertEqual(marker.read_text(), "complete")

    def test_disconnect_is_unknown_and_never_retries(self):
        with mock.patch.object(installer, "remote", side_effect=OSError("disconnected")) as remote:
            self.assertEqual(installer.poll_status(object(), "/tmp/test"), "UNKNOWN")
            self.assertEqual(remote.call_count, 1)


class UploadTests(unittest.TestCase):
    def channel(self, marker=b"\nTEAVPN_UPLOAD_RC=0\n"):
        channel = mock.Mock()
        channel.read.return_value = (0, b"")
        channel.read_stderr.side_effect = [(len(marker), marker), (0, b"")]
        channel.get_exit_status.return_value = 0
        session = mock.Mock()
        session.open_session.return_value = channel
        return session, channel

    def test_partial_writes_send_every_byte_and_explicit_eof(self):
        session, channel = self.channel()
        pieces = []
        def write(data):
            pieces.append(data[:2])
            return (0, min(2, len(data)))
        channel.write.side_effect = write
        digest = installer.upload(session, "/tmp/private/image", io.BytesIO(b"abcdefg"))
        self.assertEqual(b"".join(pieces), b"abcdefg")
        self.assertEqual(digest, hashlib.sha256(b"abcdefg").hexdigest())
        channel.send_eof.assert_called_once()

    def test_no_exit_marker_rejected_even_if_libssh2_status_defaults_zero(self):
        session, channel = self.channel(b"")
        channel.write.return_value = (0, 3)
        with self.assertRaises(installer.InstallFailure):
            installer.upload(session, "/tmp/private/image", io.BytesIO(b"abc"))

    def test_zero_or_negative_write_stops_without_retry(self):
        for response in ((0, 0), (-1, 0)):
            with self.subTest(response=response):
                session, channel = self.channel()
                channel.write.return_value = response
                with self.assertRaises(installer.InstallFailure):
                    installer.upload(session, "/tmp/private/image", io.BytesIO(b"abc"))
                self.assertEqual(channel.write.call_count, 1)


if __name__ == "__main__":
    unittest.main()
