import io
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from teavpn_station import StationError, factory, installer_steps as steps, private


class InstallerStepsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve()
        self.router_id = "new-box-002"
        self.config = {"targets": {self.router_id: {"ip": "192.168.31.1", "interface": "en0", "isolation_id": "two"}}}
        self.route = {"target": "192.168.31.1", "source_ip": "192.168.31.22"}
        self.identity = {"model": "RD23", "firmware_version": "1.0.90", "mac": "00:11:22:33:44:55"}

    def test_detect_binds_new_unit_and_blocks_another_box_at_same_address(self):
        with patch.object(steps.network, "audit", return_value=self.route), patch.object(steps.readiness, "factory_identity", return_value=self.identity):
            self.assertEqual(steps.detect(self.home, self.config, self.router_id), self.identity)
        changed = {**self.identity, "mac": "00:11:22:33:44:66"}
        with patch.object(steps.network, "audit", return_value=self.route), patch.object(steps.readiness, "factory_identity", return_value=changed):
            with self.assertRaisesRegex(StationError, "DIFFERENT_FACTORY_UNIT_ON_RESUME"):
                steps.detect(self.home, self.config, self.router_id)

    def test_detect_route_change_does_not_persist_candidate_identity(self):
        with patch.object(steps.network, "audit", side_effect=[self.route, {**self.route, "source_ip": "192.168.31.23"}]), patch.object(steps.readiness, "factory_identity", return_value=self.identity):
            with self.assertRaisesRegex(StationError, "LOCAL_ROUTE_CHANGED"):
                steps.detect(self.home, self.config, self.router_id)
        self.assertFalse((self.home / "devices" / self.router_id / "factory-unit.json").exists())

    def test_password_supplier_only_authenticates_after_connector_checks_pin(self):
        calls = []
        class Session:
            def __init__(self, route, pin):
                calls.append(("connect", pin))
                if pin != "expected":
                    raise StationError("UNIT_SSH_HOSTKEY_MISMATCH")
            def authenticate(self, value):
                calls.append(("auth", value))
        connect = steps.credential_connector(lambda: calls.append(("prompt",)) or "hidden-value", Session)
        with self.assertRaises(StationError):
            connect(self.route, "other")
        self.assertEqual(calls, [("connect", "other")])
        session = connect(self.route, "expected")
        session.authenticate()
        self.assertEqual(calls[-2:], [("prompt",), ("auth", "hidden-value")])

    def test_private_subprocess_output_never_reaches_terminal_or_exception(self):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            with self.assertRaises(StationError) as failure:
                steps._run_private([sys.executable, "-c", "import sys;print('secret-credential');sys.exit(7)"])
        self.assertEqual(str(failure.exception), "LOCAL_INSTALLER_COMMAND_FAILED")
        self.assertNotIn("secret-credential", output.getvalue())

    def test_builder_refuses_windows_before_any_process_runs(self):
        with patch.object(steps.sys, "platform", "win32"), patch.object(steps.subprocess, "run") as run:
            with self.assertRaisesRegex(StationError, "PERSONALIZED_BUILD_REQUIRES_MAC_OR_LINUX_BUILDER"):
                steps.ensure_builder()
        run.assert_not_called()

    def test_personalized_build_requires_own_pin_backup_and_profile(self):
        with patch.object(steps, "ensure_builder", return_value={"build_dir": "builder", "python": sys.executable}), patch.object(steps, "_run_private") as run:
            with self.assertRaisesRegex(StationError, "OWN_PIN_BACKUP_PROFILE_REQUIRED"):
                steps.build_profile(self.home, self.config, self.router_id)
        run.assert_not_called()

    def test_existing_release_is_reverified_without_another_build(self):
        context = factory.workspace_unit(self.home, self.config, self.router_id)
        profile = context["workspace"] / "profiles" / "0123456789abcdef"
        release = private.directory(profile / "release")
        context["unit"].update(factory_fingerprint="own-pin", backup_dir="own-backup", profile_id=profile.name, release_dir=str(release))
        factory.save_unit(context)
        expected = {"own": "reverified"}
        with patch.object(steps, "ensure_builder", return_value={"build_dir": "builder", "python": sys.executable}), patch.object(steps, "_run_private") as run, patch.object(factory, "plan", return_value=expected) as plan:
            self.assertEqual(steps.build_profile(self.home, self.config, self.router_id), expected)
        run.assert_not_called()
        plan.assert_called_once_with(self.home, self.config, self.router_id)

    def test_xmir_archive_mismatch_blocks_execution(self):
        root = self.home / ("xmir-patcher-" + steps.XMIR_COMMIT)
        root.mkdir(); (root / "upstream.zip").write_bytes(b"unreviewed")
        with self.assertRaisesRegex(StationError, "PINNED_SSH_TOOL_ARCHIVE_MISMATCH"):
            steps.verify_xmir(root)

    def test_interrupted_readonly_backup_resumes_without_recopying_verified_parts(self):
        context = factory.workspace_unit(self.home, self.config, self.router_id)
        context["unit"]["factory_fingerprint"] = "SHA256:" + "a" * 43
        factory.save_unit(context)
        parts = {"mtd" + str(i): ("own-unit-partition-" + str(i)).encode() for i in range(13)}
        layout = [(row[0], len(parts["mtd" + str(i)])) for i, row in enumerate(factory.FACTORY_LAYOUT)]
        raw = ("dev: size erasesize name\n" + "".join('mtd%d: %08x 00020000 "%s"\n' % (i, row[1], row[0]) for i, row in enumerate(layout))).encode()
        reads, fail = [], {"at": "mtd2"}
        class Session:
            def __init__(self, route, pin): pass
            def authenticate(self): pass
            def close(self): pass
            def command(self, command, **kwargs):
                if command == "cat /proc/mtd": return raw
                if command.startswith("grep "): return b""
                if command.startswith("md5sum /dev/"):
                    name = command.rsplit("/", 1)[1]
                    return (hashlib.md5(parts[name]).hexdigest() + "  /dev/" + name + "\n").encode()
                if command.startswith("dd if=/dev/"):
                    name = command.split("/dev/", 1)[1].split()[0]
                    reads.append(name)
                    if fail["at"] == name:
                        kwargs["sink"](parts[name][:1])
                        raise StationError("TEST_READ_INTERRUPTED")
                    kwargs["sink"](parts[name]); return b""
                raise AssertionError(command)
        with patch.object(factory, "operator_terminal"), patch.object(factory.network, "audit", return_value=self.route), patch.object(factory.readiness, "factory_identity", return_value=self.identity), patch.object(factory, "FACTORY_LAYOUT", layout), redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(StationError, "TEST_READ_INTERRUPTED"):
                factory.backup(self.home, self.config, self.router_id, connector=Session)
            self.assertEqual(reads, ["mtd0", "mtd1", "mtd2"])
            reads.clear(); fail["at"] = None
            report = factory.backup(self.home, self.config, self.router_id, connector=Session)
            self.assertTrue(report["complete"])
            self.assertEqual(reads, ["mtd" + str(i) for i in range(2, 13)])
            self.assertEqual(len(list((context["workspace"] / "backup").glob("mtd2.partial-*"))), 1)
            reads.clear()
            factory.backup(self.home, self.config, self.router_id, connector=Session)
            self.assertEqual(reads, [])
            parts["mtd0"] = b"different device data"
            with self.assertRaisesRegex(StationError, "EXISTING_BACKUP_READBACK_OR_REMOTE_MISMATCH"):
                factory.backup(self.home, self.config, self.router_id, connector=Session)

    def test_unlock_worker_restricts_listener_and_identity_and_password_prompt(self):
        # Offline executable fixture: no socket or router is accessed.
        source = self.home / "fixture-source"; source.mkdir()
        (source / "requests.py").write_text("class Session:\n def request(self,*a,**k): return k\nclass sessions:\n Session=Session\n")
        (source / "gateway.py").write_text("class Gateway:\n def detect_device(self):\n  self.device_name='RD23';self.rom_version='1.0.90';self.mac_address='00:11:22:33:44:55'\n")
        (source / "connect.py").write_text("""import gateway, http.server, requests, builtins
gateway.Gateway().detect_device()
assert builtins.input('Enter device WEB password: ') == 'super-secret'
try: builtins.input('another password: ')
except RuntimeError: pass
else: raise AssertionError('Unexpected prompt was accepted')
assert http.server.HTTPServer.verify_request(None,None,('192.168.31.1',123))
assert not http.server.HTTPServer.verify_request(None,None,('192.168.31.2',123))
try: http.server.HTTPServer.__init__(None,('0.0.0.0',9000),None)
except RuntimeError: pass
else: raise AssertionError('Unexpected listener was accepted')
request=requests.Session().request('GET','http://fixture')
assert request['allow_redirects'] is False
""")
        data = {"source": str(source), "source_ip": "192.168.31.22", "ip": "192.168.31.1", "mac": self.identity["mac"], "web_password": "super-secret"}
        result = subprocess.run([sys.executable, "-c", steps.XMIR_CHILD], input=json.dumps(data).encode(), capture_output=True, cwd=self.home)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        data["mac"] = "00:11:22:33:44:66"
        result = subprocess.run([sys.executable, "-c", steps.XMIR_CHILD], input=json.dumps(data).encode(), capture_output=True, cwd=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(b"super-secret", result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main()
