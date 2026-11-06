"""Native LuCI/rpcd SSO contract; no live router or real credentials."""
import contextlib
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

RUNTIME = Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"
sys.path.insert(0, str(RUNTIME))
core = importlib.import_module("core")
bridge = importlib.import_module("luci_bridge")


class LuCIBridgeTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        directory = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stack.enter_context(patch.object(core, "RUN", directory / "run"))
        self.sid = "ab" * 16
        self.token = "cd" * 16
        self.session = {"ubus_rpc_session": self.sid, "data": {"username": "root"}}
        self.values = {"username": "root"}
        self.calls = []
        self.bus = self.stack.enter_context(patch.object(bridge, "ubus", side_effect=self.ubus))
        self.stack.enter_context(patch.object(bridge.secrets, "token_hex", return_value=self.token))

    def ubus(self, obj, method, payload=None, check=True):
        self.calls.append((obj, method, payload, check))
        self.assertEqual(obj, "session")
        self.assertEqual(payload["ubus_rpc_session"], self.sid)
        if method == "list":
            return self.session
        if method == "get":
            return {"values": dict(self.values)}
        if method == "set":
            # Session.set merges data; root identity and existing values persist.
            self.assertEqual(set(payload["values"]), {"token"})
            self.values.update(payload["values"])
            return {}
        self.fail("Unexpected native session operation: " + method)

    def test_root_session_gets_native_luci_csrf_token_once(self):
        result = bridge.ensure_session(self.sid)
        self.assertEqual(result, {"url": "/cgi-bin/luci/admin/status/overview", "authenticated": True})
        self.assertEqual(self.values, {"username": "root", "token": self.token})
        self.assertEqual([call[1] for call in self.calls], ["list", "get", "set", "get"])
        self.assertNotIn(self.sid, json.dumps(result))
        self.assertNotIn(self.token, json.dumps(result))
        self.calls.clear()
        bridge.ensure_session(self.sid)
        self.assertEqual([call[1] for call in self.calls], ["list", "get"])

    def test_existing_luci_token_preserved_for_other_tabs(self):
        existing = "ef" * 16
        self.values["token"] = existing
        bridge.ensure_session(self.sid)
        self.assertEqual(self.values["token"], existing)
        self.assertEqual([call[1] for call in self.calls], ["list", "get"])

    def test_invalid_and_anonymous_sids_never_reach_rpcd(self):
        for sid in (None, "", "0" * 32, "a" * 31, "A" * 32, "x" * 32, self.sid + "\r\nSet-Cookie: forged=1"):
            with self.subTest(sid=sid), self.assertRaises(core.Error) as error:
                bridge.ensure_session(sid)
            self.assertEqual(error.exception.status, 401)
        self.bus.assert_not_called()

    def test_guest_expired_or_mismatched_sessions_cannot_be_promoted(self):
        for session in ({}, {"ubus_rpc_session": self.sid, "data": {"username": "guest"}},
                        {"ubus_rpc_session": "ff" * 16, "data": {"username": "root"}}):
            self.session = session
            self.calls.clear()
            with self.subTest(session=session), self.assertRaises(core.Error) as error:
                bridge.ensure_session(self.sid)
            self.assertEqual(error.exception.status, 401)
            self.assertEqual([call[1] for call in self.calls], ["list"])

    def test_session_get_identity_checked_again_before_token_write(self):
        self.values["username"] = "guest"
        with self.assertRaises(core.Error) as error:
            bridge.ensure_session(self.sid)
        self.assertEqual(error.exception.status, 401)
        self.assertEqual([call[1] for call in self.calls], ["list", "get"])

    def test_malformed_existing_csrf_is_not_silently_replaced(self):
        for token in ("", 123, [], {}, "not-a-stock-luci-token", "ff" * 16 + "\n"):
            self.values["token"] = token
            self.calls.clear()
            with self.subTest(token=token), self.assertRaises(core.Error) as error:
                bridge.ensure_session(self.sid)
            self.assertEqual(error.exception.status, 503)
            self.assertEqual([call[1] for call in self.calls], ["list", "get"])

    def test_failed_token_write_does_not_claim_authenticated_luci(self):
        def no_op(obj, method, payload=None, check=True):
            if method == "set":
                return {}
            return self.ubus(obj, method, payload, check)
        self.bus.side_effect = no_op
        with self.assertRaises(core.Error) as error:
            bridge.ensure_session(self.sid)
        self.assertEqual(error.exception.status, 503)
        self.assertNotIn(self.token, str(error.exception))

    def test_http_cookie_is_scoped_and_httponly_without_json_sid(self):
        headers = bridge.cookie_headers(self.sid)
        self.assertEqual(len(headers), 1)
        name, value = headers[0]
        self.assertEqual(name, "Set-Cookie")
        self.assertTrue(value.startswith("sysauth_http=" + self.sid + ";"))
        for flag in ("Path=/cgi-bin/luci/;", "HttpOnly", "SameSite=Strict", "Max-Age=1800"):
            self.assertIn(flag, value)
        self.assertNotIn("Secure", value)

    def test_https_cookie_uses_native_secure_cookie_name(self):
        value = bridge.cookie_headers(self.sid, secure=True)[0][1]
        self.assertTrue(value.startswith("sysauth_https="))
        self.assertTrue(value.endswith("; Secure"))

    def test_cookie_helpers_reject_header_injection(self):
        for sid in ("0" * 32, self.sid + "\r\nLocation: https://evil.example", 123):
            with self.subTest(sid=sid), self.assertRaises(core.Error):
                bridge.cookie_headers(sid)

    def test_logout_expires_both_native_cookie_names_on_matching_path(self):
        headers = bridge.clear_cookie_headers()
        self.assertEqual(len(headers), 4)
        self.assertEqual({value.split("=", 1)[0] for _, value in headers}, {"sysauth_http", "sysauth_https"})
        for key, value in headers:
            self.assertEqual(key, "Set-Cookie")
            self.assertIn("Path=/cgi-bin/luci", value)
            self.assertIn("Max-Age=0", value)
            self.assertNotIn(self.sid, value)
        self.assertEqual({value.split("Path=", 1)[1].split(";", 1)[0] for _, value in headers},
                         {"/cgi-bin/luci", "/cgi-bin/luci/"})
        for _, value in bridge.clear_cookie_headers(secure=True):
            self.assertTrue(value.endswith("; Secure"))


if __name__ == "__main__":
    unittest.main()
