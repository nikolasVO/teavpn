"""Telegram PKCE consent with scripted HTTPS responses; no bot or live API."""
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from teavpn_station import StationError
from teavpn_station import provisioning
from teavpn_station.provisioning import AccountPlan, CloudAccountClient, finalize_account
from teavpn_station.telegram_login import TelegramLogin, validate_verification_url
from test_provisioning import Opener

USER = "12345678-1234-4234-8234-123456789abc"
OTHER_USER = "87654321-1234-4234-8234-123456789abc"
MOBILE = "22345678-1234-4234-8234-123456789abc"
ROUTER = "32345678-1234-4234-8234-123456789abc"
PROFILE = "42345678-1234-4234-8234-123456789abc"
OTHER_PROFILE = "52345678-1234-4234-8234-123456789abc"
TG = "123456789"
TOKEN = "private-fixture-header.private-fixture-body.private-fixture-signature"
REQUEST = "mra_" + "R" * 24
DEVICE_CODE = "mdd_" + "D" * 43
EPOCH = 1800000000


class Clock:
    def __init__(self):
        self.value = 0
        self.sleeps = []
    def clock(self): return self.value
    def wall(self): return EPOCH + self.value
    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.value += seconds


def started(**changes):
    value = {"request_id": REQUEST, "device_code": DEVICE_CODE, "user_code": "ABCD-1234", "purpose": "user",
             "verification_url": "https://vpntea.store/api/mobile/v1/auth/telegram/open/" + REQUEST,
             "expires_at": datetime.fromtimestamp(EPOCH + 600, timezone.utc).isoformat(), "interval": 3}
    value.update(changes)
    return value


def approved(**changes):
    value = {"status": "approved", "token": TOKEN, "user": {"id": USER, "name": "Owner"}, "device_id": MOBILE}
    value.update(changes)
    return value


def account(**changes):
    value = {"user": {"id": USER, "name": "Owner", "username": "owner_fixture"},
             "devices": [{"id": MOBILE, "current": True, "name": "TeaVPN Router Setup", "platform": "web"}]}
    value.update(changes)
    return value


