"""DNS history is disabled before any database, filesystem or risk analysis access."""
import pytest
from fastapi import BackgroundTasks

from services.privacy import dns_history_enabled
from routes import dns
import dns_monitor
from services import domain_monitor, xray_log_parser


def fail_access(*args, **kwargs):
    raise AssertionError("Disabled history must not access browsing data or the database")


@pytest.mark.parametrize("legacy", ["false", "true"])
def test_reverse_lookup_never_discloses_customer_destinations(monkeypatch, legacy):
    import socket
    import urllib.request
    monkeypatch.setenv("TEAVPN_LEGACY_DNS_HISTORY_ENABLED", legacy)
    monkeypatch.setattr(socket, "gethostbyaddr", fail_access)
    monkeypatch.setattr(urllib.request, "urlopen", fail_access)
    assert xray_log_parser.reverse_dns("192.0.2.1") == "192.0.2.1"


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled,approved", [(False, False), (False, True), (True, False)])
async def test_unlaunched_prizes_do_not_encrypt_or_store_contact(monkeypatch, enabled, approved):
    from types import SimpleNamespace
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


@pytest.mark.parametrize("value", [None, "", "false", "1", "yes", "invalid"])
def test_dns_history_defaults_to_disabled(monkeypatch, value):
    monkeypatch.delenv("TEAVPN_LEGACY_DNS_HISTORY_ENABLED", raising=False)
    if value is not None:
        monkeypatch.setenv("TEAVPN_LEGACY_DNS_HISTORY_ENABLED", value)
    assert not dns_history_enabled()


@pytest.mark.asyncio
async def test_single_and_batch_ingestion_do_not_store_history(monkeypatch):
    monkeypatch.delenv("TEAVPN_LEGACY_DNS_HISTORY_ENABLED", raising=False)
    monkeypatch.setattr(dns, "get_db", fail_access)
    monkeypatch.setattr(dns, "check_domain_rkn", fail_access)
    tasks = BackgroundTasks()
    entry = dns.DNSLogEntry(domain="example.test", user_id="synthetic")
    single = await dns.log_dns_query(entry, tasks, node_hook={})
    batch = await dns.log_dns_batch(dns.DNSLogBatch(entries=[entry]), tasks, node_hook={})
    assert single["success"] and not single["stored"] and single["log_id"] is None
    assert batch["success"] and not batch["stored"] and batch["processed"] == 0
    assert tasks.tasks == []


@pytest.mark.asyncio
async def test_legacy_monitor_exits_before_reading_files_or_mongo(monkeypatch):
    monkeypatch.delenv("TEAVPN_LEGACY_DNS_HISTORY_ENABLED", raising=False)
    monkeypatch.setattr(dns_monitor, "AsyncIOMotorClient", fail_access)
    monkeypatch.setattr(dns_monitor, "get_vpn_client_mapping", fail_access)
    await dns_monitor.process_dns_logs()


@pytest.mark.asyncio
async def test_xray_collectors_do_not_read_history_or_contact_external_resolvers(monkeypatch):
    monkeypatch.delenv("TEAVPN_LEGACY_DNS_HISTORY_ENABLED", raising=False)
    monkeypatch.setattr(xray_log_parser, "open", fail_access, raising=False)
    monkeypatch.setattr(xray_log_parser.socket, "gethostbyaddr", fail_access)
    class NoDatabase:
        def __getattr__(self, name):
            return fail_access()
    db = NoDatabase()
    assert (await domain_monitor.collect_domains(db))["disabled"]
    assert await domain_monitor.recheck_client_domains(db) == 0
    assert (await xray_log_parser.parse_and_store(db))["disabled"]
    assert xray_log_parser.reverse_dns("192.0.2.1") == "192.0.2.1"


@pytest.mark.asyncio
async def test_history_views_and_risk_profiles_are_unavailable_even_for_old_records(monkeypatch):
    import httpx
    from fastapi import FastAPI, HTTPException
    from routes import admin, xray, xray_domains
    monkeypatch.delenv("TEAVPN_LEGACY_DNS_HISTORY_ENABLED", raising=False)
    for module in (dns, admin, xray, xray_domains):
        monkeypatch.setattr(module, "get_db", fail_access)
    await dns.update_user_risk_zone("synthetic")
    for operation in (lambda: dns.calculate_user_risk_zone("synthetic"),
                      lambda: dns.get_user_dns_stats("synthetic", admin={}),
                      lambda: dns.get_top_blocked_domains(admin={}),
                      lambda: admin.admin_get_user_risk_analysis("synthetic", admin={}),
                      lambda: admin.admin_get_user_dns_logs("synthetic", admin={}),
                      lambda: admin.admin_get_user_stats("synthetic", admin={}),
                      lambda: admin.admin_get_blocked_attempts(admin={}),
                      lambda: admin.admin_get_vpn_logs(admin={}),
                      lambda: dns.check_domain("example.test", admin={}),
                      lambda: xray.parse_xray_logs(admin={}),
                      lambda: xray.get_client_activity("synthetic", admin={}),
                      lambda: xray.get_all_rkn_violations(admin={}),
                      lambda: xray.get_activity_stats(admin={})):
        with pytest.raises(HTTPException) as error:
            await operation()
        assert error.value.status_code == 410
        assert error.value.headers["Cache-Control"] == "no-store"
    app = FastAPI()
    app.include_router(xray_domains.router)
    app.dependency_overrides[xray_domains.get_admin_user] = lambda: {}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for path in ("/clients", "/client/synthetic"):
            response = await client.get("/admin/xray/domains" + path)
            assert response.status_code == 410


def test_node_privacy_does_not_read_existing_access_log(monkeypatch):
    import node_control
    monkeypatch.delenv("TEAVPN_LEGACY_DNS_HISTORY_ENABLED", raising=False)
    class NoLog:
        def stat(self):
            fail_access()
    monkeypatch.setattr(node_control, "ACCESS_LOG", NoLog())
    assert node_control.dispatch({"action": "domains"}) == {"pairs": [], "lines": 0, "disabled": True}


def test_hardening_disables_all_query_logs_and_keeps_quota_counters():
    from harden_xray import harden
    original = {"log": {"access": "/var/log/xray/access.log", "dnsLog": True},
                "stats": {}, "policy": {"levels": {"0": {"statsUserUplink": True, "statsUserDownlink": True}}}}
    result = harden(original)
    assert result["log"] == {"access": "none", "error": "none", "loglevel": "none", "dnsLog": False}
    assert result["policy"] == original["policy"] and result["stats"] == original["stats"]
    assert original["log"]["dnsLog"]  # The source configuration is not mutated.
