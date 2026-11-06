from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import xmir_terminal


class InteractiveEntryGuardTests(unittest.TestCase):
    @patch("xmir_terminal.runpy.run_path")
    @patch("xmir_terminal.audit")
    def test_wifi_selection_without_unlock_action_does_not_contact_router(self, audit, run):
        with patch("sys.argv", ["xmir_terminal.py", "--transport", "wifi"]):
            self.assertEqual(xmir_terminal.main(), 2)
        audit.assert_not_called()
        run.assert_not_called()

    @patch("xmir_terminal.runpy.run_path")
    @patch("xmir_terminal.audit")
    def test_no_action_flag_never_runs_upstream(self, audit, run):
        with patch("sys.argv", ["xmir_terminal.py"]):
            self.assertEqual(xmir_terminal.main(), 2)
        audit.assert_not_called()
        run.assert_not_called()

    @patch("xmir_terminal.runpy.run_path")
    @patch("xmir_terminal.audit")
    def test_captured_tool_session_never_runs_upstream(self, audit, run):
        with patch("sys.argv", ["xmir_terminal.py", "--connect-ssh"]), patch("sys.stdin.isatty", return_value=False):
            self.assertEqual(xmir_terminal.main(), 2)
        audit.assert_not_called()
        run.assert_not_called()

    @patch("xmir_terminal.runpy.run_path")
    @patch("xmir_terminal.audit", return_value={"ready": False, "read_only": True})
    @patch("xmir_terminal.verify_source")
    def test_failed_network_gate_never_runs_upstream(self, verify, audit, run):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / ("xmir-patcher-" + xmir_terminal.COMMIT)
            root.mkdir()
            verify.return_value = root / "source"
            with patch("sys.argv", ["xmir_terminal.py", "--connect-ssh", "--tool-root", str(root)]), patch("sys.stdin.isatty", return_value=True), patch("sys.stdout.isatty", return_value=True), patch.dict("os.environ", {"TERM_PROGRAM": "Apple_Terminal"}):
                self.assertEqual(xmir_terminal.main(), 2)
        audit.assert_called_once()
        run.assert_not_called()

    @patch("xmir_terminal.runpy.run_path")
    @patch("xmir_terminal.audit", return_value={"ready": False, "transport": "wifi"})
    @patch("xmir_terminal.verify_source")
    def test_native_wifi_unlock_passes_explicit_transport_and_stops_on_failed_gate(self, verify, audit, run):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / ("xmir-patcher-" + xmir_terminal.COMMIT)
            root.mkdir()
            verify.return_value = root / "source"
            with patch("sys.argv", ["xmir_terminal.py", "--connect-ssh", "--transport", "wifi", "--tool-root", str(root)]), patch("sys.stdin.isatty", return_value=True), patch("sys.stdout.isatty", return_value=True), patch.dict("os.environ", {"TERM_PROGRAM": "Apple_Terminal"}):
                self.assertEqual(xmir_terminal.main(), 2)
        audit.assert_called_once_with(transport="wifi")
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
