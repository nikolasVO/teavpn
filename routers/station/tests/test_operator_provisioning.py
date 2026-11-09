"""Operator binds an owned physical router without a customer's login."""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from teavpn_station import StationError
from teavpn_station import provisioning
from teavpn_station.provisioning import AccountPlan, CloudAccountClient, finalize_account
from teavpn_station.telegram_login import TelegramAdminLogin
from test_manual_provisioning import ManualPanel
from test_provisioning import Opener
from test_telegram_login import Clock, TOKEN, started, USER, PROFILE, ROUTER, TG

ADMIN_PASSWORD = "Private-Fixture-Operator-Password"
ADMIN_ID = "62345678-1234-4234-8234-123456789abc"


def plan(**changes):
    fields = {"mode": "operator", "telegram_id": TG, "admin_username": "operator",
              "admin_password": ADMIN_PASSWORD, "subscription": ""}
    fields.update(changes)
    return AccountPlan(**fields)


def metadata():
    return {"customer": {"id": USER, "telegram_id": TG, "name": "Customer Fixture",
                         "username": "customer_fixture", "status": "active"},
            "profiles": [{"id": PROFILE, "name": "Customer VPN", "available": True,
                          "access_type": "annual", "access_label": "MAX 12 мес.", "expires_at": None}],
            "devices": [{"id": ROUTER, "status": "active", "xray_client_id": PROFILE}],
            "source": "operator_existing_account", "creates_account": False, "creates_payment": False,
            "vpn_enabled": False}


class OperatorCloud:
    def __init__(self):
        self.token = self.admin_token = None
        self.operations = []
        self.data = metadata()

    def admin_login(self, username, password):
        self.operations.append("operator-login")
        if (username, password) != ("operator", ADMIN_PASSWORD):
            raise StationError("ACCOUNT_AUTH_REJECTED")
        self.admin_token = "Private-Fixture-Admin-Token"

    def operator_account(self, telegram_id):
        self.operations.append(("lookup", telegram_id))
        return copy.deepcopy(self.data)

    def operator_approve(self, code, customer, selected, account_plan):
        self.operations.append(("approve", code, customer["id"], selected["id"], account_plan.operation_id))
        return {"device_id": ROUTER}


