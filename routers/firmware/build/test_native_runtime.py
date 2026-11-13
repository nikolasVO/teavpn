"""Native bundle ABI/source provenance and safe offline staging regressions."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import native_runtime as native


def elf_fixture(machine=183, kind=3, interpreter=native.INTERPRETER):
    raw = interpreter.encode() + b"\0"
    offset = 64 + 3 * 56
    size = offset + len(raw)
    header = struct.pack("<16sHHIQQQIHHHHHH", b"\x7fELF\x02\x01\x01" + b"\0" * 9,
                         kind, machine, 1, 0x1000, 64, 0, 0, 64, 56, 3, 0, 0, 0)
    headers = b"".join((struct.pack("<IIQQQQQQ", 1, 5, 0, 0x1000, 0x1000, size, size, 4096),
                        struct.pack("<IIQQQQQQ", 2, 6, 0, 0, 0, 16, 16, 8),
                        struct.pack("<IIQQQQQQ", 3, 4, offset, 0, 0, len(raw), len(raw), 1)))
    return header + headers + raw


class NativeBundleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "source"
        (self.source / "src").mkdir(parents=True)
        for name, text in (("src/teavpnd.c", "int main(void) { return 0; }\n"),
                           ("src/policy.h", "#define POLICY 1\n"),
                           ("CMakeLists.txt", "project(fixture C)\n"), ("Makefile", "# fixture\n")):
            (self.source / name).write_text(text)
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        self.payload = elf_fixture()
        (self.bundle / "teavpnd").write_bytes(self.payload)
        self.manifest = native.manifest_for(self.payload, native.source_inventory(self.source))
        self.write_manifest(self.manifest)

    def write_manifest(self, value):
        (self.bundle / "manifest.json").write_text(json.dumps(value))

    def test_valid_bundle_verified_without_execution(self):
        with patch.object(native.subprocess, "run") as run:
            self.assertEqual(native.verify(self.bundle, self.source), self.manifest)
        run.assert_not_called()
        self.assertEqual(self.manifest["protocol"], 1)
        self.assertEqual(self.manifest["dependencies"], list(native.DEPS))
        self.assertEqual(self.manifest["binarySha256"], hashlib.sha256(self.payload).hexdigest())

    def test_source_header_and_build_description_changes_invalidate_bundle(self):
        for name in ("src/teavpnd.c", "src/policy.h", "CMakeLists.txt", "Makefile"):
            with self.subTest(name=name):
                path = self.source / name
                original = path.read_text()
                path.write_text(original + "changed\n")
                with self.assertRaisesRegex(ValueError, "source checksum"):
                    native.verify(self.bundle, self.source)
                path.write_text(original)

    def test_added_native_source_invalidates_bundle(self):
        (self.source / "src/new.c").write_text("int added;\n")
        with self.assertRaises(ValueError):
            native.verify(self.bundle, self.source)

    def test_manifest_has_only_relative_source_paths_and_no_compiler_environment(self):
        rendered = json.dumps(self.manifest)
        self.assertNotIn(str(self.root), rendered)
        self.assertNotIn("password", rendered)
        self.assertNotIn("compiler", rendered)
        self.assertTrue(all(not Path(name).is_absolute() for name in self.manifest["sourceFiles"]))

    def test_tampered_payload_is_rejected(self):
        (self.bundle / "teavpnd").write_bytes(self.payload + b"tampered")
        with self.assertRaisesRegex(ValueError, "binary checksum"):
            native.verify(self.bundle, self.source)

    def test_wrong_elf_architecture_and_static_loader_are_rejected(self):
        for value in (elf_fixture(machine=62), elf_fixture(kind=2),
                      elf_fixture(interpreter="/lib/ld-linux-aarch64.so.1"),
                      elf_fixture(interpreter="/lib/ld-musl-x86_64.so.1")):
            with self.subTest(value=value[-40:]):
                (self.bundle / "teavpnd").write_bytes(value)
                with self.assertRaises(ValueError):
                    native.verify(self.bundle, self.source)

    def test_invalid_elf_header_and_segment_bounds_are_rejected(self):
        changed = bytearray(self.payload)
        struct.pack_into("<Q", changed, 32, len(changed) + 1)
        oversize_segment = bytearray(self.payload)
        struct.pack_into("<Q", oversize_segment, 64 + 32, len(oversize_segment) + 1)
        for value in (b"short", bytes(changed), bytes(oversize_segment)):
            with self.subTest(value=value[:16]):
                with self.assertRaises(ValueError):
                    native.elf_metadata(value)

    def test_manifest_protocol_and_platform_changes_are_rejected(self):
        for key, value in (("protocol", 2), ("platform", {"architecture": "mips"}),
                           ("dependencies", ["libjson-c5"]),
                           ("binary", "../../etc/shadow"), ("sourceSha256", "0" * 64)):
            with self.subTest(key=key):
                self.write_manifest({**self.manifest, key: value})
                with self.assertRaises(ValueError):
                    native.verify(self.bundle, self.source)

    def test_symlink_bundle_payload_and_manifest_are_rejected(self):
        alias = self.root / "bundle-link"
        alias.symlink_to(self.bundle, target_is_directory=True)
        with self.assertRaises(ValueError):
            native.verify(alias, self.source)
        for name in ("teavpnd", "manifest.json"):
            with self.subTest(name=name):
                path = self.bundle / name
                data = path.read_bytes()
                outside = self.root / (name + ".outside")
                outside.write_bytes(data)
                path.unlink()
                path.symlink_to(outside)
                with self.assertRaises(ValueError):
                    native.verify(self.bundle, self.source)
                path.unlink()
                path.write_bytes(data)

    def test_source_symlink_rejected_even_if_content_matches(self):
        path = self.source / "src/policy.h"
        outside = self.root / "policy.h"
        outside.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "symlinks"):
            native.verify(self.bundle, self.source)

    def test_nonregular_and_excessive_payload_are_rejected(self):
        path = self.bundle / "teavpnd"
        path.unlink()
        os.mkfifo(path)
        with self.assertRaisesRegex(ValueError, "regular"):
            native.verify(self.bundle, self.source)
        path.unlink()
        path.write_bytes(b"0" * (native.MAX_BINARY + 1))
        with self.assertRaisesRegex(ValueError, "bounded"):
            native.verify(self.bundle, self.source)

    def test_staging_has_fixed_paths_modes_and_source_epoch(self):
        destination = self.root / "overlay"
        epoch = 1700000000
        native.stage(self.bundle, destination, epoch, self.source)
        binary = destination / "usr/sbin/teavpnd"
        manifest = destination / "usr/share/teavpn/native.json"
        self.assertEqual(binary.read_bytes(), self.payload)
        self.assertEqual(json.loads(manifest.read_text()), self.manifest)
        self.assertEqual(binary.stat().st_mode & 0o777, 0o755)
        self.assertEqual(manifest.stat().st_mode & 0o777, 0o644)
        self.assertEqual(int(binary.stat().st_mtime), epoch)
        self.assertEqual(int(manifest.stat().st_mtime), epoch)
        self.assertEqual(len([p for p in destination.rglob("*") if p.is_file()]), 2)

    def test_rejected_bundle_never_populates_destination(self):
        (self.bundle / "teavpnd").write_bytes(b"not an executable")
        destination = self.root / "overlay"
        with self.assertRaises(ValueError):
            native.stage(self.bundle, destination, 1700000000, self.source)
        self.assertFalse(destination.exists())

    def test_staging_symlink_escape_rejected(self):
        destination = self.root / "overlay"
        destination.mkdir()
        outside = self.root / "outside"
        outside.mkdir()
        (destination / "usr").symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlinks"):
            native.stage(self.bundle, destination, 1700000000, self.source)
        self.assertEqual(list(outside.iterdir()), [])

    def test_build_invokes_explicit_compiler_without_shell(self):
        fake = self.root / "compiler with spaces.py"
        fixture = self.root / "fixture.elf"
        fixture.write_bytes(self.payload)
        arguments = self.root / "argv.json"
        fake.write_text("import json,pathlib,sys\n"
                        + "pathlib.Path(" + repr(str(arguments)) + ").write_text(json.dumps(sys.argv[1:]))\n"
                        + "pathlib.Path(sys.argv[sys.argv.index('-o')+1]).write_bytes(pathlib.Path("
                        + repr(str(fixture)) + ").read_bytes())\n")
        marker = self.root / "shell-was-invoked"
        literal = "; touch " + str(marker)
        compiler = " ".join(shlex.quote(value) for value in (sys.executable, str(fake), literal))
        output = self.root / "built"
        native.build(compiler, output, self.source)
        argv = json.loads(arguments.read_text())
        self.assertEqual(argv[0], literal)
        self.assertFalse(marker.exists())
        self.assertIn("-fstack-protector-strong", argv)
        self.assertIn("-D_FORTIFY_SOURCE=2", argv)
        self.assertIn("-Wl,-z,relro,-z,now", argv)
        self.assertIn("-pie", argv)
        self.assertIn(str(self.source / "src/teavpnd.c"), argv)
        self.assertEqual(argv[-4:], list(native.LIBRARIES))
        self.assertEqual(native.verify(output, self.source)["binarySha256"], self.manifest["binarySha256"])

    def test_source_change_during_compile_and_failed_compile_preserve_bundle(self):
        old = (self.bundle / "teavpnd").read_bytes()
        old_manifest = (self.bundle / "manifest.json").read_bytes()
        def compiler(argv, **_):
            Path(argv[argv.index("-o") + 1]).write_bytes(self.payload)
            (self.source / "src/policy.h").write_text("changed during build\n")
        with patch.object(native.subprocess, "run", side_effect=compiler):
            with self.assertRaisesRegex(ValueError, "during compilation"):
                native.build("fixture-cc", self.bundle, self.source)
        self.assertEqual((self.bundle / "teavpnd").read_bytes(), old)
        self.assertEqual((self.bundle / "manifest.json").read_bytes(), old_manifest)
        with patch.object(native.subprocess, "run", side_effect=subprocess.CalledProcessError(1, ["fixture-cc"])):
            with self.assertRaises(subprocess.CalledProcessError):
                native.build("fixture-cc", self.bundle, self.source)
        self.assertEqual((self.bundle / "teavpnd").read_bytes(), old)
        self.assertFalse(list(self.bundle.glob(".teavpnd-*")))


if __name__ == "__main__":
    unittest.main()
