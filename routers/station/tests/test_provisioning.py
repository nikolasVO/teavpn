"""Portable account finalization without a live router or account mutation."""
import io
import json
from pathlib import Path
import ssl
import sys
import unittest
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from teavpn_station import StationError
from teavpn_station.provisioning import AccountPlan, CloudAccountClient, RouterPanelClient, finalize_account


class Response(io.BytesIO):
    status = 200
    def __init__(self, url, payload):
        super().__init__(json.dumps(payload).encode())
        self.url = url
    def geturl(self):
        return self.url


class Opener:
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []
    def open(self, request, timeout):
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return Response(request.full_url, reply)


class Cloud:
    def __init__(self, clients=None):
        self.token = "private-test-token"
        self.operations = []
        self.available = clients if clients is not None else [{"id": "slot-one"}]
    def create(self, plan):
        self.operations.append("create")
        return {"xray_client_id": "slot-one"}
    def login(self, email, password):
        self.operations.append("login")
    def clients(self):
        return self.available
    def approve(self, code, client_id):
        self.operations.append(("approve", code, client_id))

    def devices(self):
        return [{"id": "12345678-1234-4234-8234-123456789abc", "status": "active", "xray_client_id": "slot-one"}]


class Panel:
    def __init__(self, status="annual"):
        self.operations = []
        self.status = status
    def login(self, password):
        self.operations.append("login")
    def request(self, method, path, body=None):
        self.operations.append((method, path, body))
        if path == "vpn":
            return {"enabled": body.get("enabled", False), "pairing": {"paired": False}}
        if path == "pair":
            return {"userCode": "ABCD-1234"}
    def state(self):
        return {"enabled": False, "pairing": {"paired": True}, "subscription": {"status": self.status, "label": "MAX"}}
    def logout(self):
        self.operations.append("logout")