class OperatorProvisioningTests(unittest.TestCase):
    def test_plan_requires_operator_authority_and_never_customer_credentials(self):
        self.assertIsInstance(plan().validate(), AccountPlan)
        self.assertIsInstance(plan(admin_auth="telegram", admin_username="", admin_password="").validate(), AccountPlan)
        for fields in ({"password": "customer-password"}, {"email": "customer@example.org"},
                       {"admin_password": ""}, {"admin_auth": "anonymous"}, {"operation_id": "bad"},
                       {"telegram_id": "@customer"}, {"telegram_id": str(2**52)}, {"expected_user_id": "bad"},
                       {"admin_auth": "telegram"}):
            with self.subTest(fields=fields), self.assertRaises(StationError):
                plan(**fields).validate()
        preview = plan().preview()
        self.assertEqual(preview["source"], "operator_existing_account")
        self.assertFalse(preview["creates_account"])
        self.assertFalse(preview["creates_payment"])
        self.assertNotIn(ADMIN_PASSWORD, repr(plan()) + json.dumps(preview))

    def test_cloud_lookup_requires_admin_and_discards_private_customer_fields(self):
        reply = metadata()
        reply["customer"]["password"] = "Private-Fixture-Customer-Password"
        reply["profiles"][0]["config"] = "Private-Fixture-Vless-Config"
        opener = Opener([reply])
        cloud = CloudAccountClient(opener=opener)
        with self.assertRaisesRegex(StationError, "OWNER_ADMIN_REQUIRED"):
            cloud.operator_account(TG)
        self.assertFalse(opener.requests)
        cloud.admin_token = "Private-Fixture-Admin-Token"
        result = cloud.operator_account(TG)
        self.assertEqual(json.loads(opener.requests[0].data), {"telegram_id": TG})
        self.assertNotIn("Private-Fixture", json.dumps(result))
        self.assertEqual(result["customer"]["id"], USER)

    def test_lookup_rejects_wrong_account_duplicate_profiles_and_mutating_responses(self):
        wrong = metadata(); wrong["customer"]["telegram_id"] = "99999999"
        duplicate = metadata(); duplicate["profiles"].append(dict(duplicate["profiles"][0]))
        mutation = metadata(); mutation["creates_account"] = True
        for response in (wrong, duplicate, mutation):
            cloud = CloudAccountClient(opener=Opener([response])); cloud.admin_token = "admin"
            with self.subTest(response=response), self.assertRaises(StationError):
                cloud.operator_account(TG)

    def test_legacy_safe_profile_ids_remain_usable_without_treating_them_as_customer_uuids(self):
        reply = metadata()
        reply["profiles"][0]["id"] = reply["devices"][0]["xray_client_id"] = "legacy.customer-slot"
        cloud = CloudAccountClient(opener=Opener([reply])); cloud.admin_token = "admin"
        result = cloud.operator_account(TG)
        self.assertEqual(result["profiles"][0]["id"], "legacy.customer-slot")
        plan(client_id="legacy.customer-slot").validate()

    def test_cloud_approval_pins_customer_and_profile_with_idempotency(self):
        body = metadata()
        response = {"status": "approved", "device_id": ROUTER, "user_id": USER, "telegram_id": TG,
                    "xray_client_id": PROFILE, "profile_name": "Customer VPN", "source": "operator_existing_account",
                    "vpn_enabled": False}
        opener = Opener([response]); cloud = CloudAccountClient(opener=opener); cloud.admin_token = "admin"
        account_plan = plan()
        self.assertEqual(cloud.operator_approve("ABCD-1234", body["customer"], body["profiles"][0], account_plan), {"device_id": ROUTER})
        sent = json.loads(opener.requests[0].data)
        self.assertEqual(sent["user_id"], USER)
        self.assertEqual(sent["idempotency_key"], account_plan.operation_id)
        self.assertEqual(sent["telegram_id"], TG)
        self.assertNotIn(ADMIN_PASSWORD, json.dumps(sent))

    def test_binding_uses_only_operator_login_and_remembers_target_before_approval(self):
        cloud, panel, remembered = OperatorCloud(), ManualPanel(device=ROUTER, status="annual", label="MAX 12 мес."), []
        def remember(selection):
            if not remembered:
                self.assertFalse(any(isinstance(row, tuple) and row[0] == "approve" for row in cloud.operations))
            remembered.append(selection)
        result = finalize_account(plan(), "Private-Fixture-Panel-Password", cloud=cloud, panel=panel,
                                  remember_selection=remember)
        self.assertEqual(cloud.operations[0], "operator-login")
        self.assertEqual(result["user_id"], USER)
        self.assertEqual(result["device_id"], ROUTER)
        self.assertEqual(result["source"], "operator_existing_account")
        self.assertEqual(remembered[0]["client_id"], PROFILE)
        self.assertEqual(remembered[-1]["device_id"], ROUTER)
        self.assertIsNone(cloud.admin_token)
        self.assertIsNone(cloud.token)
        self.assertEqual(panel.operations[-1], "local-logout")
        self.assertNotIn("Private-Fixture", json.dumps(result))

    def test_wrong_admin_wrong_customer_and_occupied_profile_do_not_start_new_pairing(self):
        for fields, mutation, error in (({"admin_password": "wrong"}, None, "ACCOUNT_AUTH_REJECTED"),
                ({"expected_user_id": ADMIN_ID}, None, "TELEGRAM_ACCOUNT_SELECTION_CHANGED"),
                ({}, "busy", "ACCOUNT_SLOT_UNAVAILABLE")):
            cloud, panel = OperatorCloud(), ManualPanel(device=ROUTER)
            if mutation == "busy": cloud.data["profiles"][0]["available"] = False
            with self.subTest(fields=fields, mutation=mutation), self.assertRaisesRegex(StationError, error):
                finalize_account(plan(**fields), "local", cloud=cloud, panel=panel)
            self.assertFalse(any(isinstance(row, tuple) and row[0] == "approve" for row in cloud.operations))
            self.assertFalse(any(isinstance(row, tuple) and row[1] == "pair" for row in panel.operations))

    def test_resume_proves_owned_device_without_replacing_binding(self):
        cloud, panel = OperatorCloud(), ManualPanel(paired=True, device=ROUTER)
        cloud.data["profiles"][0]["available"] = False
        result = finalize_account(plan(client_id=PROFILE, expected_user_id=USER, expected_device_id=ROUTER), "local",
                                  cloud=cloud, panel=panel)
        self.assertTrue(result["paired"])
        self.assertFalse(any(isinstance(row, tuple) and row[0] == "approve" for row in cloud.operations))
        cloud = OperatorCloud(); cloud.data["devices"] = []
        with self.assertRaisesRegex(StationError, "ROUTER_BINDING_OWNER_MISMATCH"):
            finalize_account(plan(), "local", cloud=cloud, panel=ManualPanel(paired=True, device=ROUTER))

    def test_lost_approval_replays_only_same_pending_code_and_device(self):
        cloud, panel = OperatorCloud(), ManualPanel(pending=True, device=ROUTER)
        cloud.data["profiles"][0]["available"] = False
        result = finalize_account(plan(client_id=PROFILE, expected_user_id=USER, expected_device_id=ROUTER), "local",
                                  cloud=cloud, panel=panel)
        self.assertTrue(result["paired"])
        self.assertEqual([row[1] for row in cloud.operations if isinstance(row, tuple) and row[0] == "approve"], ["ABCD-1234"])
        self.assertFalse(any(isinstance(row, tuple) and row[1] == "pair" for row in panel.operations))
        with self.assertRaisesRegex(StationError, "ROUTER_BINDING_OWNER_MISMATCH"):
            finalize_account(plan(expected_device_id=ROUTER), "local", cloud=OperatorCloud(), panel=ManualPanel(device=ROUTER))

    def test_operator_telegram_auth_is_separate_from_customer_telegram(self):
        cloud, panel = OperatorCloud(), ManualPanel(device=ROUTER)
        session = unittest.mock.Mock()
        notify = unittest.mock.Mock()
        with patch.object(provisioning, "TelegramAdminLogin", return_value=session) as login, \
                patch.object(provisioning, "TelegramLogin", side_effect=AssertionError("customer login forbidden")):
            result = finalize_account(plan(admin_auth="telegram", admin_username="", admin_password=""), "local",
                                      cloud=cloud, panel=panel, operator_notify=notify)
        login.assert_called_once()
        session.login.assert_called_once_with(notify=notify)
        session.close.assert_called_once()
        self.assertTrue(result["paired"])
        self.assertNotIn("operator-login", cloud.operations)