class TelegramLoginTests(unittest.TestCase):
    def setup_login(self, responses):
        self.clock = Clock()
        self.opener = Opener(responses)
        self.cloud = CloudAccountClient(opener=self.opener)
        self.login = TelegramLogin(self.cloud, TG, USER, sleep=self.clock.sleep,
                                   clock=self.clock.clock, wall_time=self.clock.wall)
        return self.login

    def test_pkce_challenge_matches_same_secret_verifier_and_browser_gets_only_public_fields(self):
        login = self.setup_login([started(), {"status": "pending", "interval": 3}, approved(), account(), {"revoked": True}])
        public = []
        with patch("sys.stdout", new=io.StringIO()) as output:
            identity = login.login(notify=public.append)
            login.close()
        body = json.loads(self.opener.requests[0].data)
        polls = [json.loads(request.data) for request in self.opener.requests if request.full_url.endswith("/telegram/poll")]
        self.assertEqual(body["purpose"], "user")
        self.assertEqual(body["platform"], "web")
        self.assertEqual(body["device_name"], "TeaVPN Router Setup")
        verifier = polls[0]["code_verifier"]
        self.assertEqual(len(verifier), 43)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        self.assertEqual(body["code_challenge"], challenge)
        self.assertEqual(polls[1]["code_verifier"], verifier)
        self.assertEqual(self.clock.sleeps, [3, 3])
        self.assertEqual(set(public[0]), {"verification_url", "request_id", "user_code", "expires_at"})
        for secret in (TOKEN, DEVICE_CODE, verifier):
            self.assertNotIn(secret, json.dumps(public) + output.getvalue() + json.dumps(identity))
        self.assertEqual(identity["user_id"], USER)
        self.assertEqual(identity["telegram_id"], TG)
        self.assertEqual(self.opener.requests[-1].method, "DELETE")
        self.assertTrue(self.opener.requests[-1].full_url.endswith("/mobile/v1/devices/" + MOBILE))
        self.assertFalse(any("/router/v1/account/devices/" in request.full_url for request in self.opener.requests))
        self.assertIsNone(self.cloud.token)

    def test_browser_url_rejects_other_origin_credentials_queries_fragments_and_redirect_paths(self):
        for url in ("http://vpntea.store/api/mobile/v1/auth/telegram/open/" + REQUEST,
                    "https://evil.example/api/mobile/v1/auth/telegram/open/" + REQUEST,
                    "https://user:pass@vpntea.store/api/mobile/v1/auth/telegram/open/" + REQUEST,
                    started()["verification_url"] + "?next=https://evil.example", started()["verification_url"] + "#x",
                    "https://vpntea.store/api/mobile/v1/auth/telegram/open/../" + REQUEST):
            with self.subTest(url=url), self.assertRaises(StationError):
                validate_verification_url("https://vpntea.store", url, REQUEST)

    def test_admin_purpose_or_malformed_start_never_opens_browser_or_polls(self):
        for changes in ({"purpose": "admin"}, {"device_code": 123}, {"user_code": []}, {"request_id": True},
                        {"expires_at": False}, {"interval": True}, {"interval": 1}):
            login = self.setup_login([started(**changes)])
            shown = []
            with self.subTest(changes=changes), self.assertRaises(StationError):
                login.login(notify=shown.append)
            self.assertEqual(len(self.opener.requests), 1)
            self.assertEqual(shown, [])

    def test_rate_limit_waits_again_with_same_pkce_and_never_tight_loops(self):
        rate = urllib.error.HTTPError("https://vpntea.store/api/mobile/v1/auth/telegram/poll", 429,
                                     "private-device-code", {}, io.BytesIO(b"secret-error"))
        login = self.setup_login([started(), rate, approved(), account(), {"revoked": True}])
        login.login(); login.close()
        polls = [json.loads(request.data) for request in self.opener.requests if request.full_url.endswith("/telegram/poll")]
        self.assertEqual(polls[0], polls[1])
        self.assertEqual(self.clock.sleeps, [3, 3])

    def test_expired_denied_and_consumed_requests_have_fixed_errors_without_tokens(self):
        for response, expected in (({"status": "denied"}, "TELEGRAM_LOGIN_DENIED"),
                                   ({"status": "expired"}, "TELEGRAM_LOGIN_EXPIRED"),
                                   (urllib.error.HTTPError("https://vpntea.store/api/mobile/v1/auth/telegram/poll", 410,
                                    TOKEN, {}, io.BytesIO(DEVICE_CODE.encode())), "TELEGRAM_LOGIN_EXPIRED_OR_DENIED")):
            login = self.setup_login([started(), response])
            with self.subTest(expected=expected), self.assertRaisesRegex(StationError, expected) as raised:
                login.login()
            self.assertNotIn(TOKEN, str(raised.exception))
            self.assertIsNone(self.cloud.token)

    def test_deadline_is_bounded_without_polling_past_expiry(self):
        expiration = datetime.fromtimestamp(EPOCH + 7, timezone.utc).isoformat()
        login = self.setup_login([started(expires_at=expiration), {"status": "pending", "interval": 3},
                                  {"status": "pending", "interval": 3}])
        with self.assertRaisesRegex(StationError, "TELEGRAM_LOGIN_EXPIRED"):
            login.login()
        self.assertEqual(self.clock.sleeps, [3, 3])

    def test_wrong_verified_user_is_rejected_and_only_new_confirmed_mobile_session_is_removed(self):
        login = self.setup_login([started(), approved(user={"id": OTHER_USER}),
                                  account(user={"id": OTHER_USER, "name": "Another"}), {"revoked": True}])
        with self.assertRaisesRegex(StationError, "TELEGRAM_ACCOUNT_MISMATCH"):
            login.login()
        self.assertEqual(self.opener.requests[-1].method, "DELETE")
        self.assertTrue(self.opener.requests[-1].full_url.endswith("/mobile/v1/devices/" + MOBILE))
        self.assertIsNone(self.cloud.token)

    def test_poll_user_and_authenticated_account_must_both_match_the_trusted_pin(self):
        login = self.setup_login([started(), approved(), account(user={"id": OTHER_USER}), {"revoked": True}])
        with self.assertRaisesRegex(StationError, "TELEGRAM_ACCOUNT_MISMATCH"):
            login.login()
        self.assertIsNone(self.cloud.token)

    def test_mismatched_current_device_is_never_deleted_as_cleanup(self):
        login = self.setup_login([started(), approved(), account(devices=[{"id": ROUTER, "current": True}])])
        with self.assertRaisesRegex(StationError, "TELEGRAM_CURRENT_SESSION_UNCONFIRMED"):
            login.login()
        self.assertFalse(any(request.method == "DELETE" for request in self.opener.requests))
        self.assertIsNone(self.cloud.token)

    def test_header_injection_tokens_are_rejected_before_authenticated_requests(self):
        for token in (TOKEN + "\nX-Auth: secret", TOKEN + " ", TOKEN + "\x00", "x" * 8193):
            login = self.setup_login([started(), approved(token=token)])
            with self.subTest(length=len(token)), self.assertRaisesRegex(StationError, "TELEGRAM_POLL_RESPONSE_INVALID"):
                login.login()
            self.assertEqual(len(self.opener.requests), 2)
            self.assertIsNone(self.cloud.token)

    def test_known_cleanup_failure_is_reported_and_token_is_discarded(self):
        error = urllib.error.HTTPError("https://vpntea.store/api/mobile/v1/devices/" + MOBILE, 503, TOKEN, {}, io.BytesIO())
        login = self.setup_login([started(), approved(), account(), error])
        login.login()
        with self.assertRaisesRegex(StationError, "TELEGRAM_SESSION_CLEANUP_PENDING"):
            login.close()
        self.assertIsNone(self.cloud.token)


