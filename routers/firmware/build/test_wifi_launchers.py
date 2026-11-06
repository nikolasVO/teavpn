from pathlib import Path
import stat
import tempfile
import unittest

import prepare_wifi_launchers as launchers


class WifiLauncherTests(unittest.TestCase):
    def test_explicit_wifi_launchers_are_private_and_preserve_wired_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / ("xmir-patcher-" + launchers.COMMIT)
            (root / "venv/bin").mkdir(parents=True)
            (root / "venv/bin/python").write_text("not executed")
            wired = root / "Enable-SSH-RD23.command"
            wired.write_text("wired default remains")
            paths = launchers.prepare(root)
            self.assertEqual(len(paths), 3)
            self.assertEqual(wired.read_text(), "wired default remains")
            self.assertEqual(stat.S_IMODE(root.stat().st_mode), 0o700)
            for path in paths:
                self.assertTrue(path.name.endswith("-WiFi.command"))
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)
                self.assertIn("--transport wifi", path.read_text())
                self.assertNotIn("install_fw", path.read_text())
                self.assertNotIn("mtd write", path.read_text())

    def test_launcher_symlink_is_never_followed_or_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / ("xmir-patcher-" + launchers.COMMIT)
            (root / "venv/bin").mkdir(parents=True)
            (root / "venv/bin/python").write_text("not executed")
            other = Path(directory) / "private-original"
            other.write_text("must remain")
            (root / "Preflight-RD23-WiFi.command").symlink_to(other)
            with self.assertRaises(ValueError):
                launchers.prepare(root)
            self.assertEqual(other.read_text(), "must remain")


if __name__ == "__main__":
    unittest.main()
