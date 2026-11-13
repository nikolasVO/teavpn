"""Existing operator VPN profiles, with no live cloud or router operations."""
import io
import json
from pathlib import Path
import sys
import unittest
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from teavpn_station import StationError
from teavpn_station.provisioning import AccountPlan, CloudAccountClient, finalize_account
from test_provisioning import Opener


PROFILE = "profile-fixture-one"
DEVICE = "12345678-1234-4234-8234-123456789abc"
OTHER_DEVICE = "87654321-1234-4234-8234-123456789abc"
ADMIN_SECRET = "private-fixture-admin-password"


def manual_plan(**changes):
    fields = {"mode": "manual", "profile_name": "TeaFather", "admin_username": "owner",
              "admin_password": ADMIN_SECRET, "subscription": ""}
    fields.update(changes)
    return AccountPlan(**fields)


def profile_metadata(entries=None):
    return {"profiles": entries if entries is not None else [{"id": PROFILE, "name": "TeaFather", "status": "active",
                                                             "available": True, "expires_at": None}],
            "source": "existing_manual_profile", "creates_account": False, "creates_payment": False, "vpn_enabled": False}


class ManualCloud:
    def __init__(self, profiles=None):
        self.profiles = profiles if profiles is not None else profile_metadata()["profiles"]
        self.operations = []
        self.token = None
        self.admin_token = None
        self.devices = [{"id": DEVICE, "status": "active", "xray_client_id": PROFILE}]

    def admin_login(self, username, password):
        self.operations.append("admin-login")
        if username != "owner" or password != ADMIN_SECRET:
            raise StationError("ACCOUNT_AUTH_REJECTED")
        self.admin_token = "private-admin-token"

    def manual_profiles(self):
        self.operations.append("profiles")
        return self.profiles

    def manual_approve(self, code, client_id, plan):
        self.operations.append(("manual-approve", code, client_id, plan.profile_name, plan.operation_id))
        return {"device_id": DEVICE, "xray_client_id": client_id, "profile_name": plan.profile_name}

    def manual_devices(self, client_id, name):
        self.operations.append(("manual-devices", client_id, name))
        return self.devices


class ManualPanel:
    def __init__(self, paired=False, *, pending=False, status="active", label="Профиль TeaFather", device=DEVICE):
        self.operations = []
        self.paired = paired
        self.pending = pending
        self.status, self.label, self.device = status, label, device

    def login(self, password):
        self.operations.append("local-login")

    def request(self, method, path, body=None):
        self.operations.append((method, path, body))
        if path == "vpn":
            pairing = {"paired": self.paired}
            if self.paired:
                pairing["deviceId"] = self.device
            if self.pending:
                pairing["userCode"] = "ABCD-1234"
            return {"enabled": body.get("enabled", False), "pairing": pairing}
        if path == "pair":
            return {"userCode": "ABCD-1234"}

    def state(self):
        return {"enabled": False, "pairing": {"paired": True, "deviceId": self.device},
                "subscription": {"status": self.status, "label": self.label}}

    def logout(self):
        self.operations.append("local-logout")


