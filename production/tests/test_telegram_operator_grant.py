"""Admin-only operator assignment; customer/investor records are immutable."""
import copy
import importlib.util
import json
from pathlib import Path
import stat
from unittest.mock import Mock
import uuid

import pytest
from pymongo.errors import DuplicateKeyError

from test_telegram_admin_operator import Collection

SOURCE = Path(__file__).resolve().parents[2] / "deploy/teavpn/grant_telegram_operator.py"
SPEC = importlib.util.spec_from_file_location("telegram_operator_grant", SOURCE)
operator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(operator)
TG, INVESTOR = "406251080", "316629757"
REASON = "Owner requested operator login for preparation of investor router"
INVESTOR_ADMIN = {"id": "dc59d991-9843-4999-9bd1-a845cb082f36", "telegram_id": INVESTOR,
                  "role": "superadmin", "status": "active", "password_hash": "private-existing-investor-hash"}


class AdminOnlyDatabase:
    def __init__(self):
        self.admins, self.router_fleet_audit = Collection(), Collection()
        self.admins.documents.append(copy.deepcopy(INVESTOR_ADMIN))

    def __getattr__(self, name):
        raise AssertionError("Admin-only grant must not access customer collection: " + name)


@pytest.fixture
def database(monkeypatch):
    db = AdminOnlyDatabase()
    def transaction(database, operation):
        before = {name: copy.deepcopy(value.documents) for name, value in vars(database).items()}
        try:
            return operation(None)
        except BaseException:
            for name, documents in before.items():
                getattr(database, name).documents = documents
            raise
    monkeypatch.setattr(operator, "transaction", transaction)
    return db


def grant(db, **changes):
    return operator.grant(db, TG, REASON, role="superadmin", **changes)


def test_new_actor_admin_only_preserves_investor_and_requires_normal_telegram_consent(database):
    result = grant(database)
    assert len(database.admins.documents) == 2
    assert database.admins.documents[0] == INVESTOR_ADMIN
    admin = database.admins.documents[1]
    assert str(uuid.UUID(admin["id"])) == admin["id"]
    assert admin["telegram_id"] == TG and admin["identity_key"] == "telegram:" + TG
    assert admin["role"] == "superadmin" and admin["status"] == "active"
    assert admin["auth_methods"] == ["telegram"]
    assert not any(key in admin for key in ("password", "password_hash", "email", "user_id", "subscription", "token"))
    assert result["created"] is True and result["promoted"] is False
    assert result["customer_created"] is result["vpn_grant_created"] is result["creates_payment"] is False
    assert result["telegram_consent_required"] is True
    audit = database.router_fleet_audit.documents[0]
    assert audit["actor_id"] == "root" and audit["actor_type"] == "root_operator"
    assert audit["details"]["telegram_id"] == TG and audit["details"]["reason"] == REASON
    assert audit["details"]["admin_id"] == result["admin_id"]
    assert "private-existing" not in json.dumps(result) + json.dumps(audit)


def test_repeated_matching_active_admin_is_byte_preserving_and_has_no_duplicate_audit(database):
    first = grant(database)
    before = copy.deepcopy(vars(database))
    second = operator.grant(database, TG, "Repeated explicit owner request", role="superadmin")
    assert second["admin_id"] == first["admin_id"] and second["created"] is second["promoted"] is False
    assert all(vars(database)[name].documents == col.documents for name, col in before.items())


def existing(db, **changes):
    record = {"id": str(uuid.uuid4()), "telegram_id": TG, "status": "active", "role": "support",
              "username": "known-owner-login", "password_hash": "private-known-password-hash",
              "email": "known@example.test", "identity_key": "email:known@example.test",
              "auth_methods": ["password", "telegram"], "historical_field": {"keep": True}}
    record.update(changes)
    db.admins.documents.append(copy.deepcopy(record))
    return record


def test_existing_superadmin_credentials_and_metadata_are_not_changed(database):
    admin = existing(database, role="superadmin")
    result = grant(database, expected_admin_id=admin["id"])
    assert database.admins.documents[1] == admin
    assert result["admin_id"] == admin["id"] and result["created"] is False
    assert not database.router_fleet_audit.documents and not database.admins.indexes
    assert admin["password_hash"] not in json.dumps(result)


