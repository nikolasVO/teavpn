"""Regression boundaries for public code recovered from the running release."""
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest


def test_domain_monitor_admin_endpoints_require_authentication():
    from routes.xray_domains import router
    app = FastAPI()
    app.include_router(router, prefix="/api")
    with TestClient(app) as client:
        for path in ("summary", "violations", "top", "clients", "client/testuid"):
            assert client.get("/api/admin/xray/domains/" + path).status_code == 401
        assert client.post("/api/admin/xray/domains/collect").status_code == 401


def test_scheduler_keeps_domain_collection_and_adds_retired_node_cleanup(monkeypatch):
    import scheduler
    jobs = {}
    def add_job(function, **kwargs):
        assert kwargs["id"] not in jobs
        jobs[kwargs["id"]] = function
    stub = SimpleNamespace(running=False, add_job=add_job, start=lambda: None, get_jobs=lambda: [])
    monkeypatch.setattr(scheduler, "scheduler", stub)
    scheduler.start_scheduler()
    assert jobs["collect_domains"] is scheduler.collect_domains_job
    assert jobs["retire_nodes"] is scheduler.retire_nodes_job
    assert jobs["rkn_import"] is scheduler.import_rkn_blocklist_job
    assert {"traffic_collect", "node_health", "expire_xray_clients", "auto_renewals", "cleanup_orders"} <= jobs.keys()


@pytest.mark.asyncio
async def test_parent_domain_matches_never_match_unrelated_suffix():
    from services.domain_monitor import rkn_matches
    class Domains:
        def find(self, query, projection):
            async def rows():
                for domain in query["domain"]["$in"]:
                    if domain == "example.com":
                        yield {"domain": domain}
            return rows()
    result = await rkn_matches(SimpleNamespace(rkn_blocked_domains=Domains()),
                               ["sub.example.com", "notexample.com", "example.com.unrelated"])
    assert result == {"sub.example.com": "example.com", "notexample.com": None,
                      "example.com.unrelated": None}
