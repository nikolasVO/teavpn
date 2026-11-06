"""Execute only generated shell against temporary files and fake service tools."""
import ast
import hashlib
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "routers/firmware/artifacts/mobile-router-20261106/live_mobile_check.py"


@unittest.skipUnless(SCRIPT.exists(), "Private operator helper is not in public firmware downloads")
class MobileRuntimeInstallTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.bin = self.base / "bin"; self.bin.mkdir()
        self.runtime = self.base / "runtime"; self.runtime.mkdir()
        self.stage = self.base / "stage"; self.stage.mkdir()
        self.backup = self.base / "backup"
        self.running = self.base / "running"; self.running.touch()
        self.protected = self.base / "network"; self.protected.write_text("preserve network and passwords")
        self.old = {"api.py": b"# original API\n", "fleet_agent.py": b"# original fleet agent\n"}
        self.new = {"api.py": b"# updated API\n", "fleet_agent.py": b"print('{}')\n"}
        self.before = {str(self.protected): self.digest(self.protected.read_bytes())}
        self.after = dict(self.before)
        for name in self.old:
            (self.runtime / name).write_bytes(self.old[name]); (self.stage / name).write_bytes(self.new[name])
            self.before["/usr/lib/teavpn/" + name] = self.digest(self.old[name])
            self.after["/usr/lib/teavpn/" + name] = self.digest(self.new[name])
        # Compile just the pure generator. The private pilot connector and its
        # SSH/password helpers are never imported or called by an offline test.
        tree = ast.parse(SCRIPT.read_text())
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "install_script")
        namespace = {"Path": Path, "shlex": shlex}
        exec(compile(ast.Module(body=[function], type_ignores=[]), "<pure-install-generator>", "exec"), namespace)
        self.generate = namespace["install_script"]
        self.service = self.bin / "service"
        self.tool("service", """#!/bin/sh
case "$1" in
 stop) rm -f "$STATE_RUNNING"; if [ "$FAULT" = hup ]; then kill -HUP "$PPID"; fi;;
 start) if [ "$FAULT" = start ] && [ ! -e "$FAULT_DONE" ]; then touch "$FAULT_DONE"; exit 1; fi; touch "$STATE_RUNNING";;
 *) exit 2;;
esac
""")
        self.tool("python3", """#!/bin/sh
if [ "$1" = - ] && [ "$2" = teavpn-fleet ]; then
 cat >/dev/null
 test -e "$STATE_RUNNING"
 exit $?
fi
exec "$REAL_PYTHON" "$@"
""")
        self.tool("cp", """#!/bin/sh
source=$1
[ "$1" != -p ] || source=$2
case "$source" in
 *stage/fleet_agent.py*) if [ "$FAULT" = copy ]; then exit 6; fi;;
 *backup/fleet_agent.py*) if [ "$FAULT" = rollback ]; then exit 7; fi;;
esac
exec /bin/cp "$@"
""")
        self.tool("mv", """#!/bin/sh
case "$*" in
 *fleet_agent.py.mobile-new*) if [ "$FAULT" = rollback ]; then exit 8; fi;;
esac
exec /bin/mv "$@"
""")

    @staticmethod
    def digest(value):
        return hashlib.sha256(value).hexdigest()

    def tool(self, name, code):
        path = self.bin / name; path.write_text(code); path.chmod(0o755)

    def execute(self, fault=""):
        script = self.generate(str(self.stage), str(self.backup), self.before, self.after, str(self.service))
        script = script.replace("/usr/lib/teavpn/", str(self.runtime) + "/")
        return subprocess.run(["/bin/sh"], input=script, text=True, capture_output=True, timeout=12,
            env={**os.environ, "PATH": str(self.bin) + os.pathsep + os.environ["PATH"], "REAL_PYTHON": sys.executable,
                 "STATE_RUNNING": str(self.running), "FAULT": fault, "FAULT_DONE": str(self.base / "fault-once")})

    def assert_restored(self, result):
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("RUNTIME_INSTALL_FAILED_PREVIOUS_FILES_RESTORED", result.stderr)
        for name in self.old:
            self.assertEqual((self.runtime / name).read_bytes(), self.old[name])
        self.assertTrue(self.running.exists())
        self.assertEqual(self.protected.read_text(), "preserve network and passwords")

    def test_success_checks_running_worker_and_preserves_network(self):
        result = self.execute()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"worker_running":true', result.stdout)
        for name in self.new:
            self.assertEqual((self.runtime / name).read_bytes(), self.new[name])
        self.assertTrue(self.running.exists())

    def test_copy_failure_after_first_file_restores_both_and_service(self):
        self.assert_restored(self.execute("copy"))

    def test_service_start_failure_restores_previous_runtime(self):
        self.assert_restored(self.execute("start"))

    def test_hangup_after_stop_runs_exit_rollback(self):
        # Send the signal only once, so the fake service cannot interrupt the
        # already-running rollback during its own defensive stop.
        code = self.service.read_text().replace('if [ "$FAULT" = hup ]; then', 'if [ "$FAULT" = hup ] && [ ! -e "$FAULT_DONE" ]; then touch "$FAULT_DONE";')
        self.service.write_text(code)
        self.assert_restored(self.execute("hup"))

    def test_unconfirmed_rollback_is_explicit(self):
        result = self.execute("rollback")
        self.assertEqual(result.returncode, 71, result.stderr)
        self.assertIn("RUNTIME_INSTALL_ROLLBACK_UNCONFIRMED", result.stderr)
        self.assertNotIn('"runtime_updated":true', result.stdout)

    def test_changed_baseline_aborts_before_stopping_service(self):
        self.protected.write_text("external network change")
        result = self.execute()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.backup.exists())
        self.assertTrue(self.running.exists())
        self.assertEqual((self.runtime / "api.py").read_bytes(), self.old["api.py"])


if __name__ == "__main__":
    unittest.main()
