"""Privileged bootstrap invariants without live users, nodes or Telegram messages."""
import copy
import importlib.util
import json
from pathlib import Path
import stat
from types import SimpleNamespace
from unittest.mock import Mock
import uuid

from pymongo.errors import DuplicateKeyError
import pytest

SOURCE = Path(__file__).resolve().parents[2] / "deploy/teavpn/grant_telegram_admin.py"
SPEC = importlib.util.spec_from_file_location("telegram_admin_operator", SOURCE)
operator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(operator)
TG = "123456789"
REASON = "Owner explicitly authorized Telegram administrator access"
READY = {name: {"ready": True} for name in ("TW", "NL", "DE", "RU1", "RU2")}


def matches(document, query):
    for key, value in query.items():
        if key == "$or":
            if not any(matches(document, item) for item in value):
                return False
        elif isinstance(value, dict) and "$in" in value:
            if document.get(key) not in value["$in"]:
                return False
        elif document.get(key) != value:
            return False
    return True


class Cursor(list):
    def limit(self, size):
        return Cursor(self[:size])


class Collection:
    def __init__(self):
        self.documents = []
        self.indexes = []

    def find(self, query, projection=None, **kwargs):
        return Cursor(copy.deepcopy(doc) for doc in self.documents if matches(doc, query))

    def find_one(self, query, projection=None, **kwargs):
        return next(iter(self.find(query)), None)

    def list_indexes(self):
        return [{"key": {field: 1}, "unique": True} for field in self.indexes]

    def create_index(self, field, **options):
        assert options["unique"]
        self.indexes.append(field)

    def insert_one(self, document, **kwargs):
        if any(any(field in document and document[field] == old.get(field) for field in self.indexes)
               for old in self.documents):
            raise DuplicateKeyError("synthetic duplicate")
        self.documents.append(copy.deepcopy(document))

    def update_one(self, query, changes, **kwargs):
        doc = next((doc for doc in self.documents if matches(doc, query)), None)
        if doc is None:
            return SimpleNamespace(modified_count=0, matched_count=0)
        before = copy.deepcopy(doc)
        doc.update(copy.deepcopy(changes.get("$set", {})))
        for field in changes.get("$unset", {}):
            doc.pop(field, None)
        return SimpleNamespace(modified_count=int(before != doc), matched_count=1)


class Database:
    def __init__(self):
        for name in ("users", "admins", "xray_clients", "router_operator_grants", "router_fleet_audit"):
            setattr(self, name, Collection())

    def __getitem__(self, collection):
        return getattr(self, collection)

    def __getattr__(self, collection):
        raise AssertionError("Operator must not access unrelated records: " + collection)


@pytest.fixture
def database(monkeypatch):
    db = Database()
    def transaction(db, operation):
        before = {name: copy.deepcopy(value.documents) for name, value in vars(db).items()}
        try:
            return operation(None)
        except BaseException:
            for name, documents in before.items():
                getattr(db, name).documents = documents
            raise
    monkeypatch.setattr(operator, "transaction", transaction)
    return db


def issue(db, **kwargs):
    return operator.issue(db, TG, REASON, synchronize=lambda: READY, **kwargs)


def test_new_telegram_only_admin_and_explicit_lifetime_grant_without_payment(database):
    def synchronize():
        assert database.router_operator_grants.documents[0]["status"] == "provisioning"
        assert database.xray_clients.documents[0]["status"] == "provisioning"
        return READY
    result = operator.issue(database, TG, REASON, synchronize=synchronize)
    user, admin = database.users.documents[0], database.admins.documents[0]
    grant, client = database.router_operator_grants.documents[0], database.xray_clients.documents[0]
    assert result["status"] == "active" and result["role"] == "superadmin"
    assert result["created"] == {"user": True, "admin": True, "vpn_grant": True}
    assert set(result["ready_nodes"]) == set(READY) and not result["creates_payment"]
    assert user["id"] != admin["id"] and user["telegram_id"] == admin["telegram_id"] == TG
    assert user["identity_key"] == admin["identity_key"] == "telegram:" + TG
    assert "password_hash" not in user and "password_hash" not in admin
    assert user["auth_methods"] == admin["auth_methods"] == ["telegram"]
    assert user["balance_minor"] == user["balance"] == 0
    assert grant["status"] == client["status"] == "active"
    assert grant["purpose"] == "router_customer_provisioning" and grant["subscription"] == "max_forever"
    assert grant["issued_by"] == admin["id"] and grant["user_id"] == client["user_id"] == user["id"]
    assert client["ownership"] == "router_operator" and client["operator_grant_id"] == grant["id"]
    assert client["expires_at"] is None and client["traffic_limit_gb"] is None
    assert "order_id" not in client and "is_service" not in client
    uuid.UUID(client["uuid"])
    assert client["uuid"] not in json.dumps(result) and client["sub_token"] not in json.dumps(result)
    assert len(database.router_fleet_audit.documents) == 2