class ManualProvisioningTests(unittest.TestCase):
    def test_plan_needs_no_customer_credentials_and_preview_contains_no_account_or_subscription(self):
        plan = manual_plan()
        self.assertIs(plan.validate(), plan)
        preview = plan.preview()
        self.assertEqual(preview["profile_name"], "TeaFather")
        self.assertNotIn("email", preview)
        self.assertNotIn("subscription", preview)
        self.assertFalse(preview["creates_account"])
        self.assertFalse(preview["creates_payment"])
        self.assertNotIn(ADMIN_SECRET, repr(plan))
        self.assertNotIn(ADMIN_SECRET, json.dumps(preview))
        for changes in ({"email": "customer@example.org"}, {"password": "customer-password"},
                        {"admin_password": ""}, {"profile_name": "TeaFather\n"}, {"client_id": "../escape"}):
            with self.subTest(changes=changes), self.assertRaises(StationError):
                manual_plan(**changes).validate()

    def test_only_owner_admin_role_can_retrieve_profile_metadata(self):
        opener = Opener([{"token": "t" * 64, "admin": {"role": "support"}}])
        cloud = CloudAccountClient(opener=opener)
        with self.assertRaisesRegex(StationError, "OWNER_ADMIN_REQUIRED"):
            cloud.admin_login("support", ADMIN_SECRET)
        self.assertIsNone(cloud.admin_token)
        with self.assertRaisesRegex(StationError, "OWNER_ADMIN_REQUIRED"):
            cloud.manual_profiles()
        self.assertEqual(len(opener.requests), 1)

    def test_cloud_metadata_discards_configuration_and_token_fields(self):
        entry = dict(profile_metadata()["profiles"][0], uuid="private-profile-uuid", sub_token="private-sub-token",
                     config="private-vless-config")
        opener = Opener([{"token": "t" * 64, "admin": {"role": "superadmin"}}, profile_metadata([entry])])
        cloud = CloudAccountClient(opener=opener)
        cloud.admin_login("owner", ADMIN_SECRET)
        profiles = cloud.manual_profiles()
        self.assertEqual(set(profiles[0]), {"id", "name", "status", "available", "expires_at"})
        self.assertNotIn("private-", json.dumps(profiles))
        self.assertEqual(opener.requests[-1].get_header("Authorization"), "Bearer " + "t" * 64)

    def test_manual_client_never_calls_arbitrary_paths_or_places_credentials_in_query(self):
        response = {"status": "approved", "device_id": DEVICE, "xray_client_id": PROFILE, "profile_name": "TeaFather",
                    "source": "existing_manual_profile", "vpn_enabled": False}
        opener = Opener([{"token": "t" * 64, "admin": {"role": "superadmin"}}, response])
        cloud = CloudAccountClient(opener=opener)
        cloud.admin_login("owner", ADMIN_SECRET)
        plan = manual_plan()
        approved = cloud.manual_approve("ABCD-1234", PROFILE, plan)
        self.assertEqual(approved["device_id"], DEVICE)
        request = opener.requests[-1]
        self.assertEqual(request.full_url, "https://vpntea.store/api/admin/routers/provisioning/manual-approve")
        body = json.loads(request.data)
        self.assertEqual(body["idempotency_key"], plan.operation_id)
        self.assertEqual(body["profile_name"], "TeaFather")
        self.assertNotIn(ADMIN_SECRET, json.dumps(body))
        with self.assertRaisesRegex(StationError, "ACCOUNT_ENDPOINT_FORBIDDEN"):
            cloud.request("GET", "/admin/routers/provisioning/manual-profiles/../../config")
        self.assertEqual(len(opener.requests), 2)

    def test_http_auth_failure_does_not_echo_admin_password_or_body(self):
        opener = Opener([urllib.error.HTTPError("https://vpntea.store/api/auth/admin/login", 401,
                                               ADMIN_SECRET, {}, io.BytesIO(ADMIN_SECRET.encode()))])
        with self.assertRaises(StationError) as raised:
            CloudAccountClient(opener=opener).admin_login("owner", ADMIN_SECRET)
        self.assertEqual(str(raised.exception), "ACCOUNT_AUTH_REJECTED")
        self.assertNotIn(ADMIN_SECRET, str(raised.exception))

    def test_manual_profile_binds_without_creating_or_logging_in_a_customer(self):
        cloud, panel = ManualCloud(), ManualPanel()
        remembered = []
        result = finalize_account(manual_plan(), "private-local-panel", cloud=cloud, panel=panel,
                                  remember_profile=remembered.append)
        self.assertEqual(cloud.operations[:2], ["admin-login", "profiles"])
        self.assertEqual(remembered, [{"profile_id": PROFILE, "profile_name": "TeaFather"}])
        self.assertEqual(result["profile_name"], "TeaFather")
        self.assertEqual(result["profile_id"], PROFILE)
        self.assertEqual(result["subscription"]["label"], "Профиль TeaFather")
        self.assertNotIn("email", result)
        self.assertNotIn("MAX", json.dumps(result))
        self.assertTrue(result["paired"])
        self.assertTrue(result["vpn_enabled"])
        self.assertNotIn(ADMIN_SECRET, json.dumps(result))
        self.assertIsNone(cloud.admin_token)
        self.assertEqual(panel.operations[-1], "local-logout")
        self.assertEqual(panel.operations[1], ("POST", "vpn", {"enabled": False, "allowDirect": False}))

    def test_profile_name_is_exact_and_a_different_profile_is_never_substituted(self):
        cloud = ManualCloud([dict(profile_metadata()["profiles"][0], name="teafather")])
        panel = ManualPanel()
        with self.assertRaisesRegex(StationError, "MANUAL_PROFILE_NOT_FOUND"):
            finalize_account(manual_plan(), "panel", cloud=cloud, panel=panel)
        self.assertFalse(any(isinstance(operation, tuple) for operation in cloud.operations))
        self.assertFalse(any(isinstance(operation, tuple) and operation[1] == "pair" for operation in panel.operations))

    def test_duplicate_exact_names_require_operator_choice_and_reject_outside_selection(self):
        profiles = [profile_metadata()["profiles"][0], dict(profile_metadata()["profiles"][0], id="second-profile")]
        for chooser, code in ((None, "MANUAL_PROFILE_SELECTION_REQUIRED"), (lambda _: "outside-profile", "MANUAL_PROFILE_SELECTION_INVALID")):
            with self.subTest(code=code), self.assertRaisesRegex(StationError, code):
                finalize_account(manual_plan(), "panel", cloud=ManualCloud(profiles), panel=ManualPanel(), choose_client=chooser)
        result = finalize_account(manual_plan(), "panel", cloud=ManualCloud(profiles), panel=ManualPanel(), choose_client=lambda _: "second-profile")
        self.assertEqual(result["profile_id"], "second-profile")

    def test_stored_profile_id_prevents_later_switch_to_a_different_same_name_profile(self):
        with self.assertRaisesRegex(StationError, "MANUAL_PROFILE_NOT_FOUND"):
            finalize_account(manual_plan(client_id="other-profile"), "panel", cloud=ManualCloud(), panel=ManualPanel())

    def test_invalid_admin_fails_before_metadata_or_device_approval(self):
        cloud, panel = ManualCloud(), ManualPanel()
        with self.assertRaisesRegex(StationError, "ACCOUNT_AUTH_REJECTED"):
            finalize_account(manual_plan(admin_password="wrong-password"), "panel", cloud=cloud, panel=panel)
        self.assertEqual(cloud.operations, ["admin-login"])
        self.assertIsNone(cloud.admin_token)

    def test_inactive_or_busy_profile_is_not_silently_reassigned(self):
        for changes, error in (({"status": "inactive"}, "MANUAL_PROFILE_INACTIVE"), ({"available": False}, "MANUAL_PROFILE_IN_USE")):
            cloud = ManualCloud([dict(profile_metadata()["profiles"][0], **changes)])
            with self.subTest(error=error), self.assertRaisesRegex(StationError, error):
                finalize_account(manual_plan(), "panel", cloud=cloud, panel=ManualPanel())
            self.assertFalse(any(isinstance(operation, tuple) and operation[0] == "manual-approve" for operation in cloud.operations))

    def test_resume_checks_exact_profile_and_local_device_without_new_approval(self):
        cloud, panel = ManualCloud(), ManualPanel(paired=True)
        cloud.profiles[0]["available"] = False
        result = finalize_account(manual_plan(client_id=PROFILE), "panel", cloud=cloud, panel=panel)
        self.assertTrue(result["paired"])
        self.assertIn(("manual-devices", PROFILE, "TeaFather"), cloud.operations)
        self.assertFalse(any(isinstance(operation, tuple) and operation[0] == "manual-approve" for operation in cloud.operations))
        for mismatched in ([{"id": OTHER_DEVICE, "status": "active", "xray_client_id": PROFILE}],
                           [{"id": DEVICE, "status": "active", "xray_client_id": "other-profile"}]):
            cloud = ManualCloud(); cloud.devices = mismatched
            with self.subTest(mismatched=mismatched), self.assertRaisesRegex(StationError, "ROUTER_BINDING_OWNER_MISMATCH"):
                finalize_account(manual_plan(client_id=PROFILE), "panel", cloud=cloud, panel=ManualPanel(paired=True))

    def test_lost_approval_ack_reuses_pending_code_and_operation_instead_of_restarting_pairing(self):
        cloud, panel = ManualCloud(), ManualPanel(pending=True)
        cloud.profiles[0]["available"] = False
        plan = manual_plan(client_id=PROFILE)
        finalize_account(plan, "panel", cloud=cloud, panel=panel)
        self.assertIn(("manual-approve", "ABCD-1234", PROFILE, "TeaFather", plan.operation_id), cloud.operations)
        self.assertFalse(any(isinstance(operation, tuple) and operation[1] == "pair" for operation in panel.operations))

    def test_confirmation_requires_actual_manual_label_and_active_subscription(self):
        for status, label, expected in (("unknown", "Профиль TeaFather", "ACCOUNT_PAIRING_PENDING"),
                                        (None, "Профиль TeaFather", "ACCOUNT_SUBSCRIPTION_STATUS_INVALID"),
                                        ("annual", "MAX 12 мес.", "MANUAL_PROFILE_SUBSCRIPTION_MISMATCH"),
                                        ("active", "Профиль Another", "MANUAL_PROFILE_SUBSCRIPTION_MISMATCH")):
            with self.subTest(status=status, label=label), self.assertRaisesRegex(StationError, expected):
                finalize_account(manual_plan(), "panel", cloud=ManualCloud(), panel=ManualPanel(status=status, label=label), attempts=1)

    def test_confirmed_pairing_to_an_unexpected_device_is_rejected(self):
        with self.assertRaisesRegex(StationError, "ROUTER_BINDING_OWNER_MISMATCH"):
            finalize_account(manual_plan(), "panel", cloud=ManualCloud(), panel=ManualPanel(device=OTHER_DEVICE))


if __name__ == "__main__":
    unittest.main()
