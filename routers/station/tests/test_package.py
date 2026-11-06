import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import subprocess
import sys
import zipfile

SPEC = importlib.util.spec_from_file_location("package_station", Path(__file__).resolve().parents[1] / "package_station.py")
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


class DistributionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "station"
        self.source.mkdir()
        for name in builder.REQUIRED:
            (self.source / name).write_text("# generic station source\n")
        module = self.source / "teavpn_station"
        module.mkdir()
        (module / "__init__.py").write_text("")
        (module / "agent.py").write_text("# no device credentials\n")

    def test_private_workspaces_tokens_and_backups_never_enter_download(self):
        for name in ("config.json", "credentials.json", "ACCESS.txt", "mtd0.bin", "profile.json"):
            (self.source / name).write_text("PRIVATE_SENTINEL")
        (self.source / "teavpn_station" / "credentials.json").write_text("PRIVATE_SENTINEL")
        result = builder.package(self.root / "output", self.source)
        with zipfile.ZipFile(self.root / "output" / result["filename"]) as archive:
            self.assertEqual(len(archive.namelist()), len(builder.REQUIRED) + 2 + len(builder.VERIFIERS))
            self.assertFalse(any(b"PRIVATE_SENTINEL" in archive.read(name) for name in archive.namelist()))

    def test_download_is_reproducible_and_executable_launcher_mode_is_kept(self):
        first = builder.package(self.root / "first", self.source)
        second = builder.package(self.root / "second", self.source)
        self.assertEqual(first, second)
        with zipfile.ZipFile(self.root / "first" / first["filename"]) as archive:
            entry = archive.getinfo("TeaVPN-Station/Start-Station.command")
            self.assertEqual((entry.external_attr >> 16) & 0o777, 0o755)
        self.assertTrue(first["url"].startswith("/router-tools/teavpn-station-"))
        self.assertIn("verifiers/release-lock.json", first["files"])

    def test_symlink_source_cannot_leak_a_private_file(self):
        secret = self.root / "private.py"
        secret.write_text("PRIVATE_SENTINEL")
        (self.source / "teavpn_station" / "leak.py").symlink_to(secret)
        with self.assertRaises(ValueError):
            builder.package(self.root / "output", self.source)

    def test_download_bundle_loads_verifiers_without_a_sibling_firmware_repository(self):
        output = self.root / 'bundle'
        result = builder.package(output)
        extracted = self.root / 'unpacked'
        with zipfile.ZipFile(output / result['filename']) as archive:
            archive.extractall(extracted)
        standalone = extracted / 'TeaVPN-Station'
        code = "import sys,json;sys.path.insert(0,sys.argv[1]);from teavpn_station import factory; a=factory.source_module('build'); b=factory.source_module('initial_wifi'); c=factory.source_module('wifi_profile'); print(json.dumps({'bundled':factory.BUILD==factory.BUNDLED_BUILD,'profile':a.validate_lock(a.read_json(factory.BUILD/'release-lock.json'))['profile'],'bootstrap':(factory.BUILD/'bootstrap.sh').is_file()}))"
        check = subprocess.run([sys.executable, '-c', code, str(standalone)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(check.stdout), {'bundled': True, 'profile': 'xiaomi_mi-router-ax3000t', 'bootstrap': True})


if __name__ == "__main__":
    unittest.main()
