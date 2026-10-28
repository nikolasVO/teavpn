"""Tests of the supplied FastAPI routes with an explicitly fake MongoDB adapter.

No real database, authentication, production website or VPN is contacted.
For real Mongo I/O use scripts/probe_backend.py --write-status on a fresh local DB.
"""
from copy import deepcopy
import importlib.util
from pathlib import Path
import sys
import types
from uuid import UUID
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows

    async def to_list(self, length):
        return deepcopy(self.rows[:length])


class FakeCollection:
    def __init__(self):
        self.rows = []

    async def insert_one(self, document):
        row = deepcopy(document)
        row["_id"] = "fake-object-id"
        self.rows.append(row)
        return types.SimpleNamespace(inserted_id=row["_id"])

    def find(self, query, projection):
        assert query == {}
        rows = deepcopy(self.rows)
        if projection.get("_id") == 0:
            for row in rows:
                row.pop("_id", None)
        return FakeCursor(rows)


class FakeDatabase:
    def __init__(self):
        self.status_checks = FakeCollection()


class FakeMongoClient:
    def __init__(self, *_args, **_kwargs):
        self.database = FakeDatabase()
        self.closed = False

    def __getitem__(self, _name):
        return self.database

    def close(self):
        self.closed = True


@pytest.fixture
def backend(monkeypatch):
    # Substitute the driver at the import boundary, even if motor is installed.
    # This fixture must NEVER connect to a developer's real database.
    motor = types.ModuleType("motor")
    async_module = types.ModuleType("motor.motor_asyncio")
    async_module.AsyncIOMotorClient = FakeMongoClient
    motor.motor_asyncio = async_module
    monkeypatch.setitem(sys.modules, "motor", motor)
    monkeypatch.setitem(sys.modules, "motor.motor_asyncio", async_module)
    monkeypatch.setenv("MONGO_URL", "mongodb://unit-test.invalid:27017")
    monkeypatch.setenv("DB_NAME", "unit_test_only")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000")
    spec = importlib.util.spec_from_file_location("tea_backend_unit_test", ROOT / "backend/server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_root_matches_original(backend):
    with TestClient(backend.app) as client:
        response = client.get("/api/")
        assert response.status_code == 200
        assert response.json() == {"message": "Hello World"}


def test_status_initially_empty(backend):
    with TestClient(backend.app) as client:
        assert client.get("/api/status").json() == []


def test_status_post_then_get(backend):
    with TestClient(backend.app) as client:
        created = client.post("/api/status", json={"client_name": "monorepo-unit-test"})
        assert created.status_code == 200
        row = created.json()
        assert UUID(row["id"])
        assert datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).tzinfo is not None
        assert row["client_name"] == "monorepo-unit-test"
        assert client.get("/api/status").json() == [row]
        assert "_id" not in row
        assert isinstance(backend.db.status_checks.rows[0]["timestamp"], str)


def test_two_posts_have_distinct_ids(backend):
    with TestClient(backend.app) as client:
        ids = [client.post("/api/status", json={"client_name": "same"}).json()["id"] for _ in range(2)]
        assert ids[0] != ids[1]
        assert len(client.get("/api/status").json()) == 2


def test_required_field_is_validated(backend):
    with TestClient(backend.app) as client:
        assert client.post("/api/status", json={}).status_code == 422
        assert client.get("/api/status").json() == []


def test_shutdown_closes_client(backend):
    with TestClient(backend.app):
        assert backend.client.closed is False
    assert backend.client.closed is True


def test_cors_local_origin(backend):
    with TestClient(backend.app) as client:
        response = client.options("/api/status", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"})
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_unimplemented_business_routes_are_not_fabricated(backend):
    with TestClient(backend.app) as client:
        for path in ("/api/auth/me", "/api/subscription", "/api/servers", "/api/vpn/config"):
            assert client.get(path).status_code == 404


def test_openapi_contains_only_imported_app_routes(backend):
    with TestClient(backend.app) as client:
        paths = client.get("/openapi.json").json()["paths"]
        assert set(paths) == {"/api/", "/api/status"}
        assert set(paths["/api/status"]) == {"get", "post"}
