import hashlib
import hmac
import io
import json
from pathlib import Path
import stat
import tempfile
import types
import unittest
from unittest.mock import patch

import backup_rd23 as backup


class Reader:
    def __init__(self, contents=None, remote_hash="sha256", fail=None):
        self.contents = contents or {"mtd0": b"abcd1234"}
        self.remote_hash = remote_hash
        self.fail = fail or set()

    def stream(self, command, sink, limit):
        device = command.split("/dev/", 1)[1].split()[0]
        body = self.contents[device]
        if device in self.fail:
            sink(body[:2])
            raise backup.ReadFailure("deliberately secret remote message")
        sink(body)
        return len(body)

    def read(self, command, limit=65536):
        if command == backup.HASH_CAPABILITY:
            return self.remote_hash.encode()
        algorithm, path = command.split()
        body = self.contents[path.rsplit("/", 1)[1]]
        digest = hashlib.new(algorithm.removesuffix("sum"), body).hexdigest()
        return (digest + "  " + path + "\n").encode()


class MtdParsingTests(unittest.TestCase):
    def test_actual_numbers_and_sizes_are_read_without_assumed_indexes(self):
        parts = backup.parse_mtd(b'dev: size erasesize name\nmtd2: 00040000 00020000 "Bdata"\nmtd9: 00400000 00020000 "ubi1"\n')
        self.assertEqual([part["device"] for part in parts], ["mtd2", "mtd9"])
        self.assertEqual(parts[1]["size"], 4 * 1024 * 1024)

    def test_duplicate_unbounded_and_command_like_partition_entries_rejected(self):
        entries = [
            'mtd1: 00020000 00020000 "Factory"\nmtd1: 00020000 00020000 "ubi"',
            'mtd1: ffffffff 00020000 "ubi"',
            'mtd1: 00020000 00020000 "x; reboot"',
            'mtd1: 00020001 00020000 "ubi"',
        ]
        for entry in entries:
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                backup.parse_mtd(('dev: size erasesize name\n' + entry + '\n').encode())

    def test_only_exact_read_commands_are_permitted(self):
        for command in backup.READ_COMMANDS | {"dd if=/dev/mtd9 bs=65536", "sha256sum /dev/mtd9", "md5sum /dev/mtd0"}:
            self.assertTrue(backup.allowed_command(command))
        for command in ["mtd write /tmp/image ubi", "reboot", "nvram set flag_boot_rootfs=1", "cat /proc/mtd; reboot", "dd if=/dev/mtd1 of=/tmp/a", "dd if=/dev/mtd1 bs=65536; reboot"]:
            self.assertFalse(backup.allowed_command(command))

    def test_diagnostics_never_retain_full_cmdline_or_nvram(self):
        class Facts:
            def read(self, command, limit):
                return {
                    "cat /proc/cmdline": b"firmware=1 serial=PRIVATE_SERIAL wifi_password=PRIVATE_WIFI ubi.mtd=9 root=/private/path",
                    "nvram get flag_boot_rootfs": b"1\n",
                    "nvram get flag_last_success": b"PRIVATE_NVRAM\n",
                    "cat /tmp/sysinfo/board_name": b"xiaomi,ax3000t\n",
                    "cat /proc/device-tree/model": b"Xiaomi Router AX3000T\x00",
                    "cat /sys/class/mtd/mtd0/type": b"nand\n",
                    "swconfig list": b"Found: switch0 - mt7531\nPRIVATE_DUMP\n",
                    "dmesg": b"spi-nand spi0.0: Winbond SPI NAND was found W25N01GV\nAN8855 PRIVATE_KERNEL_SECRET mac 12:34:56:78:90:ab\n",
                }[command]
        result = backup.sanitized_facts(Facts())
        self.assertTrue(result["boot_bank_consistent"])
        self.assertEqual(result["kernel_ubi_mtd"], "9")
        self.assertEqual(result["switches"], ["Found: switch0 - mt7531"])
        self.assertEqual(result["recognized_chip_identifiers"], ["AN8855", "W25N01GV"])
        self.assertEqual(result["recognized_nand_vendors"], ["Winbond"])
        self.assertNotIn("PRIVATE", json.dumps(result))

    def test_duplicate_boot_bank_tokens_are_unknown(self):
        class Facts:
            def read(self, command, limit):
                if command == "cat /proc/cmdline":
                    return b"firmware=0 firmware=1 ubi.mtd=8 ubi.mtd=9"
                if command == "nvram get flag_boot_rootfs":
                    return b"0"
                return b""
        result = backup.sanitized_facts(Facts())
        self.assertIsNone(result["kernel_firmware_bank"])
        self.assertIsNone(result["kernel_ubi_mtd"])
        self.assertFalse(result["boot_bank_consistent"])


class BackupIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.partition = {"device": "mtd0", "name": "Factory", "size": 8, "erase_size": 4}

    def test_complete_copy_matches_remote_digest_and_local_readback_private_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            item = backup.backup_one(Reader(), self.partition, folder, "sha256")
            self.assertTrue(item["complete"])
            self.assertEqual(item["sha256"], hashlib.sha256(b"abcd1234").hexdigest())
            self.assertEqual((folder / "mtd0.bin").read_bytes(), b"abcd1234")
            self.assertEqual(stat.S_IMODE((folder / "mtd0.bin").stat().st_mode), 0o600)
            self.assertFalse((folder / "mtd0.bin.partial").exists())

    def test_factory_md5_fallback_still_records_sha256_locally(self):
        with tempfile.TemporaryDirectory() as directory:
            item = backup.backup_one(Reader(remote_hash="md5"), self.partition, Path(directory), "md5")
            self.assertTrue(item["remote_hash_matches"])
            self.assertEqual(item["remote_hash_algorithm"], "md5")
            self.assertEqual(len(item["sha256"]), 64)

    def test_short_copy_and_missing_hash_do_not_produce_complete_file(self):
        for reader, algorithm in [(Reader({"mtd0": b"short"}), "sha256"), (Reader(), "none")]:
            with self.subTest(algorithm=algorithm), tempfile.TemporaryDirectory() as directory:
                folder = Path(directory)
                with self.assertRaises(backup.ReadFailure):
                    backup.backup_one(reader, self.partition, folder, algorithm)
                self.assertTrue((folder / "mtd0.bin.partial").exists())
                self.assertFalse((folder / "mtd0.bin").exists())

    def test_remote_mismatch_retains_partial(self):
        class WrongHash(Reader):
            def read(self, command, limit=65536):
                return b"0" * 64 + b"  /dev/mtd0\n"
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(backup.ReadFailure):
                backup.backup_one(WrongHash(), self.partition, Path(directory), "sha256")
            self.assertFalse((Path(directory) / "mtd0.bin").exists())

    def test_partition_failure_does_not_hide_failure_or_skip_later_partitions(self):
        names = sorted(backup.REQUIRED_NAMES)
        parts = [{"device": "mtd" + str(index), "name": name, "size": 8, "erase_size": 4} for index, name in enumerate(names)]
        reader = Reader({part["device"]: b"abcd1234" for part in parts}, fail={"mtd1"})
        with tempfile.TemporaryDirectory() as directory, patch("sys.stdout", new=io.StringIO()):
            folder = Path(directory)
            result = backup.backup_all(reader, parts, folder, {}, "SHA256:test")
            self.assertFalse(result["complete"])
            self.assertFalse(result["partitions"][1]["complete"])
            self.assertTrue(result["partitions"][-1]["complete"])
            self.assertNotIn("secret", (folder / "diagnostics.json").read_text())
            self.assertEqual(stat.S_IMODE((folder / "diagnostics.json").stat().st_mode), 0o600)


