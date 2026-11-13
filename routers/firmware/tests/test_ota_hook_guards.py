"""Network events must not import an application generation during replacement."""
import os
from pathlib import Path
import subprocess
import shutil
import tempfile
import unittest

FILES = Path(__file__).resolve().parents[1] / "package/files"


class OTAHookGuards(unittest.TestCase):
    def test_maintenance_and_failed_recovery_skip_mutable_python_on_network_events(self):
        hooks = ("usr/lib/teavpn/firewall-hook", "etc/hotplug.d/iface/95-teavpn-dhcp-recheck",
                 "etc/hotplug.d/iface/96-teavpn-devices")
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "devices.json").write_text("{}")
            (root / "networking.py").write_text("# isolated handler fixture\n")
            uci = root / "uci"
            uci.write_text("#!/bin/sh\necho interface\n")
            uci.chmod(0o755)
            for hook in hooks:
                with self.subTest(hook=hook):
                    source = (FILES / hook).read_text().replace("/etc/teavpn/ota", str(root / "ota"))
                    source = source.replace("/etc/teavpn/devices.json", str(root / "devices.json"))
                    source = source.replace("/usr/lib/teavpn/networking.py", str(root / "networking.py"))
                    # A forbidden Python call is observable and cannot touch a
                    # real router or the developer's configuration.
                    source = source.replace("/usr/bin/python3", shutil.which("false"))
                    (root / "ota").mkdir(exist_ok=True)
                    env = {**os.environ, "PATH": str(root) + ":/usr/bin:/bin", "ACTION": "ifup", "INTERFACE": "wan"}
                    for marker in ("maintenance", "recovery-blocked"):
                        (root / "ota" / marker).touch()
                        result = subprocess.run(["/bin/sh"], input=source, text=True, env=env, capture_output=True)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        (root / "ota" / marker).unlink()
                    result = subprocess.run(["/bin/sh"], input=source, text=True, env=env, capture_output=True)
                    self.assertNotEqual(result.returncode, 0, "The fake mutable handler must be reached without a guard")