class UserCloud:
    origin = "https://vpntea.store"
    def __init__(self):
        self.token = self.admin_token = None
        self.operations = []
        self.available = [{"id": PROFILE, "name": "MAX own profile"}]
        self.owned = [{"id": ROUTER, "status": "active", "xray_client_id": PROFILE}]
        self.approval_error = None
    def clients(self): self.operations.append("clients"); return self.available
    def devices(self): self.operations.append("owned-router-devices"); return self.owned
    def approve(self, code, client_id):
        self.operations.append(("approve", code, client_id))
        if self.approval_error: raise self.approval_error
        return {"status": "approved", "device_id": ROUTER}


class UserPanel:
    def __init__(self, paired=False, pending=False):
        self.operations = []
        self.paired, self.pending = paired, pending
        self.subscription = {"status": "lifetime", "label": "MAX навсегда"}
    def login(self, password): self.operations.append("panel-login")
    def request(self, method, path, body=None):
        self.operations.append((method, path, body))
        if path == "vpn":
            pairing = {"paired": self.paired}
            if self.paired: pairing["deviceId"] = ROUTER
            if self.pending: pairing["userCode"] = "ABCD-1234"
            return {"enabled": body.get("enabled", False), "pairing": pairing}
        if path == "pair": return {"userCode": "ABCD-1234"}
    def state(self): return {"enabled": False, "pairing": {"paired": True, "deviceId": ROUTER}, "subscription": self.subscription}
    def logout(self): self.operations.append("panel-logout")


class Session:
    instances = []
    mismatch = False
    cleanup_error = False
    def __init__(self, cloud, telegram_id, expected_user_id, **kwargs):
        self.cloud, self.tg, self.user = cloud, telegram_id, expected_user_id
        self.closed = False
        self.instances.append(self)
    def login(self, notify=None):
        self.cloud.token = TOKEN
        return {"telegram_id": self.tg, "user_id": OTHER_USER if self.mismatch else self.user,
                "user_name": "Owner Fixture", "username": "owner_fixture"}
    def close(self):
        self.closed = True; self.cloud.token = None
        if self.cleanup_error: raise StationError("TELEGRAM_SESSION_CLEANUP_PENDING")


