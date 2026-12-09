import hashlib
from contextlib import redirect_stdout
import json
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from teavpn_station import StationError, private
from teavpn_station import factory


def raw_mtd(layout):
    return ("dev:    size   erasesize  name\n" + "".join('mtd%d: %08x 00020000 "%s"\n' % (i, row[1], row[0]) for i, row in enumerate(layout))).encode()


def context(root):
    data = b"private-personalized-test-image"
    path = root / "image.bin"
    path.write_bytes(data); path.chmod(0o600)
    image = {"path": path, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "md5": hashlib.md5(data).hexdigest()}
    return {"workspace": root, "unit": {"router_id": "unit-one", "factory_fingerprint": "SHA256:" + "a" * 43},
            "target": {"ip": "192.168.31.1", "interface": "en7", "transport": "ethernet", "isolation_id": "one"},
            "table": factory.table(factory.FACTORY_LAYOUT), "partition_md5": {}, "initial": image, "final": image,
            "profile_id": "0123456789abcdef", "ssid": "TeaVPN-Setup-01234567", "lan_ip": "192.168.32.1", "release": "25.12.6", "bootstrap_sha256": "b" * 64}


class FinalTransferRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.ctx = context(self.root)
        self.ctx['partition_md5']['mtd4'] = 'b' * 32
        self.ctx['unit'].update(initial_fingerprint='SHA256:' + 'B' * 43,
                                final_attempt={'state': 'staging_failed', 'created_at': 'fixture-time'})
        self.folder = '/tmp/teavpn-station.ABCDEF'
        self.staging = self.root / 'teavpn-station.ABCDEF'
        self.staging.mkdir()
        (self.staging / 'image.bin').write_bytes(b'partial upload')
        self.lock = self.root / 'teavpn-station-flash.lock'
        self.lock.mkdir()
        self.route = {'target': '192.168.32.1', 'source_ip': '192.168.32.2'}
        self.active = b''
        self.guard_fails = False
        self.commands = []
        self.ssh = Mock()
        self.ssh.command.side_effect = self.command
        self.connector = Mock(return_value=self.ssh)

    def command(self, command, **_kwargs):
        self.commands.append(command)
        if command == 'cat /proc/mtd':
            return raw_mtd(factory.FINAL_LAYOUT)
        if command.startswith('set -eu\nboard='):
            if self.guard_fails:
                raise StationError('SSH_COMMAND_FAILED')
            return b''
        if command.startswith('processes=$(ps w)'):
            return self.active
        if command.startswith('for folder'):
            return (self.folder + '\n').encode()
        if command.startswith('find '):
            return ''.join(self.folder + '/' + path.name + '\n' for path in self.staging.iterdir()).encode()
        if command.startswith('set -eu\ntest ! -L '):
            translated = command.replace('/tmp/teavpn-station.ABCDEF', str(self.staging)).replace(
                '/tmp/teavpn-station-flash.lock', str(self.lock))
            result = subprocess.run(['/bin/sh'], input=translated, text=True, capture_output=True)
            if result.returncode:
                raise StationError('SSH_COMMAND_FAILED')
            return b''
        raise AssertionError(command)

    def recover(self):
        with patch.object(factory, 'operator_terminal'), patch.object(factory.network, 'audit', return_value=self.route):
            factory.recover_final_staging(self.ctx, connector=self.connector)

    def test_partial_upload_is_removed_after_identity_guards_and_receipt_is_preserved(self):
        self.recover()
        self.connector.assert_called_once_with(self.route, self.ctx['unit']['initial_fingerprint'])
        self.assertFalse(self.staging.exists())
        self.assertFalse(self.lock.exists())
        self.assertNotIn('final_attempt', self.ctx['unit'])
        saved = private.read_json(self.root / 'factory-unit.json')
        self.assertEqual(saved['final_transfer_history'][0]['state'], 'staging_failed')
        self.assertEqual(saved['final_transfer_history'][0]['recovery'], 'verified_initramfs_upload_only')
        self.assertIn('= initramfs', self.commands[1])
        self.assertTrue(self.ctx['initial']['path'].exists())
        self.ssh.upload.assert_not_called()

    def test_unknown_or_launched_attempt_never_connects_or_clears_receipt(self):
        for attempt in ({'state': 'unknown'}, {'state': 'launching'}, {'state': 'scheduled'},
                        {'state': 'staging'}, {'state': 'staging_failed', 'launch_requested': True}):
            self.ctx['unit']['final_attempt'] = attempt
            with self.subTest(attempt=attempt), self.assertRaisesRegex(StationError, 'REQUIRES_REVIEW'):
                self.recover()
            self.assertEqual(self.ctx['unit']['final_attempt'], attempt)
        self.connector.assert_not_called()

    def test_script_status_or_unexpected_file_blocks_cleanup_even_before_launch_receipt(self):
        for name in ('install.sh', 'status', 'unexpected'):
            file = self.staging / name
            file.write_text('retained evidence')
            with self.subTest(name=name), self.assertRaisesRegex(StationError, 'REQUIRES_REVIEW'):
                self.recover()
            self.assertTrue(file.exists())
            self.assertTrue((self.staging / 'image.bin').exists())
            self.assertIn('final_attempt', self.ctx['unit'])
            file.unlink()

    def test_wrong_boot_or_active_upgrade_blocks_any_cleanup(self):
        self.guard_fails = True
        with self.assertRaisesRegex(StationError, 'SSH_COMMAND_FAILED'):
            self.recover()
        self.guard_fails = False
        self.active = b'123 root /sbin/sysupgrade /tmp/image.bin\n'
        with self.assertRaisesRegex(StationError, 'REQUIRES_REVIEW'):
            self.recover()
        self.assertTrue((self.staging / 'image.bin').exists())
        self.assertIn('final_attempt', self.ctx['unit'])

    def test_nonempty_flash_lock_is_preserved_and_receipt_is_not_rearmed(self):
        evidence = self.lock / 'unknown-owner'
        evidence.write_text('keep')
        with self.assertRaisesRegex(StationError, 'SSH_COMMAND_FAILED'):
            self.recover()
        self.assertTrue(evidence.exists())
        self.assertIn('final_attempt', self.ctx['unit'])


