"""Dependency-free checks for shared public configuration and safe generation."""
import copy
import json
from pathlib import Path
import plistlib
import unittest

from scripts.configure import FIELD_MAP, validate, render_android, render_ios, load_config, outputs

ROOT = Path(__file__).resolve().parents[2]


class PublicConfigTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / "config/public.json").read_text())

    def test_current_config_valid(self):
        self.assertEqual(validate(self.config), self.config)

    def test_generated_files_up_to_date(self):
        for path, expected in outputs(ROOT, self.config).items():
            with self.subTest(path=path):
                self.assertEqual(path.read_bytes(), expected)

    def test_generators_are_idempotent(self):
        android = render_android("android.useAndroidX=true\n", self.config)
        self.assertEqual(render_android(android, self.config), android)
        ios = render_ios(plistlib.dumps({"CFBundleName": "TeaVPN"}), self.config)
        self.assertEqual(render_ios(ios, self.config), ios)

    def test_preserves_native_non_public_settings(self):
        original = "android.useAndroidX=true\norg.gradle.jvmargs=-Xmx3072m\n"
        rendered = render_android(original, self.config)
        self.assertTrue(rendered.startswith(original.strip()))
        ios = plistlib.loads(render_ios(plistlib.dumps({"CFBundleIdentifier": "app.test", "Other": 123}), self.config))
        self.assertEqual(ios["Other"], 123)
        self.assertEqual(ios["CFBundleIdentifier"], "app.test")

    def test_removes_duplicate_public_lines(self):
        rendered = render_android("TEA_WEBSITE_URL=old\nTEA_WEBSITE_URL=old2\n", self.config)
        self.assertEqual(rendered.count("TEA_WEBSITE_URL="), 1)

    def test_rejects_extra_secret_keys(self):
        self.config["telegram_bot_token"] = "not-a-real-secret"
        with self.assertRaises(ValueError): validate(self.config)

    def test_requires_all_fields(self):
        del self.config["website_url"]
        with self.assertRaises(ValueError): validate(self.config)

    def test_rejects_non_object(self):
        with self.assertRaises(ValueError): validate([])

    def test_rejects_controls_and_property_injection(self):
        for value in ["abc\nTEA_WEBSITE_URL=https://wrong.invalid", "x\t", "bad\\value", 'bad"value']:
            with self.subTest(value=value):
                cfg = copy.deepcopy(self.config); cfg["google_client_id"] = value
                with self.assertRaises(ValueError): validate(cfg)

    def test_rejects_unsafe_urls(self):
        for value in ["http://example.com", "file:///tmp/data", "https://u:p@example.com", "https://", "https://exa mple.com", "https://example.com:bad", "https://example.com:0", "https://example.com:65536"]:
            with self.subTest(value=value):
                cfg = copy.deepcopy(self.config); cfg["api_base_url"] = value
                with self.assertRaises(ValueError): validate(cfg)

    def test_support_handle_format(self):
        for value in ["@TeaSupportExample", "TeaSupportExample", ""]:
            cfg = copy.deepcopy(self.config); cfg["support_username"] = value
            self.assertEqual(validate(cfg), cfg)
        self.config["support_username"] = "https://t.me/example"
        with self.assertRaises(ValueError): validate(self.config)

    def test_boolean_not_string(self):
        self.config["allow_development_website_link"] = "false"
        with self.assertRaises(ValueError): validate(self.config)

    def test_blank_integrations_stay_blank(self):
        cfg = copy.deepcopy(self.config)
        for key in FIELD_MAP:
            if key != "website_url": cfg[key] = ""
        output = plistlib.loads(render_ios(plistlib.dumps({}), cfg))["TEAConfiguration"]
        for key, (_, plist_key) in FIELD_MAP.items():
            if key != "website_url": self.assertEqual(output[plist_key], "")

    def test_public_schema_keys_match_generator(self):
        schema = json.loads((ROOT / "config/public.schema.json").read_text())
        self.assertEqual(set(schema["required"]), set(self.config))
        self.assertFalse(schema["additionalProperties"])


if __name__ == "__main__": unittest.main()