def test_active_repeated_invocation_is_idempotent_and_does_not_restart_nodes(database):
    first = issue(database)
    before = {name: copy.deepcopy(col.documents) for name, col in vars(database).items()}
    synchronize = Mock(side_effect=AssertionError("An active grant requires no synchronization"))
    second = operator.issue(database, TG, "Repeated owner-authorized request", synchronize=synchronize)
    assert second["grant_id"] == first["grant_id"] and second["xray_client_id"] == first["xray_client_id"]
    assert second["created"] == {"user": False, "admin": False, "vpn_grant": False}
    assert before == {name: col.documents for name, col in vars(database).items()}
    synchronize.assert_not_called()


@pytest.mark.parametrize("failure", [{}, {"TW": {"ready": False}}, {"TW": {}}, None, "bad-result"])
def test_node_readiness_failure_stays_pending_and_retry_keeps_same_identity(database, failure):
    first = operator.issue(database, TG, REASON, synchronize=lambda: failure)
    client = copy.deepcopy(database.xray_clients.documents[0])
    assert first["status"] == "provisioning" and first["retryable"]
    assert client["status"] == "provisioning"
    assert database.users.documents[0]["subscription"]["status"] == "inactive"
    second = issue(database)
    assert second["status"] == "active" and second["grant_id"] == first["grant_id"]
    assert len(database.xray_clients.documents) == 1
    assert database.xray_clients.documents[0]["uuid"] == client["uuid"]
    assert database.xray_clients.documents[0]["sub_token"] == client["sub_token"]
    assert "last_error" not in database.router_operator_grants.documents[0]


def test_node_exception_is_sanitized_and_never_claims_success(database):
    first = operator.issue(database, TG, REASON, synchronize=Mock(side_effect=RuntimeError("private controller URL and keys")))
    assert first["status"] == "provisioning"
    assert "private controller" not in json.dumps(vars(database.router_operator_grants))


def test_existing_identity_password_wallet_paid_profile_and_subscription_are_preserved(database):
    user = {"id": "existing-user", "telegram_id": TG, "identity_key": "email:existing@example.test", "status": "active",
        "password_hash": "existing-hash", "email": "existing@example.test", "balance_minor": 1234,
        "subscription": {"status": "active", "plan_name": "Previously paid"}}
    paid = {"id": "paid-client", "uuid": str(uuid.uuid4()), "sub_token": "historical-private-token",
        "user_id": user["id"], "ownership": "purchase", "order_id": "settled-order", "status": "active"}
    admin = {"id": "existing-admin", "telegram_id": TG, "status": "active", "role": "support", "password_hash": "admin-existing-hash"}
    database.users.documents.append(copy.deepcopy(user))
    database.xray_clients.documents.append(copy.deepcopy(paid))
    database.admins.documents.append(copy.deepcopy(admin))
    result = issue(database)
    assert database.users.documents == [user] and database.xray_clients.documents[0] == paid
    assert result["user_id"] == user["id"] and result["admin_id"] == admin["id"]
    assert database.admins.documents[0]["role"] == "superadmin"
    assert database.admins.documents[0]["password_hash"] == admin["password_hash"]
    assert result["created"] == {"user": False, "admin": False, "vpn_grant": True}


@pytest.mark.parametrize("collection", ["users", "admins"])
def test_ambiguous_numeric_string_identity_stops_before_all_writes(database, collection):
    database[collection].documents.extend([
        {"id": "first", "telegram_id": TG, "status": "active"},
        {"id": "second", "telegram_id": int(TG), "status": "active"}])
    before = copy.deepcopy(database[collection].documents)
    with pytest.raises(ValueError, match="Ambiguous"):
        issue(database)
    assert database[collection].documents == before
    assert all(not col.indexes for col in vars(database).values())
    assert not database.router_operator_grants.documents


@pytest.mark.parametrize("collection,status", [("users", "banned"), ("admins", "suspended")])
def test_existing_inactive_identity_cannot_be_reactivated(database, collection, status):
    database[collection].documents.append({"id": "blocked", "telegram_id": TG, "status": status})
    with pytest.raises(ValueError, match="inactive"):
        issue(database)
    assert database[collection].documents[0]["status"] == status
    assert not database.router_operator_grants.documents