class TransactionSandbox(unittest.TestCase):
    """Execute generated shell transactions against fake proc/sys/dev and tools.

    Only fixture paths are substituted. Real hardware paths are never opened.
    This catches gate ordering and shell failure behavior, rather than checking
    whether the implementation contains the expected text.
    """
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.addCleanup(self.temp.cleanup)
        self.ctx = context(self.root)
        self.folder = "/tmp/teavpn-station.ABCDEF"
        self.stage = self.root / "stage"; self.stage.mkdir()
        (self.stage / "image.bin").write_bytes(self.ctx["initial"]["path"].read_bytes())
        for part in ("proc", "sys/class/mtd", "sys/class/ubi", "dev", "bin", "flags"):
            (self.root / part).mkdir(parents=True, exist_ok=True)
        (self.root / "proc/mtd").write_bytes(raw_mtd(factory.FACTORY_LAYOUT))
        (self.root / "proc/cmdline").write_text("console=ttyS0 firmware=0 root=ubi0\n")
        (self.root / "proc/device-tree").mkdir()
        (self.root / "proc/device-tree/compatible").write_bytes(b"xiaomi,rd23\x00mediatek,mt7981\x00")
        for device in ("mtd1", "mtd3", "mtd4", "mtd5", "mtd9"):
            value = ("own-unit-" + device).encode()
            (self.root / "dev" / device).write_bytes(value)
            self.ctx["partition_md5"][device] = hashlib.md5(value).hexdigest()
        values = {"mtd0/type": "nand", "mtd0/bad_blocks": "0", "mtd9/name": "ubi1", "mtd9/size": "35651584", "mtd9/erasesize": "131072", "mtd9/offset": "41943040"}
        for key, value in values.items():
            path = self.root / "sys/class/mtd" / key; path.parent.mkdir(exist_ok=True)
            path.write_text(value + "\n")
        for key, value in factory.FLAGS.items():
            (self.root / "flags" / key).write_text(value + "\n")
        self.tool("nvram", '#!/bin/sh\ncase "$1" in\nget) cat "$FIXTURE/flags/$2";;\nset) k=${2%%=*}; v=${2#*=}; printf "%s\\n" "$v" > "$FIXTURE/flags/$k";;\ncommit) touch "$FIXTURE/committed";;\n*) exit 5;;\nesac\n')
        self.tool("ubiformat", '#!/bin/sh\nprintf "%s\\n" "$*" > "$FIXTURE/flash-called"\nexit "${FORMAT_EXIT:-0}"\n')
        self.tool("df", '#!/bin/sh\nprintf "Filesystem 1024-blocks Used Available Capacity Mounted\\nfixture 999999 0 999999 0%% /tmp\\n"\n')
        self.tool("sleep", "#!/bin/sh\nexit 0\n")
        self.tool("reboot", '#!/bin/sh\ntouch "$FIXTURE/reboot-called"\n')

    def tool(self, name, source):
        path = self.root / "bin" / name; path.write_text(source); path.chmod(0o700)

    def execute(self, env=None):
        script = factory.initial_script(self.ctx, raw_mtd(factory.FACTORY_LAYOUT), self.folder)
        # Substitution is test-only. Production scripts preserve every hardware path.
        for original, replacement in ((self.folder, str(self.stage)), ("/proc/", str(self.root / "proc") + "/"),
                                      ("/sys/class/", str(self.root / "sys/class") + "/"), ("/dev/mtd", str(self.root / "dev/mtd"))):
            script = script.replace(original, replacement)
        return subprocess.run(["/bin/sh"], input=script, text=True, capture_output=True,
                              env={**os.environ, "PATH": str(self.root / "bin") + os.pathsep + os.environ["PATH"], "FIXTURE": str(self.root), **(env or {})})

    def test_success_writes_only_inactive_bank_then_commits_flags_then_reboots(self):
        result = self.execute()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / "flash-called").read_text().split()[0], str(self.root / "dev/mtd9"))
        self.assertEqual((self.root / "flags/flag_boot_rootfs").read_text().strip(), "1")
        self.assertTrue((self.root / "committed").exists())
        self.assertTrue((self.root / "reboot-called").exists())

    def test_wrong_bank_blocks_every_mutation(self):
        (self.root / "proc/cmdline").write_text("firmware=1\n")
        self.assertNotEqual(self.execute().returncode, 0)
        self.assertFalse((self.root / "flash-called").exists())
        self.assertFalse((self.root / "committed").exists())

    def test_different_factory_calibration_blocks_every_mutation(self):
        (self.root / "dev/mtd4").write_bytes(b"another-unit-calibration")
        self.assertNotEqual(self.execute().returncode, 0)
        self.assertFalse((self.root / "flash-called").exists())

    def test_bad_blocks_and_attached_inactive_ubi_each_block_mutation(self):
        (self.root / "sys/class/mtd/mtd0/bad_blocks").write_text("1\n")
        self.assertNotEqual(self.execute().returncode, 0)
        self.assertFalse((self.root / "flash-called").exists())
        (self.root / "sys/class/mtd/mtd0/bad_blocks").write_text("0\n")
        attached = self.root / "sys/class/ubi/ubi7"; attached.mkdir()
        (attached / "mtd_num").write_text("9\n")
        self.assertNotEqual(self.execute().returncode, 0)
        self.assertFalse((self.root / "flash-called").exists())

    def test_failed_format_never_changes_boot_flags_or_reboots(self):
        self.assertNotEqual(self.execute({"FORMAT_EXIT": "9"}).returncode, 0)
        self.assertTrue((self.root / "flash-called").exists())
        self.assertEqual((self.root / "flags/flag_boot_rootfs").read_text().strip(), "0")
        self.assertFalse((self.root / "committed").exists())
        self.assertFalse((self.root / "reboot-called").exists())

    def test_image_modified_after_proof_blocks_format(self):
        (self.stage / "image.bin").write_bytes(b"corrupted-image")
        self.assertNotEqual(self.execute().returncode, 0)
        self.assertFalse((self.root / "flash-called").exists())


class DriverContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.addCleanup(self.temp.cleanup)
        self.ctx = context(self.root)

    def test_no_tty_cannot_reach_ssh_or_any_write(self):
        callback = Mock(return_value=True)
        with patch.object(factory.sys.stdin, "isatty", return_value=False), patch.object(factory, "SSH") as ssh:
            with self.assertRaisesRegex(StationError, "LOCAL_OPERATOR_TERMINAL_REQUIRED"):
                factory.install(self.ctx, "initial", connector=ssh, confirm_install=callback)
        ssh.assert_not_called()
        callback.assert_not_called()

    def install_session(self, phase):
        """Offline peer: capture staging order without executing any command."""
        self.ctx["partition_md5"] = {"mtd" + str(i): "1" * 32 for i in range(13)}
        self.ctx["unit"]["initial_fingerprint"] = "SHA256:" + "b" * 43
        commands = []
        def command(text, **kwargs):
            commands.append(text)
            if text == "cat /proc/mtd":
                return raw_mtd(factory.FACTORY_LAYOUT if phase == "initial" else factory.FINAL_LAYOUT)
            if "mktemp" in text:
                return b"/tmp/teavpn-station.ABCDEF\n"
            if " || cat " in text:
                return b"REBOOTING\n" if phase == "initial" else b"UPGRADING\n"
            return b""
        return SimpleNamespace(commands=commands, command=command, authenticate=Mock(), upload=Mock(), close=Mock())

    def test_wizard_confirmation_runs_after_preflight_for_both_phases_without_legacy_prompt(self):
        for phase in ("initial", "final"):
            with self.subTest(phase=phase):
                ssh = self.install_session(phase)
                def accept(router_id, confirmed_phase, profile_id):
                    self.assertEqual((router_id, confirmed_phase, profile_id), ("unit-one", phase, self.ctx["profile_id"]))
                    self.assertEqual(ssh.commands[0], "cat /proc/mtd")
                    self.assertTrue(any(command.startswith("set -eu\n") for command in ssh.commands))
                    self.assertFalse(any("mktemp" in command for command in ssh.commands))
                    self.assertNotIn(phase + "_attempt", self.ctx["unit"])
                    return True
                callback = Mock(side_effect=accept)
                with (patch.object(factory, "operator_terminal"), patch.object(factory.network, "audit", return_value={"target": "192.168.31.1"}),
                      patch.object(factory.readiness, "factory_identity", return_value={"model": "RD23"}),
                      patch("builtins.input", side_effect=AssertionError("wizard callback must own the confirmation prompt")), redirect_stdout(io.StringIO())):
                    result = factory.install(self.ctx, phase, connector=lambda *_: ssh, confirm_install=callback)
                self.assertEqual(result, "REBOOTING" if phase == "initial" else "UPGRADING")
                callback.assert_called_once()
                self.assertEqual(ssh.upload.call_count, 2)
                self.assertEqual(private.read_json(self.root / "factory-unit.json")[phase + "_attempt"]["state"], "scheduled")
                ssh.close.assert_called_once()

    def test_declined_or_non_boolean_wizard_confirmation_cannot_stage_or_write(self):
        for answer in (False, None, "", "INSTALL TEAVPN unit-one", 1):
            with self.subTest(answer=answer):
                ssh = self.install_session("final")
                with (patch.object(factory, "operator_terminal"), patch.object(factory.network, "audit", return_value={"target": "192.168.32.1"}),
                      patch("builtins.input", side_effect=AssertionError("legacy confirmation must not run")),
                      self.assertRaisesRegex(StationError, "LOCAL_OPERATOR_CONFIRMATION_MISSING")):
                    factory.install(self.ctx, "final", connector=lambda *_: ssh, confirm_install=lambda *_: answer)
                self.assertNotIn("final_attempt", self.ctx["unit"])
                self.assertFalse((self.root / "factory-unit.json").exists())
                self.assertFalse(any("mktemp" in command or "trap '' HUP" in command for command in ssh.commands))
                ssh.upload.assert_not_called()
                ssh.close.assert_called_once()

    def test_failed_preflight_never_offers_wizard_confirmation(self):
        ssh = self.install_session("final")
        ssh.command = Mock(return_value=raw_mtd(factory.FACTORY_LAYOUT))
        callback = Mock(return_value=True)
        with (patch.object(factory, "operator_terminal"), patch.object(factory.network, "audit", return_value={"target": "192.168.32.1"}),
              self.assertRaisesRegex(StationError, "INITIAL_OPENWRT_MTD_LAYOUT_MISMATCH")):
            factory.install(self.ctx, "final", connector=lambda *_: ssh, confirm_install=callback)
        callback.assert_not_called(); ssh.upload.assert_not_called()
        self.assertNotIn("final_attempt", self.ctx["unit"])
        ssh.close.assert_called_once()

    def test_enter_confirmation_cannot_bypass_image_recheck_or_retry_lock(self):
        ssh = self.install_session("final")
        def accepted(*_):
            self.ctx["final"]["path"].write_bytes(b"changed image after operator approval")
            return True
        with (patch.object(factory, "operator_terminal"), patch.object(factory.network, "audit", return_value={"target": "192.168.32.1"}),
              self.assertRaisesRegex(StationError, "IMAGE_CHANGED_AFTER_PLAN")):
            factory.install(self.ctx, "final", connector=lambda *_: ssh, confirm_install=accepted)
        ssh.upload.assert_not_called()
        self.assertFalse(any("trap '' HUP" in command for command in ssh.commands))
        self.assertEqual(private.read_json(self.root / "factory-unit.json")["final_attempt"]["state"], "staging_failed")
        callback = Mock(return_value=True)
        with (patch.object(factory, "operator_terminal"), patch.object(factory.network, "audit") as audit,
              self.assertRaisesRegex(StationError, "PREVIOUS_FLASH_ATTEMPT_REQUIRES_REVIEW")):
            factory.install(self.ctx, "final", connector=lambda *_: self.fail("must not reconnect"), confirm_install=callback)
        callback.assert_not_called(); audit.assert_not_called()

    def test_advanced_cli_without_callback_still_requires_full_install_phrase(self):
        ssh = self.install_session("final")
        with (patch.object(factory, "operator_terminal"), patch.object(factory.network, "audit", return_value={"target": "192.168.32.1"}),
              patch("builtins.input", return_value="") as prompt, redirect_stdout(io.StringIO()),
              self.assertRaisesRegex(StationError, "LOCAL_OPERATOR_CONFIRMATION_MISSING")):
            factory.install(self.ctx, "final", connector=lambda *_: ssh)
        self.assertIn("INSTALL TEAVPN unit-one", prompt.call_args.args[0])
        self.assertNotIn("final_attempt", self.ctx["unit"])
        ssh.upload.assert_not_called()

    def test_wizard_callback_owns_first_trust_prompt_and_only_pin_is_saved_without_password_auth(self):
        self.ctx["unit"].pop("factory_fingerprint")
        fingerprint = "SHA256:" + "A" * 43
        ssh = SimpleNamespace(fingerprint=fingerprint, close=Mock(), authenticate=Mock(), command=Mock())
        callback = Mock(return_value=fingerprint)
        output = io.StringIO()
        with (patch.object(factory, "operator_terminal"), patch.object(factory, "workspace_unit", return_value=self.ctx),
              patch.object(factory.network, "audit", return_value={"target": "192.168.31.1"}),
              patch.object(factory.readiness, "factory_identity", return_value={"model": "RD23"}),
              patch("builtins.input", side_effect=AssertionError("legacy prompt must not run")), redirect_stdout(output)):
            factory.trust(self.root, {}, "unit-one", connector=lambda *_: ssh, confirm_fingerprint=callback)
        callback.assert_called_once_with("unit-one", "factory", fingerprint)
        self.assertEqual(private.read_json(self.root / "factory-unit.json")["factory_fingerprint"], fingerprint)
        self.assertNotIn("независимо", output.getvalue())
        self.assertNotIn("введите полный", output.getvalue().lower())
        ssh.authenticate.assert_not_called()
        ssh.command.assert_not_called()
        ssh.close.assert_called_once()

    def test_cancelled_first_trust_callback_closes_transport_without_pin_or_authentication(self):
        self.ctx["unit"].pop("factory_fingerprint")
        ssh = SimpleNamespace(fingerprint="SHA256:" + "A" * 43, close=Mock(), authenticate=Mock(), command=Mock())
        callback = Mock(side_effect=StationError("LOCAL_HOSTKEY_CONFIRMATION_MISSING"))
        with (patch.object(factory, "operator_terminal"), patch.object(factory, "workspace_unit", return_value=self.ctx),
              patch.object(factory.network, "audit", return_value={"target": "192.168.31.1"}),
              patch.object(factory.readiness, "factory_identity", return_value={"model": "RD23"}),
              patch("builtins.input", side_effect=AssertionError("legacy prompt must not run")),
              self.assertRaisesRegex(StationError, "LOCAL_HOSTKEY_CONFIRMATION_MISSING")):
            factory.trust(self.root, {}, "unit-one", connector=lambda *_: ssh, confirm_fingerprint=callback)
        self.assertFalse((self.root / "factory-unit.json").exists())
        ssh.authenticate.assert_not_called()
        ssh.command.assert_not_called()
        ssh.close.assert_called_once()

    def test_legacy_cli_keeps_independent_fingerprint_instructions_and_does_not_accept_enter(self):
        self.ctx["unit"].pop("factory_fingerprint")
        fingerprint = "SHA256:" + "A" * 43
        ssh = SimpleNamespace(fingerprint=fingerprint, close=Mock(), authenticate=Mock(), command=Mock())
        output = io.StringIO()
        with (patch.object(factory, "operator_terminal"), patch.object(factory, "workspace_unit", return_value=self.ctx),
              patch.object(factory.network, "audit", return_value={"target": "192.168.31.1"}),
              patch.object(factory.readiness, "factory_identity", return_value={"model": "RD23"}),
              patch("builtins.input", return_value="") as prompt, redirect_stdout(output),
              self.assertRaisesRegex(StationError, "LOCAL_HOSTKEY_CONFIRMATION_MISSING")):
            factory.trust(self.root, {}, "unit-one", connector=lambda *_: ssh)
        self.assertIn("независимо", output.getvalue())
        self.assertIn("полный SHA256", prompt.call_args.args[0])
        self.assertFalse((self.root / "factory-unit.json").exists())
        ssh.authenticate.assert_not_called()
        ssh.close.assert_called_once()

    def test_final_boot_callback_suppresses_legacy_prompt_and_keeps_verification_before_pin(self):
        fingerprint = "SHA256:" + "A" * 43
        self.ctx["partition_md5"] = {"mtd4": "1" * 32}
        board = json.dumps({"board_name": "xiaomi,mi-router-ax3000t", "rootfs_type": "squashfs",
                            "release": {"version": "25.12.6", "target": "mediatek/filogic"}}).encode()
        ssh = SimpleNamespace(fingerprint=fingerprint, close=Mock(), authenticate=Mock(), command=Mock(side_effect=[board, b""]))
        callback = Mock(return_value=fingerprint)
        output = io.StringIO()
        with (patch.object(factory, "operator_terminal"), patch.object(factory.network, "audit", return_value={"target": "192.168.32.1"}),
              patch("builtins.input", side_effect=AssertionError("legacy prompt must not run")), redirect_stdout(output)):
            result = factory.check_final(self.ctx, connector=lambda *_: ssh, confirm_fingerprint=callback)
        callback.assert_called_once_with("unit-one", "final", fingerprint)
        self.assertTrue(result["final_boot_verified"])
        self.assertEqual(private.read_json(self.root / "factory-unit.json")["final_fingerprint"], fingerprint)
        self.assertNotIn("Отпечаток финального", output.getvalue())
        ssh.close.assert_called_once()

    def test_unknown_launch_is_persisted_and_cannot_be_repeated(self):
        self.ctx["partition_md5"] = {"mtd" + str(i): "1" * 32 for i in range(13)}
        class FakeSSH:
            def __init__(self, *args): self.commands = []
            def authenticate(self): pass
            def upload(self, *args): pass
            def close(self): pass
            def command(self, text, **kwargs):
                self.commands.append(text)
                if text == "cat /proc/mtd": return raw_mtd(factory.FACTORY_LAYOUT)
                if "mktemp" in text: return b"/tmp/teavpn-station.ABCDEF\n"
                if "trap '' HUP" in text: raise OSError("lost launch acknowledgement")
                return b""
        ssh = FakeSSH()
        with (patch.object(factory, "operator_terminal"), patch.object(factory.network, "audit", return_value={"target": "192.168.31.1"}),
              patch.object(factory.readiness, "factory_identity", return_value={"model": "RD23"}), patch("builtins.input", return_value="INSTALL RD23 unit-one")):
            with self.assertRaisesRegex(StationError, "FLASH_OUTCOME_UNKNOWN_DO_NOT_RETRY"):
                factory.install(self.ctx, "initial", connector=lambda *args: ssh)
        saved = private.read_json(self.root / "factory-unit.json")
        self.assertEqual(saved["initial_attempt"]["state"], "unknown")
        with patch.object(factory, "operator_terminal"), patch.object(factory.network, "audit") as audit:
            with self.assertRaisesRegex(StationError, "PREVIOUS_FLASH_ATTEMPT_REQUIRES_REVIEW"):
                factory.install(self.ctx, "initial", connector=lambda *args: self.fail("must not reconnect"))
        audit.assert_not_called()

    def test_final_requires_initramfs_layout_profile_and_own_factory(self):
        self.ctx["partition_md5"] = {"mtd4": "1" * 32}
        script = factory.final_script(self.ctx, raw_mtd(factory.FINAL_LAYOUT), "/tmp/teavpn-station.ABCDEF")
        self.assertLess(script.index("/sbin/sysupgrade -T"), script.index("/sbin/sysupgrade -n"))
        self.assertNotIn("sysupgrade -F", script)
        self.assertNotIn("ubiformat", script)
        self.assertIn("/etc/teavpn/bootstrap.json", script)
        self.assertIn("md5sum /dev/mtd3", script)
        with self.assertRaises(StationError):
            factory.final_script(self.ctx, raw_mtd(factory.FACTORY_LAYOUT), "/tmp/teavpn-station.ABCDEF")

    def test_modified_layout_or_staging_path_is_rejected_before_script(self):
        self.ctx["partition_md5"] = {"mtd" + str(i): "1" * 32 for i in range(13)}
        with self.assertRaises(StationError):
            factory.initial_script(self.ctx, raw_mtd(factory.FACTORY_LAYOUT).replace(b'"Factory"', b'"other"'), "/tmp/teavpn-station.ABCDEF")
        with self.assertRaises(StationError):
            factory.initial_script(self.ctx, raw_mtd(factory.FACTORY_LAYOUT), "/tmp/path; reboot")

    def test_final_boot_confirmation_stops_on_either_independent_identity_guard(self):
        self.ctx['partition_md5'] = {'mtd4': '1' * 32}
        class CheckSSH:
            fingerprint = 'SHA256:' + 'a' * 43
            def __init__(self, bad): self.bad = bad
            def authenticate(self): pass
            def close(self): pass
            def command(self, text):
                if text == 'ubus call system board':
                    return json.dumps({'board_name': 'xiaomi,mi-router-ax3000t', 'rootfs_type': 'squashfs', 'release': {'version':'25.12.6','target':'mediatek/filogic'}}).encode()
                # Execute two actual shell tests with independent failure values;
                # without set -e, a failed first check would be masked by the last.
                first, second = ('false', 'true') if self.bad == 'bootstrap' else ('true', 'false')
                shell = text.splitlines()[0] + '\n' + first + '\n' + second + '\n'
                if subprocess.run(['/bin/sh'], input=shell, text=True, capture_output=True).returncode:
                    raise StationError('SSH_COMMAND_FAILED')
                return b''
        for bad in ('bootstrap', 'factory'):
            with (patch.object(factory, 'operator_terminal'), patch.object(factory.network, 'audit', return_value={'target':'192.168.32.1'}),
                  patch('builtins.input', return_value='SHA256:' + 'a'*43), self.assertRaises(StationError)):
                factory.check_final(self.ctx, connector=lambda *args: CheckSSH(bad))
            self.assertNotIn('final_boot_verified', self.ctx['unit'])

    def test_mismatched_hostkey_closes_transport_before_password_auth(self):
        class Transport:
            def __init__(self, socket): self.closed = False; self.auth_calls = 0
            def start_client(self, timeout): pass
            def get_remote_server_key(self): return SimpleNamespace(asbytes=lambda: b'test public key')
            def close(self): self.closed = True
            def auth_password(self, *args): self.auth_calls += 1
        connection = SimpleNamespace(close=lambda: None)
        transport = Transport(connection)
        with patch.dict(sys.modules, {'paramiko': SimpleNamespace(Transport=lambda sock: transport)}), patch.object(factory.socket, 'create_connection', return_value=connection):
            with self.assertRaisesRegex(StationError, 'UNIT_SSH_HOSTKEY_MISMATCH'):
                factory.SSH({'target':'192.168.31.1','source_ip':'192.168.31.2'}, 'SHA256:' + 'z'*43)
        self.assertTrue(transport.closed)
        self.assertEqual(transport.auth_calls, 0)

    def test_official_fetch_promotes_only_a_complete_pinned_digest(self):
        data = b'official public test firmware bytes'
        lock = {'base_url':'https://downloads.openwrt.org/releases/25.12.6/targets/mediatek/filogic/',
                'initial_image':{'name':'official-test.ubi','sha256':hashlib.sha256(data).hexdigest()}}
        fake_build = SimpleNamespace(read_json=lambda p: lock, validate_lock=lambda v: v, sha256=lambda p: hashlib.sha256(p.read_bytes()).hexdigest())
        class Response(io.BytesIO):
            status = 200
            def geturl(self): return lock['base_url'] + lock['initial_image']['name']
        class Opener:
            def open(self, request, timeout): return Response(data)
        with patch.object(factory, 'source_module', return_value=fake_build):
            result = factory.fetch_official(self.root, opener=Opener())
        self.assertEqual(result.read_bytes(), data)
        result.unlink()
        lock['initial_image']['sha256'] = '0' * 64
        with patch.object(factory, 'source_module', return_value=fake_build), self.assertRaisesRegex(StationError, 'OFFICIAL_SOURCE_DIGEST_MISMATCH'):
            factory.fetch_official(self.root, opener=Opener())
        self.assertFalse(result.exists())
        self.assertEqual(list(result.parent.glob('.official-*')), [])


if __name__ == "__main__":
    unittest.main()
