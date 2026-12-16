"""Browsing/DNS history collection is removed from the codebase, not merely disabled."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

API = Path(__file__).resolve().parents[1] / "api"
REMOVED_MODULES = ("dns_monitor", "services.domain_monitor", "services.xray_log_parser",
                   "services.dns_sniffer", "services.rkn_service", "services.privacy",
                   "routes.dns", "routes.xray_domains")
HISTORY_COLLECTIONS = ("client_domains", "xray_activity", "dns_logs", "dns_queries", "rkn_blocked_domains")


def fail_access(*args, **kwargs):
    raise AssertionError("Must not access the database")


@pytest.mark.parametrize("name", REMOVED_MODULES)
def test_history_modules_are_removed(name):
    assert importlib.util.find_spec(name) is None


def test_api_source_never_reads_or_writes_history_collections():
    for path in API.rglob("*.py"):
        text = path.read_text()
        for collection in HISTORY_COLLECTIONS:
            assert "db." + collection not in text, f"{path}: {collection}"


def test_history_routes_are_not_registered():
    from fastapi import FastAPI
    from routes import api_router
    app = FastAPI()
    app.include_router(api_router)
    paths = set(app.openapi()["paths"])
    assert not any(path.startswith("/api/dns/") or path.startswith("/api/admin/xray/domains")
                   or path.startswith("/api/admin/rkn/") for path in paths)
    for removed in ("/api/admin/xray/parse-logs", "/api/admin/xray/clients/{client_id}/activity",
                    "/api/admin/xray/rkn-violations", "/api/admin/xray/activity-stats",
                    "/api/admin/risk-zones", "/api/admin/stats/top-sites", "/api/admin/vpn/blocked-attempts",
                    "/api/admin/vpn/logs", "/api/admin/users/{user_id}/dns", "/api/admin/users/{user_id}/stats",
                    "/api/admin/users/{user_id}/risk-analysis"):
        assert removed not in paths
    assert "/api/admin/users/{user_id}/activity" in paths
    assert "/api/admin/xray/clients/{client_id}/diagnostics" in paths


def test_scheduler_has_no_domain_or_registry_jobs(monkeypatch):
    import scheduler
    jobs = {}
    def add_job(function, **kwargs):
        assert kwargs["id"] not in jobs
        jobs[kwargs["id"]] = function
    stub = SimpleNamespace(running=False, add_job=add_job, start=lambda: None, get_jobs=lambda: [])
    monkeypatch.setattr(scheduler, "scheduler", stub)
    scheduler.start_scheduler()
    assert "collect_domains" not in jobs and "rkn_import" not in jobs
    assert not hasattr(scheduler, "collect_domains_job") and not hasattr(scheduler, "import_rkn_blocklist_job")
    assert jobs["retire_nodes"] is scheduler.retire_nodes_job
    assert {"traffic_collect", "node_health", "expire_xray_clients", "auto_renewals", "cleanup_orders"} <= jobs.keys()


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled,approved", [(False, False), (False, True), (True, False)])
async def test_unlaunched_prizes_do_not_encrypt_or_store_contact(monkeypatch, enabled, approved):
    from fastapi import HTTPException
    from services.tea_brew import league, auth
    async def settings(db):
        return {"league_enabled": enabled, "rules_approved": approved}, 1
    monkeypatch.setattr(league.game, "settings", settings)
    monkeypatch.setattr(auth, "cipher", fail_access)
    class NoDatabase:
        def __getattr__(self, name):
            fail_access()
    with pytest.raises(HTTPException) as error:
        await league.claim(NoDatabase(), "synthetic-account", "synthetic-prize",
                           SimpleNamespace(contact="synthetic@example.test"))
    assert error.value.status_code == 409


def test_node_helper_has_no_domain_action():
    import node_control
    with pytest.raises(ValueError):
        node_control.dispatch({"action": "domains"})


def test_hardening_disables_all_query_logs_and_keeps_quota_counters():
    from harden_xray import harden
    original = {"log": {"access": "/var/log/xray/access.log", "dnsLog": True},
                "stats": {}, "policy": {"levels": {"0": {"statsUserUplink": True, "statsUserDownlink": True}}}}
    result = harden(original)
    assert result["log"] == {"access": "none", "error": "none", "loglevel": "none", "dnsLog": False}
    assert result["policy"] == original["policy"] and result["stats"] == original["stats"]
    assert original["log"]["dnsLog"]  # The source configuration is not mutated.