class ChannelProtocolTests(unittest.TestCase):
    def test_missing_or_nonzero_remote_status_is_failure_even_exit_status_zero(self):
        class Channel:
            def execute(self, command):
                self.command = command
            def read(self, size):
                return 0, b""
            def read_stderr(self, size):
                result = self.stderr
                self.stderr = b""
                return len(result), result
            def wait_eof(self):
                pass
            def close(self):
                pass
            def wait_closed(self):
                pass
            def get_exit_status(self):
                return 0
        class Session:
            def open_session(self):
                return channel
        for stderr, good in [(b"", False), (b"\nTEAVPN_READ_RC=1\n", False), (b"\nTEAVPN_READ_RC=0\n", True)]:
            channel = Channel()
            channel.stderr = stderr
            reader = backup.ReadOnlySSH(Session())
            if good:
                self.assertEqual(reader.read("cat /proc/mtd"), b"")
            else:
                with self.assertRaises(backup.ReadFailure):
                    reader.read("cat /proc/mtd")

    def test_captured_tool_session_never_opens_router_connection(self):
        with patch("sys.argv", ["backup_rd23.py", "--backup"]), patch("sys.stdin.isatty", return_value=False), patch("backup_rd23.audit") as audit, patch("backup_rd23.socket.create_connection") as connect:
            self.assertEqual(backup.main(), 2)
        audit.assert_not_called()
        connect.assert_not_called()

    def test_hostkey_change_aborts_without_trust_prompt(self):
        class Session:
            def hostkey(self):
                return b"new public key", 1
        with tempfile.TemporaryDirectory() as directory, patch("builtins.input") as prompt:
            pin = Path(directory) / "pin.json"
            backup.private_json(pin, {"fingerprint": "SHA256:old"})
            with self.assertRaises(backup.ReadFailure):
                backup.verify_hostkey(Session(), pin)
            prompt.assert_not_called()

    def test_wifi_backup_rejects_failed_route_before_opening_ssh(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / ("xmir-patcher-" + backup.COMMIT)
            root.mkdir()
            report = {"ready": False, "network": {"ready": False}, "factory_identity": {"ready": True}, "transport": "wifi"}
            with patch("sys.argv", ["backup_rd23.py", "--backup", "--transport", "wifi", "--tool-root", str(root)]), patch("sys.stdin.isatty", return_value=True), patch("sys.stdout.isatty", return_value=True), patch.dict("os.environ", {"TERM_PROGRAM": "Apple_Terminal"}), patch.object(backup, "audit", return_value=report) as audit, patch.object(backup.socket, "create_connection") as connect:
                self.assertEqual(backup.main(), 2)
            audit.assert_called_once_with(transport="wifi")
            connect.assert_not_called()

    def test_wifi_backup_does_not_require_unlock_callback_listener(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / ("xmir-patcher-" + backup.COMMIT)
            root.mkdir()
            report = {"ready": False, "network": {"ready": True, "route_stable": True}, "factory_identity": {"ready": True}, "transport": "wifi", "callback_tcp_8080_free": False}
            fake_session = types.ModuleType("ssh2.session")
            fake_session.Session = object
            modules = {"ssh2": types.ModuleType("ssh2"), "ssh2.session": fake_session}
            with patch("sys.argv", ["backup_rd23.py", "--backup", "--allow-wifi", "--tool-root", str(root)]), patch("sys.stdin.isatty", return_value=True), patch("sys.stdout.isatty", return_value=True), patch.dict("os.environ", {"TERM_PROGRAM": "Apple_Terminal"}), patch.dict("sys.modules", modules), patch.object(backup, "audit", return_value=report) as audit, patch.object(backup.socket, "create_connection", side_effect=backup.ReadFailure("Synthetic stop before any connection")) as connect:
                self.assertEqual(backup.main(), 2)
            audit.assert_called_once_with(transport="wifi")
            connect.assert_called_once_with((backup.ROUTER_IP, 22), timeout=8)

    def test_wired_and_wifi_backup_use_the_same_private_hostkey_pin(self):
        class Session:
            def hostkey(self):
                return b"same device public key", 1

        fingerprint = "SHA256:" + backup.base64.b64encode(hashlib.sha256(b"same device public key").digest()).decode().rstrip("=")
        with tempfile.TemporaryDirectory() as directory, patch("builtins.input", return_value=fingerprint) as trust:
            pin = Path(directory) / "ssh-hostkey-pin.json"
            first = backup.verify_hostkey(Session(), pin, known_hosts=Path(directory) / 'absent-native-known-hosts')
            second = backup.verify_hostkey(Session(), pin, known_hosts=Path(directory) / 'absent-native-known-hosts')
            self.assertEqual(first, second)
            trust.assert_called_once()
            self.assertEqual(stat.S_IMODE(pin.stat().st_mode), 0o600)


class NativeHostTrustTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.pin = self.root / 'ssh-hostkey-pin.json'
        self.native = self.root / 'known_hosts'
        self.key = b'\0\0\0\x07ssh-rsa' + b'PUBLIC_TEST_HOST_KEY'
        self.session = types.SimpleNamespace(hostkey=lambda: (self.key, 1))
        self.fingerprint = 'SHA256:' + backup.base64.b64encode(hashlib.sha256(self.key).digest()).decode().rstrip('=')

    def tearDown(self):
        self.temporary.cleanup()

    def entry(self, host=None, key=None, marker=None, algorithm='ssh-rsa'):
        encoded = backup.base64.b64encode(self.key if key is None else key).decode('ascii')
        return ((marker + ' ') if marker else '') + (host or backup.ROUTER_IP) + ' ' + algorithm + ' ' + encoded + ' PRIVATE_COMMENT\n'

    def verify(self):
        return backup.verify_hostkey(self.session, self.pin, known_hosts=self.native)

    def test_exact_native_key_is_reused_without_prompt_or_private_output(self):
        self.native.write_text(self.entry())
        original = self.native.read_bytes()
        with patch('builtins.input') as prompt, patch('sys.stdout', new=io.StringIO()) as output:
            self.assertEqual(self.verify(), self.fingerprint)
        prompt.assert_not_called()
        self.assertEqual(output.getvalue(), '')
        self.assertEqual(self.native.read_bytes(), original)
        pin = json.loads(self.pin.read_text())
        self.assertEqual(pin['fingerprint'], self.fingerprint)
        self.assertEqual(pin['key_type'], 1)
        self.assertEqual(stat.S_IMODE(self.pin.stat().st_mode), 0o600)
        self.assertNotIn('PUBLIC_TEST_HOST_KEY', self.pin.read_text())

    def test_native_key_mismatch_aborts_without_any_confirmation_fallback(self):
        for text in (self.entry(key=self.key + b'CHANGED'),
                     self.entry(algorithm='ssh-ed25519'),
                     self.entry() + self.entry(key=self.key + b'CONFLICT')):
            with self.subTest(entry_count=len(text.splitlines())):
                self.native.write_text(text)
                with patch('builtins.input') as prompt, patch('sys.stdout', new=io.StringIO()) as output:
                    with self.assertRaises(backup.ReadFailure):
                        self.verify()
                prompt.assert_not_called()
                self.assertEqual(output.getvalue(), '')
                self.assertFalse(self.pin.exists())

    def test_hashed_native_host_entry_is_verified_locally(self):
        salt = bytes(range(20))
        digest = hmac.new(salt, backup.ROUTER_IP.encode(), hashlib.sha1).digest()
        hashed = '|1|' + backup.base64.b64encode(salt).decode() + '|' + backup.base64.b64encode(digest).decode()
        self.native.write_text(self.entry(host=hashed))
        with patch('builtins.input') as prompt, patch('backup_rd23.socket.create_connection') as network:
            self.assertEqual(self.verify(), self.fingerprint)
        prompt.assert_not_called()
        network.assert_not_called()

    def test_revoked_or_unsupported_matching_host_never_becomes_a_private_pin(self):
        for marker in ('@revoked', '@cert-authority'):
            with self.subTest(marker=marker):
                self.native.write_text(self.entry() + self.entry(marker=marker))
                with patch('builtins.input') as prompt:
                    with self.assertRaises(backup.ReadFailure):
                        self.verify()
                prompt.assert_not_called()
                self.assertFalse(self.pin.exists())

    def test_existing_private_pin_is_checked_before_native_trust_and_cannot_be_replaced(self):
        self.native.write_text(self.entry())
        self.verify()
        original = self.pin.read_bytes()
        self.native.write_text(self.entry(key=self.key + b'NATIVE_CHANGED'))
        with patch('backup_rd23.native_hostkey_trusted', side_effect=AssertionError('Native trust must not override an existing pin')) as native, patch('builtins.input') as prompt:
            self.assertEqual(self.verify(), self.fingerprint)
            changed = types.SimpleNamespace(hostkey=lambda: (self.key + b'SERVER_CHANGED', 1))
            with self.assertRaises(backup.ReadFailure):
                backup.verify_hostkey(changed, self.pin, known_hosts=self.native)
        native.assert_not_called()
        prompt.assert_not_called()
        self.assertEqual(self.pin.read_bytes(), original)

    def test_unknown_native_host_still_requires_the_complete_fingerprint(self):
        self.native.write_text(self.entry(host='192.168.31.2'))
        with patch('builtins.input', return_value='') as prompt, patch('sys.stdout', new=io.StringIO()) as output:
            with self.assertRaises(backup.ReadFailure):
                self.verify()
        prompt.assert_called_once()
        self.assertIn(self.fingerprint, output.getvalue())
        self.assertNotIn('PRIVATE_COMMENT', output.getvalue())
        self.assertNotIn('PUBLIC_TEST_HOST_KEY', output.getvalue())
        self.assertFalse(self.pin.exists())
        with patch('builtins.input', return_value=self.fingerprint), patch('sys.stdout', new=io.StringIO()):
            self.assertEqual(self.verify(), self.fingerprint)

    def test_default_uses_the_owners_native_known_hosts_path(self):
        native_home = self.root / 'home'
        (native_home / '.ssh').mkdir(parents=True)
        (native_home / '.ssh/known_hosts').write_text(self.entry())
        with patch.object(backup.Path, 'home', return_value=native_home), patch('builtins.input') as prompt:
            self.assertEqual(backup.verify_hostkey(self.session, self.pin), self.fingerprint)
        prompt.assert_not_called()

    def test_host_lists_negation_and_explicit_default_port_keep_native_semantics(self):
        for hosts, matches in (('other.example,' + backup.ROUTER_IP, True),
                               ('[' + backup.ROUTER_IP + ']:22', True),
                               ('!192.168.31.1,192.168.31.*', False),
                               ('192.168.31.?', True), ('192.168.31.2', False)):
            with self.subTest(hosts=hosts):
                self.assertEqual(backup.known_host_matches(hosts, backup.ROUTER_IP), matches)

    def test_unsafe_or_oversized_native_file_fails_without_prompt(self):
        self.native.write_bytes(b'x' * (backup.MAX_KNOWN_HOSTS_BYTES + 1))
        with patch('builtins.input') as prompt:
            with self.assertRaises(backup.ReadFailure):
                self.verify()
        prompt.assert_not_called()
        self.native.unlink()
        external = self.root / 'external-known-hosts'
        external.write_text(self.entry())
        self.native.symlink_to(external)
        with patch('builtins.input') as prompt:
            with self.assertRaises(backup.ReadFailure):
                self.verify()
        prompt.assert_not_called()

    def test_dangling_private_pin_cannot_trigger_new_native_trust(self):
        self.native.write_text(self.entry())
        self.pin.symlink_to(self.root / 'missing-pin')
        with patch('backup_rd23.native_hostkey_trusted') as native, patch('builtins.input') as prompt:
            with self.assertRaises(backup.ReadFailure):
                self.verify()
        native.assert_not_called()
        prompt.assert_not_called()


class BackupTransportMetadataTests(unittest.TestCase):
    def test_wifi_backups_record_transport_without_authorizing_flash(self):
        with tempfile.TemporaryDirectory() as directory, patch("sys.stdout", new=io.StringIO()):
            report = backup.backup_all(Reader(), [{"device": "mtd0", "name": "Factory", "size": 8, "erase_size": 4}], Path(directory), {}, "SHA256:test", transport="wifi")
        self.assertEqual(report["transport"], "wifi")
        self.assertTrue(report["read_only"])
        self.assertFalse(report["flash_authorized"])


if __name__ == "__main__":
    unittest.main()
