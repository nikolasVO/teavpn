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
from unittest.mock import Mock, patch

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

    def test_unlock_worker_loads_approved_modules_from_verified_source_in_private_cwd(self):
        """Exercise the real child wrapper and the upstream loader's failure mode.

        Tiny fixture modules never import requests/SSH implementations, contact
        a router or write firmware. The cwd intentionally has no connect6.py.
        """
        source = self.home / "verified-source"; source.mkdir()
        work = self.home / "isolated-work"; work.mkdir()
        (source / "requests.py").write_text("class Session:\n def request(self,*a,**k): return k\nclass sessions:\n Session=Session\n")
        (source / "gateway.py").write_text('''import importlib.util,sys
class ExploitFixed(Exception): pass
class ExploitNotWorked(Exception): pass
class Gateway:
 def detect_device(self):
  self.device_name='RD23';self.rom_version='1.0.90';self.mac_address='00:11:22:33:44:55';self.device_info={'id':'public-fixture-serial'}
def import_module(mod_name,gw):
 spec=importlib.util.spec_from_file_location(mod_name,f'{mod_name}.py')
 module=importlib.util.module_from_spec(spec)
 sys.modules[mod_name]=module
 if gw is not None: module.inited_gw=gw
 spec.loader.exec_module(module)
''')
        (source / "connect6.py").write_text("import gateway\nassert inited_gw.device_name=='RD23'\nraise gateway.ExploitNotWorked('fixture method unavailable')\n")
        (source / "connect5.py").write_text("import gateway\nassert inited_gw.device_info['id']=='public-fixture-serial'\nraise gateway.ExploitFixed('fixture method fixed')\n")
        (source / "connect7.py").write_text("from pathlib import Path\nimport sys\nassert sys.modules['connect7'].inited_gw is inited_gw\nassert Path(__file__).parent != Path.cwd()\nPath('private-success.txt').write_text('approved modules loaded')\n")
        (source / "connect.py").write_text('''import gateway,builtins
gw=gateway.Gateway();gw.detect_device()
assert builtins.input('Enter device WEB password: ')=='super-secret'
for name in ('connect6','connect5','connect7'):
 try:
  gateway.import_module(name,gw)
  break
 except (gateway.ExploitFixed,gateway.ExploitNotWorked):
  continue
else: raise AssertionError('No reviewed module loaded')
for name in ('connect8','../connect7','connect7.py'):
 try: gateway.import_module(name,gw)
 except RuntimeError as error: assert str(error)=='UNAPPROVED_SSH_TOOL_MODULE'
 else: raise AssertionError('Unapproved module accepted')
''')
        before = {path.name: path.read_bytes() for path in source.iterdir()}
        data = {"source": str(source), "source_ip": "192.168.31.22", "ip": "192.168.31.1",
                "mac": self.identity["mac"], "serial": "public-fixture-serial", "web_password": "super-secret"}
        result = subprocess.run([sys.executable, "-c", steps.XMIR_CHILD], input=json.dumps(data).encode(), capture_output=True, cwd=work)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual((work / "private-success.txt").read_text(), "approved modules loaded")
        self.assertFalse((work / "connect6.py").exists())
        self.assertEqual({path.name: path.read_bytes() for path in source.iterdir()}, before)
        self.assertNotIn(b"super-secret", result.stdout + result.stderr)
        # Directly executing the fixture's unmodified, cwd-relative loader
        # reproduces the old error without executing an exploit module.
        reproduction = subprocess.run([sys.executable, "-B", "-c", "import sys;sys.path.insert(0,sys.argv[1]);import gateway;gateway.import_module('connect6',None)", str(source)],
                                      capture_output=True, cwd=work)
        self.assertNotEqual(reproduction.returncode, 0)
        self.assertIn(b"FileNotFoundError", reproduction.stderr)
        self.assertIn(b"connect6.py", reproduction.stderr)

    def test_owned_open_ssh_resumes_without_exploit_tool_or_authentication(self):
        fingerprint = "SHA256:" + "a" * 43
        context = factory.workspace_unit(self.home, self.config, self.router_id)
        steps.record_unlock(context, self.identity, fingerprint)
        password = Mock(side_effect=AssertionError("Already enabled SSH must not prompt for the factory web password"))
        with patch.object(factory, "operator_terminal"), patch.object(steps, "detect", return_value=self.identity), patch.object(steps.network, "audit", return_value=self.route), patch.object(steps, "_ssh_banner", return_value=True), patch.object(steps, "_ssh_fingerprint", return_value=fingerprint), patch.object(steps, "verify_xmir") as verify, patch.object(steps, "_run_private") as worker:
            result = steps.enable_ssh(self.home, self.config, self.router_id, password)
        self.assertEqual(result["root_password"], "root")
        self.assertFalse(result["password_required"])
        verify.assert_not_called(); worker.assert_not_called()
        password.assert_not_called()

    def test_unknown_open_ssh_requires_password_without_guessing_or_repeating_exploit(self):
        password = Mock(side_effect=AssertionError("Unknown open SSH needs a later root prompt, not a factory web prompt"))
        with patch.object(factory, "operator_terminal"), patch.object(steps, "detect", return_value=self.identity), patch.object(steps.network, "audit", return_value=self.route), patch.object(steps, "_ssh_banner", return_value=True), patch.object(steps, "_ssh_fingerprint", return_value="SHA256:" + "a" * 43), patch.object(steps, "verify_xmir") as verify, patch.object(steps, "_run_private") as worker:
            result = steps.enable_ssh(self.home, self.config, self.router_id, password)
        self.assertIsNone(result["root_password"])
        self.assertTrue(result["password_required"])
        verify.assert_not_called(); worker.assert_not_called()
        password.assert_not_called()

    def test_closed_ssh_evaluates_factory_password_once_and_rejects_empty_before_worker(self):
        password = Mock(return_value="")
        with patch.object(factory, "operator_terminal"), patch.object(steps, "detect", return_value=self.identity), patch.object(steps.network, "audit", return_value=self.route), patch.object(steps, "_ssh_banner", return_value=False), patch.object(steps, "verify_xmir") as verify, patch.object(steps, "_run_private") as worker:
            with self.assertRaisesRegex(StationError, "FACTORY_WEB_PASSWORD_REQUIRED"):
                steps.enable_ssh(self.home, self.config, self.router_id, password)
        password.assert_called_once_with()
        verify.assert_not_called(); worker.assert_not_called()

    def test_saved_unlock_cannot_authorize_a_changed_host_key(self):
        context = factory.workspace_unit(self.home, self.config, self.router_id)
        steps.record_unlock(context, self.identity, "SHA256:" + "a" * 43, origin="owner_terminal_witness")
        with patch.object(factory, "operator_terminal"), patch.object(steps, "detect", return_value=self.identity), patch.object(steps.network, "audit", return_value=self.route), patch.object(steps, "_ssh_banner", return_value=True), patch.object(steps, "_ssh_fingerprint", return_value="SHA256:" + "b" * 43), patch.object(steps, "_run_private") as worker:
            with self.assertRaisesRegex(StationError, "SSH_UNLOCK_RECEIPT_MISMATCH"):
                steps.enable_ssh(self.home, self.config, self.router_id, "not-used")
        worker.assert_not_called()

    def test_success_receipt_is_saved_before_separate_manual_trust_stage(self):
        fingerprint = "SHA256:" + "a" * 43
        with patch.object(factory, "operator_terminal"), patch.object(steps, "detect", return_value=self.identity), patch.object(steps.network, "audit", return_value=self.route), patch.object(steps, "_ssh_banner", side_effect=[False, True]), patch.object(steps, "_ssh_fingerprint", return_value=fingerprint), patch.object(steps, "verify_xmir", return_value=(self.home / "source", Path(sys.executable))), patch.object(steps, "_run_private") as worker, patch("socket.socket"):
            result = steps.enable_ssh(self.home, self.config, self.router_id, "private-web-password")
        saved = factory.workspace_unit(self.home, self.config, self.router_id)["unit"]
        self.assertEqual(saved["ssh_unlock"]["fingerprint"], fingerprint)
        self.assertEqual(saved["ssh_unlock"]["identity"]["mac"], self.identity["mac"])
        self.assertNotIn("factory_fingerprint", saved)
        self.assertNotIn("backup_dir", saved)
        self.assertNotIn("initial_attempt", saved)
        self.assertEqual(result["root_password"], "root")
        self.assertEqual(saved["ssh_unlock"]["password_mode"], "xmir_temporary_root")
        self.assertNotIn("private-web-password", json.dumps(saved))
        worker.assert_called_once()

    def test_unauthenticated_key_probe_never_calls_authenticate_and_always_closes(self):
        connection = Mock(fingerprint="SHA256:" + "a" * 43)
        connection.authenticate.side_effect = AssertionError("No authentication is allowed during the probe")
        connector = Mock(return_value=connection)
        self.assertEqual(steps._ssh_fingerprint(self.route, connector=connector), "SHA256:" + "a" * 43)
        connector.assert_called_once_with(self.route)
        connection.authenticate.assert_not_called()
        connection.close.assert_called_once()

    def test_banner_probe_only_reads_identification_and_never_sends_credentials(self):
        connection = Mock()
        connection.__enter__ = Mock(return_value=connection)
        connection.__exit__ = Mock(return_value=False)
        connection.recv.side_effect = [b"SSH-2.0-drop", b"bear_2020.81\r\ntrailing-kex-data"]
        with patch("socket.create_connection", return_value=connection):
            self.assertTrue(steps._ssh_banner(self.route))
        connection.send.assert_not_called(); connection.sendall.assert_not_called()
        connection.recv.side_effect = [b"HTTP/1.1 200 OK\r\n"]
        with patch("socket.create_connection", return_value=connection):
            with self.assertRaisesRegex(StationError, "FACTORY_SSH_BANNER_UNCONFIRMED"):
                steps._ssh_banner(self.route)


if __name__ == "__main__":
    unittest.main()
