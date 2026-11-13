"""Local update preferences preserve credentials and never start an installer."""
import contextlib
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

RUNTIME = Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"
sys.path.insert(0, str(RUNTIME))
core = importlib.import_module("core")
api = importlib.import_module("api")
fleet = importlib.import_module("fleet_agent")
DEFAULT = {"mode": "automatic", "channel": "stable", "window_start": 3, "window_end": 5}


class UpdateSettingsTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        directory = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.config, self.run = directory / "config", directory / "run"
        for module in (core, api):
            self.stack.enter_context(patch.multiple(module, CONFIG=self.config, RUN=self.run))
        self.stack.enter_context(patch.object(api, "authenticated", return_value=True))
        self.stack.enter_context(patch.object(fleet, "ota_available", return_value=True))
        self.stack.enter_context(patch.object(api, "command", side_effect=AssertionError("No router command expected")))
        self.stack.enter_context(patch.object(fleet, "cloud", side_effect=AssertionError("No cloud call expected")))
        self.stack.enter_context(patch.object(fleet.subprocess, "Popen", side_effect=AssertionError("No installer expected")))
        self.sid = "ab" * 16
        self.env = {"REQUEST_METHOD": "GET", "PATH_INFO": "/updates", "HTTP_HOST": "192.168.32.1",
                    "REMOTE_ADDR": "192.168.32.7", "HTTP_ORIGIN": "http://192.168.32.1", "HTTP_COOKIE": "teavpn_session=" + self.sid}
        self.csrf = api.csrf(self.sid)

    def call(self, method="GET", body=None, **env):
        return api.handle({**self.env, "REQUEST_METHOD": method, **env}, body or {})[0]

    def test_default_read_has_no_mutation_and_does_not_expose_credentials(self):
        registration = {"version": 1, "agent_id": "agent", "router_id": "router", "agent_token": "secret-bearer", "disabled": False}
        core.write_json(self.config / "fleet.json", registration)
        core.write_json(self.config / "device.json", {"access_token": "private-vpn-credential"})
        value = self.call()
        self.assertEqual(value, {"policy": DEFAULT, "status": {}, "enrolled": True, "updaterAvailable": True, "offer": None})
        self.assertFalse((self.config / "updates.json").exists())
        self.assertNotIn("secret", json.dumps(value))
        self.assertEqual(core.read_json(self.config / "fleet.json"), registration)

    def test_read_requires_native_root_session(self):
        with patch.object(api, "authenticated", return_value=False), self.assertRaises(core.Error) as error:
            self.call()
        self.assertEqual(error.exception.status, 401)
        self.assertFalse((self.config / "updates.json").exists())

    def test_save_requires_session_csrf_and_same_origin(self):
        for env in ({}, {"HTTP_X_CSRF_TOKEN": "wrong"}, {"HTTP_X_CSRF_TOKEN": self.csrf, "HTTP_ORIGIN": "https://outside.example"}):
            with self.subTest(env=env), self.assertRaises(core.Error) as error:
                self.call("POST", DEFAULT, **env)
            self.assertEqual(error.exception.status, 403)
        self.assertFalse((self.config / "updates.json").exists())

    def test_save_exact_policy_is_private_and_preserves_identity_wifi_and_subscription(self):
        private = {"device.json": {"access_token": "unchanged"}, "settings.json": {"country": "NL", "enabled": True},
                   "bootstrap.json": {"wifi_password": "unchanged"}}
        for name, content in private.items():
            core.write_json(self.config / name, content)
        policy = {"mode": "manual", "channel": "pilot", "window_start": 23, "window_end": 2}
        value = self.call("POST", {**policy, "_csrf": self.csrf})
        self.assertEqual(value["policy"], policy)
        self.assertEqual(core.read_json(self.config / "updates.json"), policy)
        self.assertEqual((self.config / "updates.json").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o700)
        for name, content in private.items():
            self.assertEqual(core.read_json(self.config / name), content)

    def test_invalid_unknown_and_partial_policy_never_replace_previous_policy(self):
        core.write_json(self.config / "updates.json", DEFAULT)
        for changes in ({"mode": "always"}, {"channel": "dev"}, {"window_start": True}, {"window_end": 24},
                        {"window_start": "3"}, {"window_end": -1}, {"url": "https://attacker.example/image"},
                        {"firmware_path": "/tmp/image.bin"}, {"_csrf_extra": "value"}):
            with self.subTest(changes=changes), self.assertRaises(core.Error) as error:
                self.call("POST", {**DEFAULT, **changes, "_csrf": self.csrf})
            self.assertEqual(error.exception.status, 400)
            self.assertEqual(core.read_json(self.config / "updates.json"), DEFAULT)
        with self.assertRaises(core.Error):
            self.call("POST", {"mode": "manual", "_csrf": self.csrf})
        self.assertEqual(core.read_json(self.config / "updates.json"), DEFAULT)

    def test_public_status_drops_arbitrary_messages_credentials_and_invalid_types(self):
        core.write_json(self.config / "ota/state.json", {"state": "deferred", "release_id": "runtime-001", "campaign_id": "campaign-1",
            "error_code": "OTA_NO_NETWORK", "installed_sequence": 2, "attempts": 1, "next_attempt_at": 1794000000,
            "agent_token": "secret", "message": "unsafe output", "backup_files": {"etc/config/network": "private"}})
        status = self.call()["status"]
        self.assertEqual(set(status), {"state", "release_id", "campaign_id", "error_code", "installed_sequence", "attempts", "next_attempt_at"})
        self.assertNotIn("private", json.dumps(status))
        core.write_json(self.config / "ota/state.json", {"state": ["healthy"], "release_id": "bad/path", "attempts": True,
                                                        "installed_sequence": -1, "error_code": "secret text", "next_attempt_at": 10**400})
        self.assertEqual(self.call()["status"], {})

    def test_invalid_saved_policy_fails_closed_in_agent_instead_of_defaulting_to_automatic(self):
        for value in (None, [], {"mode": "manual"}, {**DEFAULT, "url": "untrusted"}):
            core.write_json(self.config / "updates.json", value)
            with self.subTest(value=value), self.assertRaises(fleet.FleetError):
                fleet.update_policy()
            with self.assertRaises(core.Error) as error:
                self.call()
            self.assertEqual(error.exception.status, 503)

    def test_unavailable_updater_and_disabled_management_are_reported_without_starting_work(self):
        core.write_json(self.config / "fleet.json", {"version": 1, "agent_id": "agent", "router_id": "router", "agent_token": "secret", "disabled": True})
        with patch.object(fleet, "ota_available", return_value=False):
            value = self.call()
        self.assertFalse(value["enrolled"])
        self.assertFalse(value["updaterAvailable"])

    def test_offered_release_is_sanitized_and_has_no_manifest_or_remote_url(self):
        core.write_json(self.run / "ota-offer.json", {"release_id": "runtime-002", "campaign_id": "campaign-2", "channel": "stable",
                                                    "manifest": "untrusted encoded bytes", "url": "https://outside.example", "agent_token": "secret"})
        self.assertEqual(self.call()["offer"], {"release_id": "runtime-002", "campaign_id": "campaign-2", "channel": "stable"})
        core.write_json(self.run / "ota-offer.json", {"release_id": "bad/path", "campaign_id": "campaign-2", "channel": "stable"})
        self.assertIsNone(self.call()["offer"])

    def register(self, disabled=False):
        core.write_json(self.config / "fleet.json", {"version": 1, "agent_id": "agent", "router_id": "router", "agent_token": "private-test-token", "disabled": disabled})
        core.write_json(self.config / "updates.json", {"mode": "manual", "channel": "stable", "window_start": 3, "window_end": 5})

    def install(self, body=None, **environment):
        return self.call("POST", {"release_id": "runtime-002", "_csrf": self.csrf, **(body or {})}, PATH_INFO="/updates/install", **environment)

    def test_manual_install_requires_root_session_and_csrf(self):
        with patch.object(api, "authenticated", return_value=False), self.assertRaises(core.Error) as error:
            self.install()
        self.assertEqual(error.exception.status, 401)
        with self.assertRaises(core.Error) as error:
            self.install({"_csrf": "wrong"})
        self.assertEqual(error.exception.status, 403)

    def test_manual_install_rejects_urls_extra_parameters_and_disabled_management(self):
        for body in ({"url": "https://outside.example/image"}, {"release_id": "https://outside.example/image"},
                     {"release_id": "../image"}, {"campaign_id": "chosen-by-client"}, {"mode": "automatic"}):
            with self.subTest(body=body), self.assertRaises(core.Error) as error:
                self.install(body)
            self.assertEqual(error.exception.status, 400)
        with self.assertRaises(core.Error) as error:
            self.install()
        self.assertEqual(error.exception.status, 409)
        self.register(disabled=True)
        with self.assertRaises(core.Error) as error:
            self.install()
        self.assertEqual(error.exception.status, 409)

    def test_manual_install_checks_fresh_offer_and_channel_before_fixed_launch(self):
        self.register()
        offered = {"release_id": "runtime-002", "campaign_id": "campaign-2", "channel": "stable"}
        with patch.object(fleet, "cloud", return_value={"offer": {**offered, "release_id": "runtime-003"}}), self.assertRaises(core.Error) as error:
            self.install()
        self.assertEqual(error.exception.status, 409)
        with patch.object(fleet, "cloud", return_value={"offer": {**offered, "channel": "pilot"}}), self.assertRaises(core.Error) as error:
            self.install()
        self.assertEqual(error.exception.status, 409)
        with patch.object(fleet, "cloud", return_value={"offer": None}), self.assertRaises(core.Error) as error:
            self.install()
        self.assertEqual(error.exception.status, 409)

    def test_manual_install_schedules_once_without_changing_policy_or_exposing_token(self):
        self.register()
        policy = core.read_json(self.config / "updates.json")
        offered = {"release_id": "runtime-002", "campaign_id": "campaign-2", "channel": "stable", "url": "ignored"}
        with patch.object(fleet, "cloud", return_value={"offer": offered}), \
                patch.object(fleet.subprocess, "Popen", return_value=Mock(pid=1234)) as spawn:
            result = self.install()
            self.assertEqual(result, {"ok": True, "scheduled": True, "release_id": "runtime-002"})
            self.assertEqual(spawn.call_args.args[0], ["/bin/ash", str(fleet.OTA_LAUNCH), "--release", "runtime-002", "--campaign", "campaign-2"])
            with patch.object(fleet, "read_text", return_value="/bin/ash\x00" + str(fleet.OTA_LAUNCH) + "\x00--release\x00"):
                duplicate = self.install()
            self.assertFalse(duplicate["scheduled"])
            self.assertEqual(duplicate["reason"], "already_running")
            self.assertEqual(spawn.call_count, 1)
        self.assertEqual(core.read_json(self.config / "updates.json"), policy)
        self.assertNotIn("private-test-token", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
