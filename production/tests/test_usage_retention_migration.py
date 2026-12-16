"""Usage retention backfill preserves unrelated databases and uses recorded dates."""
import sys
from datetime import datetime
from pathlib import Path

import mongomock
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "deploy" / "teavpn" / "migrations"))
import backfill_usage_retention as migration


@pytest.fixture
def db():
    database = mongomock.MongoClient()["teavpn_test"]
    database.client_domains.insert_one({"domain": "example.test"})
    database.users.insert_one({"id": "kept"})
    database.xray_clients.insert_one({"id": "kept"})
    database.brew_events.insert_one({"_id": "old-event", "at_ms": 1_700_000_000_000})
    database.brew_events.insert_one({"_id": "undated-event"})
    database.brew_events.insert_one({"_id": "new-event", "retention_at": "already"})
    return database


def test_dry_run_changes_nothing(db):
    report = migration.run(db)
    assert report["mode"] == "dry-run"
    assert report["backfill"]["brew_events"] == {"dated": 1, "missing_source_date": 1, "updated": 0}
    assert "retention_at" not in db.brew_events.find_one({"_id": "old-event"})


def test_backfill_updates_only_rows_with_a_source_timestamp(db):
    report = migration.run(db, apply=True)
    assert db.client_domains.count_documents({}) == 1
    assert db.users.count_documents({}) == 1 and db.xray_clients.count_documents({}) == 1
    assert report["backfill"]["brew_events"] == {"dated": 1, "missing_source_date": 1, "updated": 1}
    assert db.brew_events.find_one({"_id": "old-event"})["retention_at"] == datetime(2023, 11, 14, 22, 13, 20)
    assert "retention_at" not in db.brew_events.find_one({"_id": "undated-event"})
    assert db.brew_events.find_one({"_id": "new-event"})["retention_at"] == "already"


def test_cli_requires_explicit_confirmation(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["backfill_usage_retention.py", "--apply"])
    with pytest.raises(SystemExit, match="confirm"):
        migration.main()
