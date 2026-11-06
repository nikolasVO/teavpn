"""Root account helper invariants; no live credentials, database or messages."""
import copy
import importlib.util
from pathlib import Path
import re
from unittest.mock import Mock

from pymongo.errors import DuplicateKeyError
import pytest

SOURCE = Path(__file__).resolve().parents[2] / "deploy/teavpn/create_router_test_user.py"
SPEC = importlib.util.spec_from_file_location("create_router_test_user_operator", SOURCE)
operator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(operator)
HASH = "$2b$12$" + "A" * 53


class Users:
    def __init__(self):
        self.documents = []
        self.indexes = []
        self.collide_once = False

    def find_one(self, query, projection=None):
        for condition in query["$or"]:
            for document in self.documents:
                if "identity_key" in condition and document.get("identity_key") == condition["identity_key"]:
                    return copy.deepcopy(document)
                if "email" in condition and re.fullmatch(condition["email"]["$regex"], document.get("email", ""), re.IGNORECASE):
                    return copy.deepcopy(document)
        return None

    def list_indexes(self):
        return [{"key": {field: 1}, "unique": True} for field in self.indexes]

    def create_index(self, field, **kwargs):
        assert kwargs["unique"] is True
        self.indexes.append(field)

    def insert_one(self, user):
        if self.collide_once:
            self.collide_once = False
            raise DuplicateKeyError("Synthetic uniqueness collision")
        self.documents.append(copy.deepcopy(user))


class Database:
    def __init__(self):
        self.users = Users()

    def __getattr__(self, name):
        raise AssertionError("Test user helper cannot access billing, grants, invitations or messages: " + name)


def payload(**changes):
    return {"email": " Nik@Tea.VPN ", "name": "Test operator", "password_hash": HASH, **changes}


def test_new_user_has_no_paid_entitlement_and_outputs_only_public_account_identifiers():
    database = Database()
    result = operator.create_user(database, payload())
    user = database.users.documents[0]
    assert result == {"created": True, "id": user["id"], "email": "nik@tea.vpn"}
    assert user["password_hash"] == HASH
    assert user["status"] == "active" and user["trust_level"] == "newcomer"
    assert user["is_router_test_account"] is True and user["created_by"] == "router_test_operator"
    assert user["balance_minor"] == user["balance"] == 0
    assert user["subscription"] == {"status": "inactive", "devices_limit": 0}
    assert set(database.users.indexes) == {"id", "identity_key", "referral_code"}
    assert HASH not in str(result)


@pytest.mark.parametrize("status", ["active", "blocked"])
def test_existing_user_password_and_status_are_never_overwritten(status):
    database = Database()
    existing = {"id": "existing", "email": "NIK@TEA.VPN", "status": status, "password_hash": "existing-digest", "balance_minor": 500}
    database.users.documents.append(copy.deepcopy(existing))
    assert operator.create_user(database, payload()) == {"created": False, "id": "existing", "email": "nik@tea.vpn"}
    assert database.users.documents == [existing]
    assert database.users.indexes == [], "An existing account path must have no writes"


@pytest.mark.parametrize("password_hash", ["plaintext-password", "$2b$04$" + "A" * 53, "$2b$31$" + "A" * 53,
                                            "$2b$12$" + "A" * 52, "$2b$12$" + "!" * 53])
def test_plaintext_and_invalid_or_unbounded_hash_shapes_are_rejected_before_database_access(password_hash):
    database = Database()
    with pytest.raises(ValueError, match="bcrypt digest"):
        operator.create_user(database, payload(password_hash=password_hash))
    assert not database.users.documents and not database.users.indexes


def test_unknown_or_plaintext_payload_fields_are_rejected_without_echoing_input():
    database = Database()
    private_input = payload(password="plaintext-must-not-be-accepted")
    with pytest.raises(ValueError) as error:
        operator.create_user(database, private_input)
    assert "plaintext-must-not-be-accepted" not in str(error.value)
    assert not database.users.documents


def test_uuid_or_referral_collision_retries_instead_of_overwriting_an_account():
    database = Database()
    database.users.collide_once = True
    result = operator.create_user(database, payload())
    assert result["created"] is True and len(database.users.documents) == 1
    assert len(database.users.documents[0]["referral_code"]) == 16


def test_invalid_email_or_control_characters_in_name_cannot_create_a_user():
    database = Database()
    for invalid in (payload(email="not-an-address"), payload(name="Name\nInjected")):
        with pytest.raises(ValueError):
            operator.create_user(database, invalid)
    assert not database.users.documents


def test_non_root_operator_exits_before_reading_stdin_or_opening_database(monkeypatch):
    monkeypatch.setattr(operator.os, "geteuid", lambda: 1000)
    forbidden = Mock(side_effect=AssertionError("No database access allowed"))
    monkeypatch.setattr(operator, "MongoClient", forbidden)
    with pytest.raises(SystemExit):
        operator.main()
    forbidden.assert_not_called()
