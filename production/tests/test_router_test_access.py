"""Operator grant lifecycle checks with no database, server or VPN mutations."""
import argparse
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import uuid

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "deploy/teavpn/router_test_access.py"
SPEC = importlib.util.spec_from_file_location("router_test_access_operator", SOURCE)
operator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(operator)
NOW = datetime(2026, 11, 6, 10, tzinfo=timezone.utc)


def matches(document, query):
    for key, value in query.items():
        actual = document.get(key)
        if isinstance(value, dict):
            if "$in" in value and actual not in value["$in"]:
                return False
            if "$lte" in value and (actual is None or actual > value["$lte"]):
                return False
        elif actual != value:
            return False
    return True


class Collection:
    def __init__(self):
        self.documents = []

    def create_index(self, *args, **kwargs):
        pass

    def list_indexes(self):
        return [{"key": {field: 1}, "unique": True} for field in ("id", "uuid")]

    def find(self, query, projection=None, **kwargs):
        return [copy.deepcopy(doc) for doc in self.documents if matches(doc, query)]

    def find_one(self, query, projection=None, **kwargs):
        return next(iter(self.find(query)), None)

    def insert_one(self, document, **kwargs):
        self.documents.append(copy.deepcopy(document))

    def update_one(self, query, changes, **kwargs):
        document = next((doc for doc in self.documents if matches(doc, query)), None)
        if document is None:
            return SimpleNamespace(modified_count=0)
        before = copy.deepcopy(document)
        document.update(copy.deepcopy(changes.get("$set", {})))
        for field in changes.get("$unset", {}):
            document.pop(field, None)
        return SimpleNamespace(modified_count=int(document != before))

    def update_many(self, query, changes, **kwargs):
        for document in list(self.find(query)):
            self.update_one({"id": document["id"]}, changes)


class Database:
    def __init__(self):
        for name in ("users", "xray_clients", "router_test_grants", "router_devices"):
            setattr(self, name, Collection())

    def __getattr__(self, name):
        raise AssertionError("Operator must not access billing, accounts or unrelated collections: " + name)


@pytest.fixture
def database(monkeypatch):
    db = Database()
    db.users.documents.append({"id": "owner", "status": "active"})
    db.xray_clients.documents.append({"id": "existing-service", "uuid": str(uuid.uuid4()), "ownership": "service_bridge", "is_service": True, "status": "active"})
    monkeypatch.setattr(operator, "now_utc", lambda: NOW)

    def transaction(database, operation):
        snapshot = {key: copy.deepcopy(value.documents) for key, value in vars(database).items()}
        try:
            return operation(None)
        except Exception:
            for key, documents in snapshot.items():
                getattr(database, key).documents = documents
            raise

    monkeypatch.setattr(operator, "transaction", transaction)
    return db


def test_issue_creates_a_new_bounded_identity_and_preserves_the_existing_service(database):
    before = copy.deepcopy(database.xray_clients.documents[0])

    def ready():
        grant = database.router_test_grants.documents[0]
        identity = database.xray_clients.documents[1]
        assert grant["status"] == identity["status"] == "provisioning"
        assert identity["uuid"] != before["uuid"]
        assert "order_id" not in identity
        return 5

    result = operator.issue(database, "owner", reason="isolated_router_test", synchronize=ready)
    assert result["status"] == "active"
    assert result["ready_nodes"] == 5
    assert result["expires_at"] == (NOW + timedelta(hours=1)).isoformat()
    grant = database.router_test_grants.documents[0]
    identity = database.xray_clients.documents[1]
    assert grant["status"] == identity["status"] == "active"
    assert grant["xray_client_id"] == identity["id"]
    assert identity["router_test_grant_id"] == grant["id"]
    assert identity["ownership"] == "router_test"
    assert identity["uuid"] not in str(result) and identity["sub_token"] not in str(result)
    assert database.xray_clients.documents[0] == before


@pytest.mark.parametrize("minutes", [0, -1, 1441, "not-an-integer"])
def test_operator_cannot_issue_unbounded_or_invalid_test_duration(database, minutes):
    synchronize = Mock()
    with pytest.raises(argparse.ArgumentTypeError):
        operator.issue(database, "owner", minutes=minutes, synchronize=synchronize)
    assert not database.router_test_grants.documents
    synchronize.assert_not_called()


@pytest.mark.parametrize("status", ["blocked", "deleted"])
def test_operator_requires_an_existing_active_user(database, status):
    database.users.documents[0]["status"] = status
    synchronize = Mock()
    with pytest.raises(ValueError):
        operator.issue(database, "owner", synchronize=synchronize)
    assert not database.router_test_grants.documents
    assert len(database.xray_clients.documents) == 1
    synchronize.assert_not_called()


def test_readiness_failure_revokes_only_the_new_identity_and_retries_node_cleanup(database):
    before = copy.deepcopy(database.xray_clients.documents[0])
    synchronize = Mock(side_effect=[RuntimeError("Synthetic node unavailable"), 5])
    with pytest.raises(RuntimeError, match="failed and was revoked"):
        operator.issue(database, "owner", synchronize=synchronize)
    assert synchronize.call_count == 2
    assert database.router_test_grants.documents[0]["status"] == "failed"
    assert database.router_test_grants.documents[0]["node_cleanup_pending"] is False
    assert database.xray_clients.documents[1]["status"] == "revoked"
    assert database.xray_clients.documents[0] == before


def test_duplicate_test_grants_cannot_extend_a_users_access(database):
    operator.issue(database, "owner", synchronize=lambda: 5)
    synchronize = Mock()
    with pytest.raises(ValueError, match="already has a live"):
        operator.issue(database, "owner", synchronize=synchronize)
    assert len(database.router_test_grants.documents) == 1
    assert len(database.xray_clients.documents) == 2
    synchronize.assert_not_called()


def test_expiry_cleanup_is_durable_and_retried_after_node_failure(database, monkeypatch):
    operator.issue(database, "owner", minutes=1, synchronize=lambda: 5)
    monkeypatch.setattr(operator, "now_utc", lambda: NOW + timedelta(minutes=2))
    with pytest.raises(RuntimeError):
        operator.cleanup(database, synchronize=Mock(side_effect=RuntimeError("Synthetic network failure")))
    grant = database.router_test_grants.documents[0]
    assert grant["status"] == "expired" and grant["node_cleanup_pending"] is True
    assert "active_user_key" not in grant
    assert database.xray_clients.documents[1]["status"] == "revoked"
    synchronize = Mock(return_value=5)
    operator.cleanup(database, synchronize=synchronize)
    synchronize.assert_called_once()
    assert grant["node_cleanup_pending"] is False


def test_revoke_invalidates_paired_router_without_changing_customer_or_service_identities(database):
    before = copy.deepcopy(database.xray_clients.documents[0])
    result = operator.issue(database, "owner", synchronize=lambda: 5)
    test_client = database.xray_clients.documents[1]
    database.router_devices.documents.append({"id": "paired-router", "user_id": "owner", "xray_client_id": test_client["id"],
                                               "status": "active", "token_hash": "secret-digest", "active_client_key": test_client["id"]})
    result = operator.revoke(database, result["grant_id"], synchronize=lambda: 5)
    assert result["status"] == "revoked"
    device = database.router_devices.documents[0]
    assert device["status"] == "revoked"
    assert "token_hash" not in device and "active_client_key" not in device
    assert database.xray_clients.documents[0] == before