class TelegramFinalizationTests(unittest.TestCase):
    def setUp(self):
        Session.instances = []; Session.mismatch = Session.cleanup_error = False
        self.addCleanup(patch.stopall)
        patch.object(provisioning, "TelegramLogin", Session).start()
        self.cloud, self.panel = UserCloud(), UserPanel()
    def plan(self, **changes):
        fields = {"mode": "telegram", "telegram_id": TG, "expected_user_id": USER, "client_id": PROFILE, "subscription": ""}
        fields.update(changes)
        return AccountPlan(**fields)
    def finish(self, **kwargs):
        return finalize_account(self.plan(), "private-panel-password", cloud=self.cloud, panel=self.panel, **kwargs)

    def test_plan_requires_verified_mapping_and_no_user_or_admin_password(self):
        self.plan().validate()
        for changes in ({"expected_user_id": ""}, {"telegram_id": "0123"}, {"password": "password"},
                        {"admin_password": "admin-password"}, {"email": "user@example.org"}):
            with self.subTest(changes=changes), self.assertRaises(StationError): self.plan(**changes).validate()

    def test_owned_slot_is_remembered_before_approval_and_result_has_verified_identity_not_email(self):
        selected = []
        def remember(value):
            if "device_id" not in value:
                self.assertFalse(any(isinstance(op, tuple) for op in self.cloud.operations))
            selected.append(value)
        result = self.finish(remember_selection=remember)
        self.assertEqual(result["mode"], "telegram")
        self.assertEqual(result["telegram_id"], TG)
        self.assertEqual(result["user_id"], USER)
        self.assertEqual(result["client_id"], PROFILE)
        self.assertEqual(result["device_id"], ROUTER)
        self.assertNotIn("email", result)
        self.assertTrue(result["vpn_enabled"])
        self.assertEqual(result["subscription"], {"status": "lifetime", "label": "MAX навсегда", "expires_at": None})
        self.assertEqual(selected[0]["client_id"], PROFILE)
        self.assertEqual(selected[-1]["device_id"], ROUTER)
        self.assertTrue(Session.instances[-1].closed)
        self.assertIsNone(self.cloud.token)

    def test_annual_expiry_is_normalized_for_handoff_and_control_whitespace_cannot_enter_saved_card(self):
        from teavpn_station.wizard import Installer
        expiry = "2027-11-07T12:00:00+00:00"
        self.panel.subscription = {"status": "annual", "label": "MAX 12 мес.", "expiresAt": expiry}
        result = self.finish()
        self.assertEqual(result["subscription"]["expires_at"], expiry)
        self.assertNotIn("expiresAt", result["subscription"])
        state = {"telegram_id": TG, "expected_user_id": USER, "client_id": PROFILE,
                 "expected_device_id": ROUTER, "telegram_selection_verified": True}
        installer = Installer.__new__(Installer)
        safe = installer.telegram_completion(state, result)
        self.assertEqual(safe["subscription"]["expires_at"], expiry)
        for unsafe in (expiry + "\n", " " + expiry, expiry + "\u2028private-fixture"):
            with self.subTest(unsafe=repr(unsafe)), self.assertRaises(StationError):
                installer.telegram_completion(state, {**result, "subscription": {**result["subscription"], "expires_at": unsafe}})

    def test_unowned_profile_pin_stops_before_local_pair_and_cleans_login(self):
        self.cloud.available = [{"id": OTHER_PROFILE}]
        with self.assertRaisesRegex(StationError, "ACCOUNT_SLOT_UNAVAILABLE"): self.finish()
        self.assertFalse(any(isinstance(op, tuple) and op[1] == "pair" for op in self.panel.operations))
        self.assertTrue(Session.instances[-1].closed)

    def test_wrong_user_identity_stops_before_local_pair_even_if_slot_is_listed(self):
        Session.mismatch = True
        with self.assertRaisesRegex(StationError, "TELEGRAM_ACCOUNT_MISMATCH"): self.finish()
        self.assertFalse(any(isinstance(op, tuple) and op[1] == "pair" for op in self.panel.operations))
        self.assertFalse(any(isinstance(op, tuple) for op in self.cloud.operations))
        self.assertTrue(Session.instances[-1].closed)

    def test_resume_verifies_owned_router_and_slot_without_creating_another_binding(self):
        self.panel.paired = True
        result = finalize_account(self.plan(expected_device_id=ROUTER), "panel", cloud=self.cloud, panel=self.panel)
        self.assertEqual(result["device_id"], ROUTER)
        self.assertIn("owned-router-devices", self.cloud.operations)
        self.assertFalse(any(isinstance(op, tuple) for op in self.cloud.operations))
        self.cloud.owned = [{"id": ROUTER, "status": "active", "xray_client_id": OTHER_PROFILE}]
        with self.assertRaisesRegex(StationError, "ROUTER_BINDING_OWNER_MISMATCH"): self.finish()

    def test_acknowledged_pending_approval_is_polled_without_reusing_single_use_user_code(self):
        self.panel.pending = True
        self.cloud.owned[0]["status"] = "pending"
        result = finalize_account(self.plan(expected_device_id=ROUTER), "panel", cloud=self.cloud, panel=self.panel)
        self.assertEqual(result["device_id"], ROUTER)
        self.assertFalse(any(isinstance(op, tuple) for op in self.cloud.operations))

    def test_existing_router_pin_cannot_create_a_replacement_pairing_when_local_code_is_gone(self):
        with self.assertRaisesRegex(StationError, "ROUTER_BINDING_OWNER_MISMATCH"):
            finalize_account(self.plan(expected_device_id=ROUTER), "panel", cloud=self.cloud, panel=self.panel)
        self.assertFalse(any(isinstance(op, tuple) and op[1] == "pair" for op in self.panel.operations))
        self.assertFalse(any(isinstance(op, tuple) for op in self.cloud.operations))
        self.assertTrue(Session.instances[-1].closed)

    def test_lost_approval_ack_resolves_consumed_code_only_through_actual_owned_router_boot(self):
        self.panel.pending = True
        self.cloud.approval_error = StationError("ACCOUNT_HTTP_FAILED", http_status=409)
        result = self.finish()
        self.assertEqual(result["device_id"], ROUTER)
        self.assertIn("owned-router-devices", self.cloud.operations)
        self.assertFalse(any(isinstance(op, tuple) and op[1] == "pair" for op in self.panel.operations))
        self.cloud.owned = []
        with self.assertRaisesRegex(StationError, "ROUTER_BINDING_OWNER_MISMATCH"): self.finish()

    def test_callback_failure_unknown_subscription_and_cleanup_failure_never_claim_success(self):
        with self.assertRaisesRegex(StationError, "CALLBACK_STOP"):
            self.finish(remember_selection=lambda _: (_ for _ in ()).throw(StationError("CALLBACK_STOP")))
        self.assertTrue(Session.instances[-1].closed)
        self.panel.subscription = {"status": "unknown"}
        with self.assertRaisesRegex(StationError, "ACCOUNT_PAIRING_PENDING"): self.finish(attempts=1)
        self.panel.subscription = {"status": "lifetime", "label": "MAX навсегда"}
        Session.cleanup_error = True
        with self.assertRaisesRegex(StationError, "TELEGRAM_SESSION_CLEANUP_PENDING"): self.finish()
        self.assertIsNone(self.cloud.token)

    def test_cancellation_during_panel_logout_still_closes_temporary_login_and_clears_tokens(self):
        def cancel(): raise KeyboardInterrupt()
        self.panel.logout = cancel
        with self.assertRaises(KeyboardInterrupt): self.finish()
        self.assertTrue(Session.instances[-1].closed)
        self.assertIsNone(self.cloud.token)
        self.assertIsNone(self.cloud.admin_token)


if __name__ == "__main__": unittest.main()
