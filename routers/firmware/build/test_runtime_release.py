"""Public OTA bundles cannot inherit factory credentials or mutable sources."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import runtime_release as release


class RuntimeReleaseTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.overlay = self.root / "overlay"
        self.path = self.overlay / "usr/lib/teavpn/core.py"
        self.path.parent.mkdir(parents=True)
        self.path.write_text("# public runtime\n")
        self.secret, self.public = self.root / "signing.sec", self.root / "signing.pub"
        self.secret.write_text("private fixture")
        self.secret.chmod(0o600)
        self.public.write_text("public fixture")
        self.output = self.root / "release"
        self.args = (self.overlay, self.output, "runtime-1", 1, "0.1.1", "stable-2026", self.secret, self.public, "usign")

    def signing(self, argv, **kwargs):
        if "-S" in argv:
            Path(argv[argv.index("-x") + 1]).write_text("fixture detached signature")

    def prepare(self):
        with patch.object(release.subprocess, "run", side_effect=self.signing):
            return release.prepare(*self.args, created_at=1794320000)

    def test_release_contains_only_public_payload_and_signed_manifest(self):
        value = self.prepare()
        self.assertEqual(value["total_bytes"], self.path.stat().st_size)
        self.assertEqual(value["files"][0]["mode"], 0o644)
        self.assertEqual(json.loads((self.output / "manifest.json").read_text()), value)
        files = {str(path.relative_to(self.output)) for path in self.output.rglob("*") if path.is_file()}
        self.assertEqual(files, {"manifest.json", "manifest.sig", "payload/usr/lib/teavpn/core.py"})

    def test_secret_permissions_and_symlinks_are_rejected(self):
        self.secret.chmod(0o644)
        with self.assertRaises(ValueError):
            self.prepare()
        self.secret.chmod(0o600)
        self.path.unlink()
        self.path.symlink_to(self.public)
        with self.assertRaisesRegex(ValueError, "Symlink"):
            self.prepare()

    def test_factory_configuration_rejects_entire_overlay_even_outside_payload(self):
        for name in release.FORBIDDEN:
            path = self.overlay / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("private factory fixture")
            with self.assertRaisesRegex(ValueError, "Personalized"):
                self.prepare()
            path.unlink()

    def test_stable_updater_trust_and_unrecognized_code_cannot_enter_payload(self):
        for name in ("usr/libexec/teavpn-ota/updater.py", "etc/init.d/teavpn", "etc/teavpn/ota-keys/stable-2026.pub",
                     "usr/lib/teavpn/unknown.py", "www/cgi-bin/teavpn", "www/teavpn/.hidden/index.html"):
            self.assertFalse(release.allowed_path(name), name)
        for name in ("usr/lib/teavpn/fleet_agent.py", "usr/sbin/teavpnd", "www/teavpn/assets/index-abc.js"):
            self.assertTrue(release.allowed_path(name), name)

    def test_native_pair_and_size_budget(self):
        path = self.overlay / "usr/sbin/teavpnd"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"fixture")
        with self.assertRaisesRegex(ValueError, "paired"):
            self.prepare()
        path.unlink()
        self.path.write_bytes(b"x" * (release.MAX_FILE + 1))
        with self.assertRaisesRegex(ValueError, "size"):
            self.prepare()

    def test_signing_failure_never_publishes_partial_release(self):
        with patch.object(release.subprocess, "run", side_effect=OSError("signer unavailable")):
            with self.assertRaises(OSError):
                release.prepare(*self.args)
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob(".ota-release-*")))

    def test_release_is_immutable(self):
        self.prepare()
        with self.assertRaises(ValueError):
            self.prepare()

    def test_source_mutation_during_copy_is_rejected(self):
        original = release.shutil.copyfile
        def changed(source, destination):
            original(source, destination)
            Path(destination).write_text("changed source")
        with patch.object(release.shutil, "copyfile", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "Source changed"):
                self.prepare()
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