class TelegramAdminLoginTests(unittest.TestCase):
    def login(self, responses):
        clock = Clock(); opener = Opener(responses); cloud = CloudAccountClient(opener=opener)
        session = TelegramAdminLogin(cloud, sleep=clock.sleep, clock=clock.clock, wall_time=clock.wall)
        return session, cloud, opener

    def test_admin_purpose_pkce_authority_is_checked_without_customer_session(self):
        approved = {"status": "approved", "token": TOKEN, "admin": {"id": ADMIN_ID, "username": "operator", "role": "superadmin"}}
        catalog = {"subscriptions": [], "creates_payment": False, "vpn_enabled_on_completion": False}
        session, cloud, opener = self.login([started(purpose="admin"), approved, catalog])
        public = []
        result = session.login(notify=public.append)
        self.assertEqual(json.loads(opener.requests[0].data)["purpose"], "admin")
        self.assertEqual(json.loads(opener.requests[0].data)["device_name"], "TeaVPN Router Operator")
        self.assertEqual(result["admin_id"], ADMIN_ID)
        self.assertEqual(cloud.admin_token, TOKEN)
        self.assertIsNone(cloud.token)
        session.close()
        self.assertIsNone(cloud.admin_token)
        self.assertFalse(any("/mobile/v1/account" in row.full_url or row.method == "DELETE" for row in opener.requests))
        self.assertNotIn(TOKEN, json.dumps(public) + json.dumps(result))

    def test_customer_token_or_support_admin_cannot_be_used_as_operator(self):
        for reply in ({"status": "approved", "token": TOKEN, "user": {"id": USER}},
                      {"status": "approved", "token": TOKEN, "admin": {"id": ADMIN_ID, "role": "support"}}):
            session, cloud, opener = self.login([started(purpose="admin"), reply])
            with self.subTest(reply=reply), self.assertRaisesRegex(StationError, "OWNER_ADMIN_REQUIRED"):
                session.login()
            self.assertEqual(len(opener.requests), 2)
            self.assertIsNone(cloud.admin_token)

    def test_admin_start_rejects_customer_purpose_before_opening_browser(self):
        session, cloud, opener = self.login([started()]); public = []
        with self.assertRaisesRegex(StationError, "TELEGRAM_START_RESPONSE_INVALID"):
            session.login(notify=public.append)
        self.assertFalse(public)
        self.assertIsNone(cloud.admin_token)


if __name__ == "__main__":
    unittest.main()
