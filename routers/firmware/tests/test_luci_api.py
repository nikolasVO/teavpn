"""TeaVPN CGI / native LuCI SSO integration; no live router or credentials."""
import contextlib
import importlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

RUNTIME = Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"
sys.path.insert(0, str(RUNTIME))
core = importlib.import_module("core")
api = importlib.import_module("api")
bridge = importlib.import_module("luci_bridge")


class LuCIApiTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        directory = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        for module in (core, api):
            self.stack.enter_context(patch.multiple(module, CONFIG=directory / "etc", RUN=directory / "run"))
        self.commands = self.stack.enter_context(patch.object(api, "command", side_effect=AssertionError("Unexpected router command")))
        self.stack.enter_context(patch.object(core, "command", side_effect=AssertionError("Unexpected core command")))
        self.bus = self.stack.enter_context(patch.object(api, "ubus", side_effect=self.ubus))
        self.setup = self.stack.enter_context(patch.object(api, "setup_required", return_value=False))
        self.ensure = self.stack.enter_context(patch.object(bridge, "ensure_session", return_value={"url": bridge.LANDING_URL, "authenticated": True}))
        self.sid = "ab" * 16
        self.new_sid = "cd" * 16
        self.root_session = {"ubus_rpc_session": self.sid, "data": {"username": "root"}}
        self.environment = {
            "REQUEST_METHOD": "POST", "PATH_INFO": "/luci-session", "HTTP_HOST": "192.168.32.1",
            "REMOTE_ADDR": "192.168.32.7", "HTTP_ORIGIN": "http://192.168.32.1",
            "HTTP_COOKIE": "teavpn_session=" + self.sid,
        }
        self.body = {"_csrf": api.csrf(self.sid)}

    def ubus(self, obj, method, payload=None, check=True):
        self.assertEqual(obj, "session")
        if method == "list":
            return self.root_session
        if method == "destroy":
            self.assertEqual(payload, {"ubus_rpc_session": self.sid})
            return {}
        if method == "login":
            self.assertEqual(payload["username"], "root")
            return {"ubus_rpc_session": self.new_sid}
        self.fail("Unexpected ubus operation: " + method)

    def request(self, env=None, body=None):
        environment = {**self.environment, **(env or {})}
        encoded = json.dumps(self.body if body is None else body)
        environment.update(CONTENT_LENGTH=str(len(encoded)), CONTENT_TYPE="application/json")
        output = io.StringIO()
        with patch.dict(api.os.environ, environment, clear=True), \
                patch.object(api.sys, "stdin", io.StringIO(encoded)), patch.object(api.sys, "stdout", output):
            api.main()
        raw_headers, raw_body = output.getvalue().split("\r\n\r\n", 1)
        return raw_headers.split("\r\n"), json.loads(raw_body)

    def test_root_authentication_required_before_bridge_call(self):
        for session in ({}, {"ubus_rpc_session": self.sid, "data": {"username": "guest"}},
                        {"ubus_rpc_session": self.new_sid, "data": {"username": "root"}}):
            self.root_session = session
            with self.subTest(session=session):
                headers, result = self.request()
                self.assertEqual(headers[0], "Status: 401 Unauthorized")
                self.assertIn("error", result)
                self.assertFalse(any(header.startswith("Set-Cookie:") for header in headers))
        self.ensure.assert_not_called()

    def test_csrf_and_origin_rejected_before_bridge(self):
        cases = [({}, {"_csrf": "incorrect"}), ({"HTTP_COOKIE": ""}, self.body),
                 ({"HTTP_ORIGIN": "https://evil.example"}, self.body),
                 ({"HTTP_HOST": "evil.example"}, self.body),
                 ({"HTTP_SEC_FETCH_SITE": "cross-site"}, self.body)]
        for environment, body in cases:
            with self.subTest(environment=environment, body=body):
                headers, _ = self.request(environment, body)
                self.assertEqual(headers[0], "Status: 403 Forbidden")
                self.assertFalse(any(header.startswith("Set-Cookie:") for header in headers))
        self.ensure.assert_not_called()

    def test_successful_http_sso_uses_httponly_scoped_cookie_and_public_json(self):
        headers, result = self.request()
        self.assertEqual(headers[0], "Status: 200 OK")
        self.ensure.assert_called_once_with(self.sid)
        cookies = [header for header in headers if header.startswith("Set-Cookie:")]
        self.assertEqual(len(cookies), 1)
        self.assertTrue(cookies[0].startswith("Set-Cookie: sysauth_http=" + self.sid + ";"))
        for flag in ("Path=/cgi-bin/luci/;", "HttpOnly", "SameSite=Strict"):
            self.assertIn(flag, cookies[0])
        self.assertNotIn("Secure", cookies[0])
        self.assertEqual(result, {"url": bridge.LANDING_URL, "authenticated": True})
        self.assertNotIn(self.sid, json.dumps(result))
        self.assertNotIn("token", json.dumps(result).lower())
        self.assertIn("Cache-Control: no-store", headers)

    def test_https_sso_uses_secure_native_cookie(self):
        headers, _ = self.request({"HTTPS": "on", "HTTP_ORIGIN": "https://192.168.32.1"})
        cookies = [header for header in headers if header.startswith("Set-Cookie:")]
        self.assertEqual(len(cookies), 1)
        self.assertTrue(cookies[0].startswith("Set-Cookie: sysauth_https="))
        self.assertTrue(cookies[0].endswith("; Secure"))

    def test_bridge_failure_never_sets_a_native_cookie(self):
        self.ensure.side_effect = core.Error("Synthetic unavailable bridge", 503)
        headers, result = self.request()
        self.assertEqual(headers[0], "Status: 503 Service Unavailable")
        self.assertFalse(any(header.startswith("Set-Cookie:") for header in headers))
        self.assertIn("error", result)
        self.assertNotIn(self.sid, json.dumps(result))

    def test_logout_destroys_shared_session_and_clears_all_native_cookie_paths(self):
        headers, result = self.request({"PATH_INFO": "/logout"})
        self.assertEqual(headers[0], "Status: 200 OK")
        self.assertFalse(result["authenticated"])
        self.bus.assert_any_call("session", "destroy", {"ubus_rpc_session": self.sid})
        native = [header for header in headers if header.startswith("Set-Cookie: sysauth_")]
        self.assertEqual(len(native), 4)
        self.assertEqual({header.split("Path=", 1)[1].split(";", 1)[0] for header in native},
                         {"/cgi-bin/luci", "/cgi-bin/luci/"})
        for header in native:
            self.assertIn("Max-Age=0", header)
            self.assertNotIn(self.sid, header)
        self.ensure.assert_not_called()

    def test_login_and_setup_rotation_clear_previous_luci_cookies(self):
        for route in ("login", "setup"):
            self.setup.return_value = route == "setup"
            self.commands.side_effect = None
            self.commands.return_value = subprocess.CompletedProcess([], 0, "", "")
            with self.subTest(route=route):
                headers, result = self.request({"PATH_INFO": "/" + route}, {**self.body, "password": "synthetic-test-password"})
                self.assertEqual(headers[0], "Status: 200 OK")
                self.assertTrue(result["authenticated"])
                native = [header for header in headers if header.startswith("Set-Cookie: sysauth_")]
                self.assertEqual(len(native), 4)
                self.assertTrue(all("Max-Age=0" in header for header in native))
                self.assertTrue(any(header.startswith("Set-Cookie: teavpn_session=" + self.new_sid) for header in headers))
        self.ensure.assert_not_called()

    def test_wrong_methods_cannot_create_luci_cookie(self):
        for method in ("GET", "DELETE", "PUT"):
            with self.subTest(method=method):
                headers, _ = self.request({"REQUEST_METHOD": method})
                self.assertIn(headers[0], ("Status: 404 Not Found", "Status: 405 Method Not Allowed"))
                self.assertFalse(any(header.startswith("Set-Cookie:") for header in headers))
        self.ensure.assert_not_called()


if __name__ == "__main__":
    unittest.main()
