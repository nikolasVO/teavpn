"""Event-loop regressions against the real ucode controller with mocked IO."""
from pathlib import Path
import shutil
import subprocess
import unittest


class ControllerTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is required for deterministic uloop harness")
    def test_management_supervisor_recovers_without_the_vpn_controller(self):
        result = subprocess.run(["node", str(Path(__file__).with_name("fleet_controller_harness.mjs"))], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node is required for deterministic uloop harness")
    def test_serialization_events_deadlines_and_expiry(self):
        harness = Path(__file__).with_name("controller_harness.mjs")
        result = subprocess.run(["node", str(harness)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.count("ok - "), 26, result.stdout)


if __name__ == "__main__":
    unittest.main()
