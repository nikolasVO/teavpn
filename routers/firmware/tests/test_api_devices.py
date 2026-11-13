"""Device administration at the CGI boundary, with no host/router side effects."""
import contextlib
import importlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"))
api = importlib.import_module("api")
core = importlib.import_module("core")
devices = importlib.import_module("devices")

MAC = "02:ab:22:33:44:55"
CURRENT_IP = "192.168.33.122"


class DevicesApiTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        folder = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        for module in (api, core):
            self.stack.enter_context(patch.multiple(module, CONFIG=folder / "etc", RUN=folder / "run"))
            self.stack.enter_context(patch.object(module, "lock", side_effect=lambda *a, **kw: contextlib.nullcontext()))
            self.stack.enter_context(patch.object(module, "command", side_effect=AssertionError("Unexpected router command")))
            self.stack.enter_context(patch.object(module, "ubus", side_effect=AssertionError("Unexpected ubus call")))
        self.stack.enter_context(patch.object(devices, "command", side_effect=AssertionError("Unexpected device command")))
        self.wifi = {"Vpn5g": ("ap_vpn", {"ssid": "teavpn_5", "network": "teavpn"}),
                     "5g": ("ap_direct", {"ssid": "tea_5", "network": "lan"})}
        self.wireless = self.stack.enter_context(patch.object(api, "wireless_config", return_value=self.wifi))
        self.inventory = self.stack.enter_context(patch.object(devices, "collect_inventory", return_value=[
            {"mac": MAC, "ip": CURRENT_IP, "name": "MacBook", "online": True, "wifiRole": "Vpn5g"}]))
        self.update = self.stack.enter_context(patch.object(devices, "update_device"))
        self.policies = self.stack.enter_context(patch.object(devices, "policies", return_value={}))
        self.authenticated = self.stack.enter_context(patch.object(api, "authenticated", return_value=True))
        self.sid = "ab" * 16
        self.token = api.csrf(self.sid)
        self.environment = {
            "REQUEST_METHOD": "POST", "PATH_INFO": "/devices", "HTTP_HOST": "192.168.33.1",
            "REMOTE_ADDR": CURRENT_IP, "HTTP_ORIGIN": "http://192.168.33.1",
            "HTTP_COOKIE": "teavpn_session=" + self.sid, "HTTP_X_CSRF_TOKEN": self.token,
        }

    def assert_no_device_access(self):
        self.wireless.assert_not_called()
        self.inventory.assert_not_called()
        self.update.assert_not_called()
        self.policies.assert_not_called()

    def test_unauthenticated_get_and_post_never_read_inventory_or_change_rules(self):
        self.authenticated.return_value = False
        for method in ("GET", "POST"):
            with self.subTest(method=method), self.assertRaises(core.Error) as caught:
                api.handle({**self.environment, "REQUEST_METHOD": method}, {"mac": MAC, "internetBlocked": True})
            self.assertEqual(caught.exception.status, 401)
        self.assert_no_device_access()

    def test_missing_invalid_or_other_session_csrf_never_reaches_device_code(self):
        for token in (None, "", "bad", api.csrf("cd" * 16), [], {}, 1):
            with self.subTest(token=token), self.assertRaises(core.Error) as caught:
                api.handle({**self.environment, "HTTP_X_CSRF_TOKEN": token}, {"mac": MAC, "name": "Phone"})
            self.assertEqual(caught.exception.status, 403)
        self.authenticated.assert_not_called()
        self.assert_no_device_access()

    def test_json_csrf_and_current_client_are_passed_to_policy_update(self):
        events = []
        self.inventory.side_effect = lambda *a, **kw: events.append("inventory") or []
        self.update.side_effect = lambda *a, **kw: events.append("update")
        self.policies.side_effect = lambda: events.append("readback") or {}
        request = {"mac": MAC.upper(), "name": "Телефон", "internetBlocked": True,
                   "allowedWifi": ["5g"], "_csrf": self.token}
        response, session = api.handle({**self.environment, "HTTP_X_CSRF_TOKEN": ""}, request)
        self.assertEqual(response, {"ok": True, "devices": []})
        self.assertIsNone(session)
        self.assertEqual(events, ["inventory", "update", "readback"])
        self.inventory.assert_called_once_with(self.wifi, current_ip=CURRENT_IP)
        self.update.assert_called_once_with(MAC.upper(), {"name": "Телефон", "internetBlocked": True,
                                                         "allowedWifi": ["5g"]},
                                            current_ip=CURRENT_IP, wifi=self.wifi)
        self.assertEqual(request["_csrf"], self.token, "The API must not mutate its caller's request")

    def test_response_uses_saved_policy_and_prechange_inventory_without_second_scan(self):
        self.inventory.return_value.extend([
            {"mac": MAC.upper(), "ip": "fe80::123", "online": True},
            {"mac": MAC + "; drop", "ip": "192.168.33.44"},
        ])
        saved = {"name": "Мой Mac", "internetBlocked": True, "allowedWifi": ["2g", "5g"]}
        self.policies.return_value = {MAC: saved}
        self.update.return_value = {"ok": True, "device": {"name": "Unverified result"}}
        response, _ = api.handle(self.environment, {"mac": MAC.upper(), "name": "Requested name"})
        self.assertTrue(response["ok"])
        self.assertEqual(len(response["devices"]), 1)
        row = response["devices"][0]
        self.assertEqual(row["mac"], MAC)
        self.assertEqual(row["name"], saved["name"])
        self.assertTrue(row["internetBlocked"])
        self.assertEqual(row["allowedWifi"], saved["allowedWifi"])
        self.assertTrue(row["isCurrent"])
        self.assertEqual(row["currentWifi"], "Vpn5g")
        self.assertEqual(row["ips"], [CURRENT_IP, "fe80::123"])
        self.inventory.assert_called_once()

    def test_validation_errors_are_not_silently_stripped_or_reported_as_success(self):
        self.update.side_effect = lambda mac, body, **kw: devices.validate_update(mac, body)
        for request in ({"mac": MAC, "unexpected": True}, {"mac": MAC},
                        {"mac": MAC, "internetBlocked": "false"}, {"mac": MAC, "allowedWifi": ["6g"]},
                        {"mac": MAC + "; drop", "name": "Phone"}, {"name": "Phone"}):
            with self.subTest(request=request), self.assertRaises(core.Error) as caught:
                api.handle(self.environment, request)
            self.assertEqual(caught.exception.status, 400)
        self.policies.assert_not_called()

    def test_inventory_update_or_readback_errors_cannot_return_success(self):
        for entrypoint in (self.inventory, self.update, self.policies):
            with self.subTest(entrypoint=entrypoint):
                error = core.Error("Synthetic device failure", 503)
                entrypoint.side_effect = error
                with self.assertRaises(core.Error) as caught:
                    api.handle(self.environment, {"mac": MAC, "internetBlocked": True})
                self.assertIs(caught.exception, error)
                entrypoint.side_effect = None

    def test_cgi_returns_failure_status_and_no_ok_for_policy_conflict(self):
        self.update.side_effect = core.Error("Нельзя запретить текущую Wi-Fi-сеть", 409)
        body = json.dumps({"mac": MAC, "allowedWifi": []})
        output = io.StringIO()
        environment = {**self.environment, "CONTENT_LENGTH": str(len(body)), "CONTENT_TYPE": "application/json"}
        with (patch.dict(api.os.environ, environment, clear=True), patch.object(api.sys, "stdin", io.StringIO(body)),
              patch.object(api.sys, "stdout", output), patch.object(api.os, "umask")):
            api.main()
        headers, raw = output.getvalue().split("\r\n\r\n", 1)
        self.assertTrue(headers.startswith("Status: 409 Conflict\r\n"))
        self.assertNotIn("ok", json.loads(raw))
        self.assertEqual(json.loads(raw)["error"]["message"], "Нельзя запретить текущую Wi-Fi-сеть")
        self.policies.assert_not_called()


if __name__ == "__main__":
    unittest.main()