@pytest.mark.parametrize("collection", ["users", "admins"])
def test_legacy_noncanonical_identity_requires_review(database, collection):
    database[collection].documents.append({"id": "legacy", "telegram_id": int(TG), "status": "active"})
    with pytest.raises(ValueError, match="operator review"):
        issue(database)
    assert not database.router_operator_grants.documents


def test_existing_admin_label_is_not_reassigned_to_new_telegram_identity(database):
    database.admins.documents.append({"id": "unrelated", "telegram_id": "987654321", "status": "active", "username": "telegram_" + TG})
    with pytest.raises(ValueError, match="another identity"):
        issue(database)
    assert not database.users.documents and not database.router_operator_grants.documents
    assert len(database.admins.documents) == 1


@pytest.mark.parametrize("invalid", [True, 0, -1, "00123", "123.0", " 123", "123\n", "١٢٣", 2 ** 52, "someone"])
def test_id_validation_cannot_be_confused_with_username_or_overflow(database, invalid):
    with pytest.raises(ValueError, match="Telegram user ID"):
        operator.issue(database, invalid, REASON)
    assert all(not col.documents and not col.indexes for col in vars(database).values())


def test_reason_is_required_before_database_access(database):
    for value in ("", "two\nlines", " short", "x" * 257):
        with pytest.raises(ValueError, match="audit reason"):
            operator.issue(database, TG, value)
    assert all(not col.documents for col in vars(database).values())


@pytest.mark.parametrize("changed", ["user", "admin", "uuid", "quota", "grant"])
def test_authorization_or_identity_changes_during_sync_cannot_activate(database, changed):
    def synchronize():
        if changed == "user":
            database.users.documents[0]["status"] = "banned"
        elif changed == "admin":
            database.admins.documents[0]["role"] = "support"
        elif changed == "uuid":
            database.xray_clients.documents[0]["uuid"] = str(uuid.uuid4())
        elif changed == "quota":
            database.xray_clients.documents[0]["traffic_limit_gb"] = 1
        else:
            database.router_operator_grants.documents[0]["status"] = "revoked"
        return READY
    with pytest.raises(ValueError):
        operator.issue(database, TG, REASON, synchronize=synchronize)
    assert database.xray_clients.documents[0]["status"] == "provisioning"
    assert database.users.documents[0]["subscription"]["status"] == "inactive"


def test_existing_revoked_grant_is_never_silently_reissued(database):
    issue(database)
    database.router_operator_grants.documents[0]["status"] = "revoked"
    with pytest.raises(ValueError, match="changed"):
        issue(database)
    assert len(database.xray_clients.documents) == 1


def test_root_private_scoped_backup_contains_no_unrelated_accounts(database, tmp_path, monkeypatch):
    issue(database)
    database.users.documents.append({"id": "unrelated", "telegram_id": "987654321", "password_hash": "unrelated-private-hash"})
    monkeypatch.setattr(operator, "BACKUPS", tmp_path / "backups")
    backup = operator.backup_before(database, TG)
    snapshot = json.loads(backup.read_text())
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    assert stat.S_IMODE(backup.parent.stat().st_mode) == 0o700
    assert len(snapshot["users"]) == len(snapshot["admins"]) == len(snapshot["xray_clients"]) == 1
    assert "unrelated-private-hash" not in backup.read_text()


def test_non_root_exits_before_args_credentials_or_database(monkeypatch):
    monkeypatch.setattr(operator.os, "geteuid", lambda: 501)
    database = Mock(side_effect=AssertionError("No access allowed"))
    monkeypatch.setattr(operator, "MongoClient", database)
    with pytest.raises(SystemExit) as stopped:
        operator.main()
    assert stopped.value.code == 2
    database.assert_not_called()


@pytest.mark.asyncio
async def test_created_profile_is_accepted_by_existing_router_and_native_policy(database):
    from services import mobile_account, router_devices
    from test_router_control import OwnerCollection
    issue(database)
    user, client = database.users.documents[0], database.xray_clients.documents[0]
    adapter = SimpleNamespace()
    for name in ("users", "router_operator_grants", "orders", "router_test_grants"):
        collection = OwnerCollection(("id",))
        if name in ("users", "router_operator_grants"):
            collection.documents = copy.deepcopy(database[name].documents)
        setattr(adapter, name, collection)
    access = await router_devices.router_access(adapter, client, user["id"])
    assert access["kind"] == "operator_customer" and access["grant"]["subscription"] == "max_forever"
    assert await mobile_account.allowed_profile(adapter, client, user["id"])
    assert not await mobile_account.allowed_profile(adapter, client, "different-owner")
    adapter.router_operator_grants.documents[0]["status"] = "revoked"
    assert not await mobile_account.allowed_profile(adapter, client, user["id"])