class ProvisioningTests(unittest.TestCase):
    def plan(self, **changes):
        return AccountPlan(mode="existing", email="owner@example.org", password="secret-password", **changes)

    def test_preview_omits_password_and_matches_explicit_duration(self):
        plan = AccountPlan(mode="new", email="owner@example.org", password="private-account-password", name="Owner",
                           admin_username="root", admin_password="private-admin-password", subscription="max_12m")
        preview = plan.preview()
        self.assertEqual(preview["subscription"]["duration_days"], 365)
        self.assertFalse(preview["creates_payment"])
        self.assertFalse(preview["vpn_enabled"])
        self.assertNotIn("private-", repr(plan))
        self.assertNotIn("private-", json.dumps(preview))

    def test_cloud_origin_and_tls_verification_are_mandatory(self):
        for origin in ("http://example.org", "https://user:pass@example.org", "https://example.org/api", "https://example.org?token=x"):
            with self.subTest(origin=origin), self.assertRaises(StationError):
                CloudAccountClient(origin)
        with self.assertRaises(StationError):
            CloudAccountClient(context=ssl._create_unverified_context())

    def test_arbitrary_paths_rejected_before_network_and_errors_redacted(self):
        opener = Opener([urllib.error.HTTPError("https://vpntea.store/api/auth/login-email", 401,
                          "server-echo-private-password", {}, io.BytesIO(b"private-password"))])
        client = CloudAccountClient(opener=opener)
        with self.assertRaises(StationError) as raised:
            client.login("owner@example.org", "private-password")
        self.assertEqual(str(raised.exception), "ACCOUNT_AUTH_REJECTED")
        with self.assertRaises(StationError):
            client.request("POST", "/admin/arbitrary-command", {})
        self.assertEqual(len(opener.requests), 1)

    def test_redirects_are_never_followed(self):
        opener = Opener([urllib.error.HTTPError("https://vpntea.store/api/auth/login-email", 307,
                                               "Redirect", {"Location": "https://evil.example"}, None)])
        with self.assertRaises(StationError) as raised:
            CloudAccountClient(opener=opener).login("owner@example.org", "password")
        self.assertEqual(raised.exception.code, "ACCOUNT_REDIRECT_REJECTED")
        self.assertEqual(len(opener.requests), 1)

    def test_panel_private_ip_csrf_and_credentials_stay_local(self):
        for ip in ("8.8.8.8", "192.168.32.1/path", "localhost"):
            with self.subTest(ip=ip), self.assertRaises(StationError):
                RouterPanelClient(ip)
        opener = Opener([{"csrfToken": "b" * 64}, {"authenticated": True, "csrfToken": "c" * 64}, {"enabled": False}])
        panel = RouterPanelClient(opener=opener)
        with self.assertRaises(StationError):
            panel.request("POST", "vpn", {"enabled": False})
        panel.login("private-panel-password")
        panel.request("POST", "vpn", {"enabled": False})
        self.assertTrue(all(req.full_url.startswith("http://192.168.32.1/cgi-bin/teavpn/") for req in opener.requests))
        self.assertEqual(json.loads(opener.requests[-1].data)["_csrf"], "c" * 64)
        self.assertNotIn("password", json.loads(opener.requests[-1].data))

    def test_unbound_does_not_contact_cloud_and_vpn_off_is_verified(self):
        cloud, panel = Cloud(), Panel()
        result = finalize_account(AccountPlan(), "panel", cloud=cloud, panel=panel)
        self.assertEqual(cloud.operations, [])
        self.assertEqual(result, {"mode": "unbound", "paired": False, "vpn_enabled": False})
        self.assertEqual(panel.operations[1], ("POST", "vpn", {"enabled": False, "allowDirect": False}))
        self.assertEqual(panel.operations[-1], "logout")
        self.assertIsNone(cloud.token)

    def test_existing_account_requires_explicit_choice_for_multiple_slots(self):
        cloud, panel = Cloud([{"id": "slot-one"}, {"id": "slot-two"}]), Panel()
        with self.assertRaises(StationError) as raised:
            finalize_account(self.plan(), "panel", cloud=cloud, panel=panel)
        self.assertEqual(raised.exception.code, "ACCOUNT_SLOT_SELECTION_REQUIRED")
        self.assertFalse(any(isinstance(op, tuple) and op[0] == "approve" for op in cloud.operations))
        result = finalize_account(self.plan(), "panel", cloud=Cloud([{"id": "slot-one"}, {"id": "slot-two"}]),
                                  panel=Panel(), choose_client=lambda slots: "slot-two")
        self.assertTrue(result["paired"])
        self.assertTrue(result["vpn_enabled"])

    def test_new_unpaid_account_can_bind_without_enabling_vpn(self):
        plan = AccountPlan(mode="new", email="new@example.org", password="private-account-password", name="New Owner",
                           admin_username="owner", admin_password="private-admin-password", subscription="max_unpaid")
        cloud, panel = Cloud(), Panel(status="unpaid")
        result = finalize_account(plan, "panel", cloud=cloud, panel=panel)
        self.assertEqual(cloud.operations[:2], ["create", "login"])
        self.assertEqual(result["subscription"]["status"], "unpaid")
        self.assertTrue(result["account_created"])
        self.assertFalse(result["vpn_enabled"])
        self.assertEqual(panel.operations[1], ("POST", "vpn", {"enabled": False, "allowDirect": False}))
        self.assertNotIn(("POST", "vpn", {"enabled": True}), panel.operations)

    def test_verified_paid_access_enables_vpn_after_pairing_for_each_supported_status(self):
        for status in ("active", "annual", "lifetime"):
            with self.subTest(status=status):
                cloud, panel = Cloud(), Panel(status=status)
                result = finalize_account(self.plan(), "panel", cloud=cloud, panel=panel)
                self.assertTrue(result["vpn_enabled"])
                self.assertEqual(panel.operations[-2], ("POST", "vpn", {"enabled": True}))
                self.assertEqual(panel.operations[-1], "logout")

    def test_failed_activation_does_not_report_a_finished_vpn_setup(self):
        panel = Panel()
        original = panel.request
        def request(method, path, body=None):
            value = original(method, path, body)
            return {**value, "enabled": False} if path == "vpn" else value
        panel.request = request
        with self.assertRaisesRegex(StationError, "VPN_ON_NOT_CONFIRMED"):
            finalize_account(self.plan(), "panel", cloud=Cloud(), panel=panel)
        self.assertEqual(panel.operations[-1], "logout")

    def test_new_account_checks_server_catalog_before_issuing_grant(self):
        plan = AccountPlan(mode="new", email="new@example.org", password="private-account-password", name="New Owner",
                           admin_username="owner", admin_password="private-admin-password", subscription="max_12m")
        opener = Opener([{"token": "t" * 64, "admin": {"role": "superadmin"}},
                         {"subscriptions": [{"id": "max_12m", "duration_days": 30, "is_lifetime": False}], "creates_payment": False}])
        with self.assertRaises(StationError) as raised:
            CloudAccountClient(opener=opener).create(plan)
        self.assertEqual(raised.exception.code, "ACCOUNT_CATALOG_CHANGED")
        self.assertEqual(len(opener.requests), 2)

    def test_pending_pairing_never_claims_finished(self):
        panel = Panel()
        panel.state = lambda: {"enabled": False, "pairing": {"paired": False}}
        with self.assertRaises(StationError) as raised:
            finalize_account(self.plan(), "panel", cloud=Cloud(), panel=panel, attempts=1)
        self.assertEqual(raised.exception.code, "ACCOUNT_PAIRING_PENDING")
        self.assertEqual(panel.operations[-1], "logout")

    def test_missing_or_unknown_subscription_data_cannot_mark_router_ready(self):
        for status in (None, "invented-plan", True, "", [], {}):
            panel = Panel(status=status)
            with self.subTest(status=status), self.assertRaises(StationError) as raised:
                finalize_account(self.plan(), "panel", cloud=Cloud(), panel=panel, attempts=1)
            self.assertEqual(raised.exception.code, "ACCOUNT_SUBSCRIPTION_STATUS_INVALID")
        panel = Panel(status="unknown")
        with self.assertRaises(StationError) as raised:
            finalize_account(self.plan(), "panel", cloud=Cloud(), panel=panel, attempts=1)
        self.assertEqual(raised.exception.code, "ACCOUNT_PAIRING_PENDING")

    def test_new_account_plan_must_match_confirmed_router_subscription(self):
        plan = AccountPlan(mode="new", email="new@example.org", password="private-account-password", name="New Owner",
                           admin_username="owner", admin_password="private-admin-password", subscription="max_forever")
        with self.assertRaises(StationError) as raised:
            finalize_account(plan, "panel", cloud=Cloud(), panel=Panel(status="annual"))
        self.assertEqual(raised.exception.code, "ACCOUNT_SUBSCRIPTION_PLAN_MISMATCH")

    def test_pair_resume_requires_same_owned_device_and_slot(self):
        panel = Panel()
        state = {"enabled": False, "pairing": {"paired": True, "deviceId": "12345678-1234-4234-8234-123456789abc"},
                 "subscription": {"status": "annual"}}
        panel.request = lambda method, path, body=None: {**state, "enabled": (body or {}).get("enabled", False)}
        panel.state = lambda: state
        cloud = Cloud()
        result = finalize_account(self.plan(), "panel", cloud=cloud, panel=panel)
        self.assertTrue(result["paired"])
        self.assertFalse(any(isinstance(op, tuple) and op[0] == "approve" for op in cloud.operations))
        cloud = Cloud()
        cloud.devices = lambda: [{"id": "12345678-1234-4234-8234-123456789abc", "status": "active", "xray_client_id": "other-slot"}]
        with self.assertRaises(StationError) as raised:
            finalize_account(self.plan(), "panel", cloud=cloud, panel=panel)
        self.assertEqual(raised.exception.code, "ROUTER_BINDING_OWNER_MISMATCH")

    def test_account_creation_polls_short_requests_after_durable_pending_response(self):
        plan = AccountPlan(mode="new", email="new@example.org", password="private-account-password", name="New Owner",
                           admin_username="owner", admin_password="private-admin-password", subscription="max_12m")
        operation = "12345678-1234-4234-8234-123456789abc"
        opener = Opener([{"token": "t" * 64, "admin": {"role": "superadmin"}},
                         {"subscriptions": [{"id": "max_12m", "duration_days": 365, "is_lifetime": False}], "creates_payment": False},
                         {"operation_id": operation, "status": "provisioning"},
                         {"operation_id": operation, "status": "active", "email": "new@example.org", "subscription": {"id": "max_12m"},
                          "source": "operator_grant", "vpn_enabled": False, "xray_client_id": "slot-one"}])
        result = CloudAccountClient(opener=opener).create(plan, sleep=lambda _: None)
        self.assertEqual(result["status"], "active")
        self.assertEqual(opener.requests[-1].method, "GET")
        self.assertEqual(opener.requests[-1].full_url, "https://vpntea.store/api/admin/routers/provisioning/accounts/" + operation)


if __name__ == "__main__":
    unittest.main()
