import tempfile
import unittest
from pathlib import Path

from stage_package import stage_package


class StagePackageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.source = self.root / "dist"
        (self.source / "assets").mkdir(parents=True)
        (self.source / "index.html").write_text('<script src="./assets/app.js"></script><link rel="stylesheet" href="./assets/app.css">', encoding="utf-8")
        (self.source / "assets" / "app.js").write_text("/* static UI */", encoding="utf-8")
        (self.source / "assets" / "app.css").write_text("body{margin:0}", encoding="utf-8")
        self.output = self.root / "stage" / "teavpn-console"

    def test_stages_only_static_payload_and_sdk_recipe(self):
        result = stage_package(self.source, self.output)
        self.assertEqual(result["files"], 3)
        self.assertEqual({path.name for path in self.output.iterdir()}, {"Makefile", "files"})
        self.assertEqual((self.output / "files" / "assets" / "app.js").read_bytes(), (self.source / "assets" / "app.js").read_bytes())
        self.assertEqual((self.output / "files" / "assets" / "app.js").stat().st_mode & 0o777, 0o644)
        recipe = (self.output / "Makefile").read_text()
        self.assertIn("DEPENDS:=+uhttpd", recipe)
        self.assertIn("PKGARCH:=all", recipe)
        self.assertIn("$(1)/www/teavpn", recipe)
        self.assertNotIn("/etc/", recipe)
        self.assertNotIn("postinst", recipe)

    def test_restage_replaces_stale_assets(self):
        (self.source / "assets" / "old.js").write_text("old")
        stage_package(self.source, self.output)
        (self.source / "assets" / "old.js").unlink()
        stage_package(self.source, self.output)
        self.assertFalse((self.output / "files" / "assets" / "old.js").exists())

    def test_bad_input_does_not_remove_existing_package(self):
        stage_package(self.source, self.output)
        original = (self.output / "files" / "index.html").read_bytes()
        (self.source / "index.html").write_text('<script src="/assets/app.js"></script>')
        with self.assertRaisesRegex(ValueError, "relative asset"):
            stage_package(self.source, self.output)
        self.assertEqual((self.output / "files" / "index.html").read_bytes(), original)

    def test_rejects_network_paths_missing_assets_and_base_overrides(self):
        for html in ['<script src="https://example.com/app.js"></script>', '<script src="../outside.js"></script>', '<script src="./assets/missing.js"></script>', '<base href="/"><script src="./assets/app.js"></script>']:
            with self.subTest(html=html):
                (self.source / "index.html").write_text(html)
                with self.assertRaises(ValueError):
                    stage_package(self.source, self.output)
                self.assertFalse(self.output.exists())

    def test_rejects_symlinks_and_server_scripts(self):
        link = self.source / "assets" / "linked.js"
        link.symlink_to(self.source / "assets" / "app.js")
        with self.assertRaisesRegex(ValueError, "symlink"):
            stage_package(self.source, self.output)
        link.unlink()
        (self.source / "assets" / "apply.sh").write_text("exit 0")
        with self.assertRaisesRegex(ValueError, "Unsupported static"):
            stage_package(self.source, self.output)

    def test_refuses_unrelated_output_directory(self):
        self.output.mkdir(parents=True)
        note = self.output / "keep.txt"
        note.write_text("keep")
        with self.assertRaisesRegex(ValueError, "Refusing to replace"):
            stage_package(self.source, self.output)
        self.assertEqual(note.read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