def test_support_promotion_requires_both_explicit_flag_and_exact_uuid(database):
    admin = existing(database)
    for options in ({}, {"promote_existing": True}, {"expected_admin_id": admin["id"]}):
        with pytest.raises(ValueError, match="Promotion requires"):
            grant(database, **options)
    assert database.admins.documents[1] == admin and not database.router_fleet_audit.documents
    result = grant(database, promote_existing=True, expected_admin_id=admin["id"])
    after = database.admins.documents[1]
    assert {k: v for k, v in after.items() if k not in ("role", "role_updated_at")} == {k: v for k, v in admin.items() if k != "role"}
    assert after["role"] == "superadmin" and result["promoted"] is True and result["created"] is False
    assert database.admins.documents[0] == INVESTOR_ADMIN


@pytest.mark.parametrize("changes", [{"status": "suspended"}, {"status": "deleted"}, {"status": None},
    {"telegram_id": int(TG)}, {"identity_key": "telegram:" + INVESTOR},
    {"identity_key": "email:someone-else@example.test"}, {"role": "unknown"}, {"id": "legacy-admin-id"}])
def test_inactive_noncanonical_or_conflicting_admin_is_never_repaired_implicitly(database, changes):
    existing(database, **changes)
    before = copy.deepcopy(database.admins.documents)
    with pytest.raises(ValueError):
        grant(database)
    assert database.admins.documents == before
    assert not database.admins.indexes and not database.router_fleet_audit.documents


def test_ambiguous_numeric_and_string_identity_stops_before_indexes(database):
    existing(database, role="superadmin")
    existing(database, role="superadmin", telegram_id=int(TG))
    with pytest.raises(ValueError, match="Ambiguous"):
        grant(database)
    assert not database.admins.indexes and not database.router_fleet_audit.documents


def test_other_admin_username_is_not_reassigned_or_modified(database):
    database.admins.documents[0]["username"] = "telegram_" + TG
    before = copy.deepcopy(database.admins.documents)
    with pytest.raises(ValueError, match="another identity"):
        grant(database)
    assert database.admins.documents == before and not database.router_fleet_audit.documents


def test_expected_existing_uuid_never_creates_or_promotes_another_admin(database):
    with pytest.raises(ValueError, match="explicit UUID"):
        grant(database, expected_admin_id=str(uuid.uuid4()))
    admin = existing(database)
    with pytest.raises(ValueError, match="explicit UUID"):
        grant(database, expected_admin_id=str(uuid.uuid4()), promote_existing=True)
    assert database.admins.documents[1] == admin


def test_audit_insert_failure_rolls_back_new_admin_and_keeps_investor(database, monkeypatch):
    monkeypatch.setattr(database.router_fleet_audit, "insert_one", Mock(side_effect=RuntimeError("audit unavailable")))
    with pytest.raises(RuntimeError):
        grant(database)
    assert database.admins.documents == [INVESTOR_ADMIN]


@pytest.mark.parametrize("value", [True, 0, -1, "00123", "123.0", " 123", "123\n", "١٢٣", 2**52, "someone"])
def test_invalid_id_is_rejected_without_any_database_access(value):
    with pytest.raises(ValueError):
        operator.grant(Mock(side_effect=AssertionError), value, REASON, role="superadmin")


def test_explicit_supported_role_and_reason_are_required_before_database_access():
    for role, reason in (("support", REASON), ("operator", REASON), ("superadmin", ""), ("superadmin", "bad\nreason")):
        with pytest.raises(ValueError):
            operator.grant(object(), TG, reason, role=role)


def test_scoped_backup_private_and_contains_only_selected_administrator(database, monkeypatch, tmp_path):
    admin = existing(database)
    monkeypatch.setattr(operator, "BACKUPS", tmp_path / "backup")
    path = operator.backup_before(database, TG)
    data = json.loads(path.read_text())
    assert data["admins"] == [admin] and set(data) == {"telegram_id", "at", "source", "admins"}
    assert INVESTOR not in path.read_text()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


def test_duplicate_identity_race_raises_safe_error_without_customer_access(database, monkeypatch):
    monkeypatch.setattr(database.admins, "insert_one", Mock(side_effect=DuplicateKeyError("private-database-uri")))
    with pytest.raises(ValueError, match="operator review") as error:
        grant(database)
    assert "private-database" not in str(error.value)
    assert database.admins.documents == [INVESTOR_ADMIN]
