"""Signed release authorization and offline campaign recovery, no routers."""
import asyncio
import base64
import hashlib
import json
from datetime import timedelta

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI, HTTPException

from core import dependencies
from services import router_fleet as fleet
from services import router_ota as ota
from test_router_fleet import ADMIN, NOW, SUPPORT, database, inventory, managed


@pytest.fixture
def publisher(tmp_path, monkeypatch):
    releases, keys = tmp_path / "releases", tmp_path / "keys"
    releases.mkdir()
    keys.mkdir()
    monkeypatch.setenv("TEAVPN_OTA_RELEASE_DIR", str(releases))
    monkeypatch.setenv("TEAVPN_OTA_KEY_DIR", str(keys))
    private = Ed25519PrivateKey.generate()
    fingerprint = b"fixture1"
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    (keys / "test.pub").write_bytes(b"untrusted comment: fixture public key\n" + base64.b64encode(b"Ed" + fingerprint + public) + b"\n")

    def publish(release_id="runtime-001", sequence=1, changes=None, paths=None):
        paths = paths or {"usr/lib/teavpn/state.uc": b"// fixture runtime\n"}
        manifest = {"format": 1, "kind": "teavpn-runtime", "release_id": release_id, "sequence": sequence,
            "version": "0.1.1", "board": ota.BOARD, "openwrt": ota.OPENWRT, "created_at": int(NOW.timestamp()) - 60,
            "expires_at": int((NOW + timedelta(days=90)).timestamp()), "min_updater": 1, "key_id": "test",
            "files": [{"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "mode": 420} for name, data in paths.items()],
            "total_bytes": sum(len(data) for data in paths.values())}
        manifest.update(changes or {})
        root = releases / release_id
        root.mkdir(exist_ok=True)
        for name, data in paths.items():
            target = root / "payload" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        raw = json.dumps(manifest, separators=(",", ":")).encode()
        (root / "manifest.json").write_bytes(raw)
        (root / "manifest.sig").write_bytes(b"untrusted comment: fixture signature\n" + base64.b64encode(b"Ed" + fingerprint + private.sign(raw)) + b"\n")
        return root, manifest
    return publish


async def capable(db, tag="ROUTER-OTA"):
    router, enrollment, agent = await managed(db, tag)
    await fleet.heartbeat(db, agent, {"capabilities": [ota.CAPABILITY], "identity": {"board_name": ota.BOARD}})
    agent = await fleet.authenticate_agent(db, enrollment["agent_token"])
    return router, enrollment, agent


async def campaign(db, router_ids, release_id="runtime-001", key="campaign-test"):
    return (await ota.create_campaign(db, ADMIN, {"release_id": release_id, "router_ids": router_ids,
        "channel": "pilot", "idempotency_key": key}))["campaign"]


@pytest.mark.asyncio
async def test_registration_verifies_signature_payload_and_immutable_sequence(database, publisher):
    root, _ = publisher()
    first = await ota.register_release(database, ADMIN, {"release_id": "runtime-001"})
    assert first["created"] and first["release"]["sequence"] == 1
    assert not (await ota.register_release(database, ADMIN, {"release_id": "runtime-001"}))["created"]
    publisher("runtime-002", 1)
    with pytest.raises(HTTPException) as error:
        await ota.register_release(database, ADMIN, {"release_id": "runtime-002"})
    assert error.value.status_code == 409
    root.joinpath("payload/usr/lib/teavpn/state.uc").write_bytes(b"tampered")
    with pytest.raises(HTTPException):
        await ota.register_release(database, ADMIN, {"release_id": "runtime-001"})
    publisher(changes={"version": "rewritten"})
    with pytest.raises(HTTPException):
        await ota.register_release(database, ADMIN, {"release_id": "runtime-001"})
    with pytest.raises(HTTPException) as error:
        await ota.register_release(database, SUPPORT, {"release_id": "runtime-001"})
    assert error.value.status_code == 403


@pytest.mark.parametrize("changes,paths", [
    ({"kind": "sysupgrade"}, None), ({"board": "other-board"}, None), ({"format": True}, None),
    ({"expires_at": int(NOW.timestamp()) - 1}, None), ({"created_at": int(NOW.timestamp()) + 600}, None),
    ({"total_bytes": 999}, None), ({"extra_url": "https://example.org/file"}, None),
    ({}, {"etc/teavpn/device.json": b"private identity"}),
    ({}, {"usr/lib/teavpn/ota.py": b"replace stable updater"}),
    ({}, {"usr/sbin/teavpnd": b"unpaired ELF"}),
    ({}, {"www/teavpn/nested/private.pem": b"private key"}),
])
def test_manifest_rejects_wrong_kind_expiry_private_paths_and_unbounded_fields(publisher, monkeypatch, changes, paths):
    monkeypatch.setattr(fleet, "utcnow", lambda: NOW)
    publisher(changes=changes, paths=paths)
    with pytest.raises(HTTPException):
        ota.inspect_release("runtime-001")


def test_signature_mismatch_and_symlink_rejected(publisher, monkeypatch):
    monkeypatch.setattr(fleet, "utcnow", lambda: NOW)
    root, _ = publisher()
    raw = root.joinpath("manifest.json").read_bytes()
    root.joinpath("manifest.json").write_bytes(raw.replace(b"0.1.1", b"0.1.2"))
    with pytest.raises(HTTPException):
        ota.inspect_release("runtime-001")
    root, _ = publisher()
    target = root / "payload/usr/lib/teavpn/state.uc"
    original = target.with_suffix(".original")
    target.rename(original)
    target.symlink_to(original.name)
    with pytest.raises(HTTPException):
        ota.inspect_release("runtime-001")


@pytest.mark.asyncio
async def test_offline_explicit_target_survives_until_capable_agent_reconnects(database, publisher):
    publisher()
    await ota.register_release(database, ADMIN, {"release_id": "runtime-001"})
    router = await inventory(database, "IN-DELIVERY")
    pending = await campaign(database, [router["id"]])
    assert pending["counts"]["pending"] == 1
    # Enrollment can happen later; the assignment contains no expiring job lease.
    enrollment = await fleet.issue_enrollment(database, ADMIN, {"kind": "router", "router_id": router["id"]})
    response = await fleet.enroll(database, {"kind": "router", "enrollment_code": enrollment["enrollment_code"], "identity": {"platform": "openwrt", "board_name": ota.BOARD}})
    agent = await fleet.authenticate_agent(database, response["agent_token"])
    assert (await ota.offer(database, agent))["offer"] is None
    await fleet.heartbeat(database, agent, {"capabilities": [ota.CAPABILITY]})
    offered = (await ota.offer(database, agent))["offer"]
    assert offered["campaign_id"] == pending["id"]
    decoded = json.loads(base64.b64decode(offered["manifest"]))
    assert decoded["release_id"] == "runtime-001" and "http" not in json.dumps(offered)
    assert (await campaign(database, [router["id"]]))["id"] == pending["id"]
    # No VPN device, billing order or entitlement collection exists in this DB.


@pytest.mark.asyncio
async def test_reports_are_scoped_stateful_idempotent_and_auto_pause_other_targets(database, publisher):
    publisher()
    await ota.register_release(database, ADMIN, {"release_id": "runtime-001"})
    a, _, agent_a = await capable(database, "A")
    b, _, agent_b = await capable(database, "B")
    target = await campaign(database, [a["id"], b["id"]])
    await ota.offer(database, agent_a)
    report = {"campaign_id": target["id"], "release_id": "runtime-001", "state": "rolled_back", "error_code": "HEALTH_FAILED"}
    with pytest.raises(HTTPException) as error:
        await ota.report(database, agent_b, report)
    assert error.value.status_code == 403
    await ota.report(database, agent_a, report)
    before = len(database.router_fleet_audit.documents)
    await ota.report(database, agent_a, report)
    assert len(database.router_fleet_audit.documents) == before
    assert (await ota.offer(database, agent_b))["offer"] is None
    row = (await ota.list_campaigns(database))["campaigns"][0]
    assert row["status"] == "paused" and row["pause_reason"] == "failure_threshold"
    assert row["counts"]["rolled_back"] == 1 and row["counts"]["pending"] == 1
    with pytest.raises(HTTPException):
        await ota.report(database, agent_a, {**report, "state": "downloading"})


@pytest.mark.asyncio
async def test_healthy_recovery_requires_sequence_and_prevents_repeat_installation(database, publisher):
    publisher()
    await ota.register_release(database, ADMIN, {"release_id": "runtime-001"})
    router, _, agent = await capable(database)
    target = await campaign(database, [router["id"]])
    await ota.offer(database, agent)
    body = {"campaign_id": target["id"], "release_id": "runtime-001", "state": "healthy"}
    with pytest.raises(HTTPException):
        await ota.report(database, agent, body)
    await ota.report(database, agent, {**body, "installed_sequence": 1})
    await ota.report(database, agent, {**body, "installed_sequence": 1})
    assert (await ota.offer(database, agent))["offer"] is None
    current = await database.router_fleet_agents.find_one({"id": agent["id"]})
    assert current["ota_sequence"] == 1 and current["ota_release_id"] == "runtime-001"


@pytest.mark.asyncio
@pytest.mark.parametrize("last_report,outcome", [("downloading", "healthy"), ("verified", "rolled_back")])
async def test_reconnect_reports_latest_durable_outcome_after_lost_intermediate_reports(database, publisher, last_report, outcome):
    publisher()
    await ota.register_release(database, ADMIN, {"release_id": "runtime-001"})
    router, _, agent = await capable(database)
    target = await campaign(database, [router["id"]])
    await ota.offer(database, agent)
    common = {"campaign_id": target["id"], "release_id": "runtime-001"}
    await ota.report(database, agent, {**common, "state": last_report})
    await ota.report(database, agent, {**common, "state": outcome, "installed_sequence": 1 if outcome == "healthy" else 0})
    assert database.router_ota_assignments.documents[0]["state"] == outcome


@pytest.mark.asyncio
async def test_overlapping_campaigns_cannot_assign_one_router_twice(database, publisher):
    publisher()
    await ota.register_release(database, ADMIN, {"release_id": "runtime-001"})
    router, _, _ = await capable(database)
    results = await asyncio.gather(*[campaign(database, [router["id"]], key="campaign-" + str(index)) for index in range(2)], return_exceptions=True)
    assert sum(isinstance(item, dict) for item in results) == 1
    assert sum(isinstance(item, HTTPException) and item.status_code == 409 for item in results) == 1
    assert len(database.router_ota_assignments.documents) == 1
    inventory_row = await database.router_fleet.find_one({"id": router["id"]})
    assert inventory_row["ota_generation"] == 1


@pytest.mark.asyncio
async def test_paused_unoffered_target_can_be_reassigned_but_inflight_cannot(database, publisher):
    publisher()
    publisher("runtime-002", 2)
    for release in ("runtime-001", "runtime-002"):
        await ota.register_release(database, ADMIN, {"release_id": release})
    router, _, agent = await capable(database)
    first = await campaign(database, [router["id"]])
    await ota.pause_campaign(database, ADMIN, first["id"])
    assert (await ota.offer(database, agent))["offer"] is None
    second = await campaign(database, [router["id"]], "runtime-002", "campaign-second")
    assert database.router_ota_assignments.documents[0]["state"] == "cancelled"
    await ota.offer(database, agent)
    await ota.pause_campaign(database, ADMIN, second["id"])
    with pytest.raises(HTTPException) as error:
        await campaign(database, [router["id"]], key="campaign-inflight")
    assert error.value.status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize("paused", [False, True])
async def test_expired_inflight_release_stops_offers_then_can_be_replaced_after_installer_grace(database, publisher, monkeypatch, paused):
    expiry = NOW + timedelta(seconds=60)
    root, _ = publisher(changes={"expires_at": int(expiry.timestamp())})
    await ota.register_release(database, ADMIN, {"release_id": "runtime-001"})
    router, _, agent = await capable(database)
    old = await campaign(database, [router["id"]])
    await ota.offer(database, agent)
    await ota.report(database, agent, {"campaign_id": old["id"], "release_id": "runtime-001", "state": "installing"})
    if paused:
        await ota.pause_campaign(database, ADMIN, old["id"])
    monkeypatch.setattr(fleet, "utcnow", lambda: expiry + timedelta(seconds=1))
    # Even an unavailable old artifact must not make the offer endpoint fail.
    root.joinpath("manifest.json").unlink()
    assert (await ota.offer(database, agent))["offer"] is None
    assert database.router_ota_assignments.documents[0]["state"] == "installing"
    publisher("runtime-002", 2)
    await ota.register_release(database, ADMIN, {"release_id": "runtime-002"})
    with pytest.raises(HTTPException) as error:
        await campaign(database, [router["id"]], "runtime-002", "campaign-newer")
    assert error.value.status_code == 409
    monkeypatch.setattr(fleet, "utcnow", lambda: expiry + timedelta(seconds=ota.EXPIRED_ASSIGNMENT_GRACE))
    newer = await campaign(database, [router["id"]], "runtime-002", "campaign-newer")
    stale = database.router_ota_assignments.documents[0]
    assert stale["state"] == "cancelled" and stale["error_code"] == "RELEASE_EXPIRED"
    offered = (await ota.offer(database, agent))["offer"]
    assert offered["release_id"] == "runtime-002" and offered["campaign_id"] == newer["id"]
    with pytest.raises(HTTPException) as error:
        await ota.report(database, agent, {"campaign_id": old["id"], "release_id": "runtime-001", "state": "healthy", "installed_sequence": 1})
    assert error.value.status_code == 409


@pytest.mark.asyncio
async def test_offline_paused_expired_assignment_does_not_block_new_campaign(database, publisher, monkeypatch):
    expiry = NOW + timedelta(seconds=60)
    publisher(changes={"expires_at": int(expiry.timestamp())})
    publisher("runtime-002", 2)
    for release_id in ("runtime-001", "runtime-002"):
        await ota.register_release(database, ADMIN, {"release_id": release_id})
    offline = await inventory(database, "OFFLINE-DELIVERY")
    first = await campaign(database, [offline["id"]])
    await ota.pause_campaign(database, ADMIN, first["id"])
    monkeypatch.setattr(fleet, "utcnow", lambda: expiry + timedelta(seconds=ota.EXPIRED_ASSIGNMENT_GRACE + 1))
    second = await campaign(database, [offline["id"]], "runtime-002", "campaign-offline-new")
    assert second["counts"]["pending"] == 1
    first_public = (await ota.list_campaigns(database))["campaigns"][1]
    assert first_public["id"] == first["id"] and first_public["counts"]["cancelled"] == 1
    assert database.router_ota_assignments.documents[0]["error_code"] == "RELEASE_EXPIRED"
    assert len(database.router_fleet_agents.documents) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("last_state", ["offered", "downloading", "verified", "installing", "awaiting_health", "deferred"])
async def test_expired_offer_cleanup_cancels_stale_nonterminal_assignments_once(database, publisher, monkeypatch, last_state):
    expiry = NOW + timedelta(seconds=60)
    publisher(changes={"expires_at": int(expiry.timestamp())})
    await ota.register_release(database, ADMIN, {"release_id": "runtime-001"})
    router, _, agent = await capable(database)
    first = await campaign(database, [router["id"]])
    await ota.offer(database, agent)
    if last_state != "offered":
        await ota.report(database, agent, {"campaign_id": first["id"], "release_id": "runtime-001", "state": last_state})
    monkeypatch.setattr(fleet, "utcnow", lambda: expiry + timedelta(seconds=ota.EXPIRED_ASSIGNMENT_GRACE + 1))
    assert (await ota.offer(database, agent))["offer"] is None
    before = len(database.router_fleet_audit.documents)
    assert (await ota.offer(database, agent))["offer"] is None
    assert len(database.router_fleet_audit.documents) == before
    assert database.router_ota_assignments.documents[0]["state"] == "cancelled"


@pytest.mark.asyncio
async def test_healthy_report_during_expiry_grace_remains_terminal_after_cleanup(database, publisher, monkeypatch):
    expiry = NOW + timedelta(seconds=60)
    publisher(changes={"expires_at": int(expiry.timestamp())})
    await ota.register_release(database, ADMIN, {"release_id": "runtime-001"})
    router, _, agent = await capable(database)
    first = await campaign(database, [router["id"]])
    await ota.offer(database, agent)
    common = {"campaign_id": first["id"], "release_id": "runtime-001"}
    await ota.report(database, agent, {**common, "state": "downloading"})
    monkeypatch.setattr(fleet, "utcnow", lambda: expiry + timedelta(seconds=30))
    await ota.report(database, agent, {**common, "state": "healthy", "installed_sequence": 1})
    monkeypatch.setattr(fleet, "utcnow", lambda: expiry + timedelta(seconds=ota.EXPIRED_ASSIGNMENT_GRACE + 1))
    assert (await ota.offer(database, agent))["offer"] is None
    assert database.router_ota_assignments.documents[0]["state"] == "healthy"
    current = await database.router_fleet_agents.find_one({"id": agent["id"]})
    assert current["ota_sequence"] == 1


@pytest.mark.asyncio
async def test_http_authorization_range_resume_and_artifact_tamper(database, publisher):
    from routes.router_fleet import router as routes
    root, _ = publisher()
    await ota.register_release(database, ADMIN, {"release_id": "runtime-001"})
    router, enrollment, agent = await capable(database)
    _, outsider, _ = await capable(database, "OUTSIDER")
    await campaign(database, [router["id"]])
    app = FastAPI()
    app.include_router(routes, prefix="/api")
    headers = {"Authorization": "Bearer " + enrollment["agent_token"]}
    url = "/api/router/fleet/v1/agent/ota/releases/runtime-001/files/0"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get(url)).status_code == 401
        assert (await client.get(url, headers=headers)).status_code == 403
        assert (await client.get("/api/router/fleet/v1/agent/ota/offer", headers=headers)).json()["offer"]
        full = await client.get(url, headers=headers)
        assert full.status_code == 200 and full.headers["cache-control"] == "no-store"
        chunk = await client.get(url, headers={**headers, "Range": "bytes=3-8"})
        assert chunk.status_code == 206 and chunk.content == full.content[3:9]
        assert (await client.get(url, headers={"Authorization": "Bearer " + outsider["agent_token"]})).status_code == 403
        root.joinpath("payload/usr/lib/teavpn/state.uc").write_bytes(b"changed")
        assert (await client.get(url, headers=headers)).status_code == 409


@pytest.mark.asyncio
async def test_sliding_token_renewal_does_not_revive_expired_or_revoked_keys(database, monkeypatch):
    _, enrollment, _ = await managed(database)
    monkeypatch.setattr(fleet, "utcnow", lambda: NOW + timedelta(days=179))
    active = await fleet.authenticate_agent(database, enrollment["agent_token"])
    result = await fleet.heartbeat(database, active, {"capabilities": [ota.CAPABILITY]})
    assert result["token_expires_at"] == (NOW + timedelta(days=359)).isoformat()
    monkeypatch.setattr(fleet, "utcnow", lambda: NOW + timedelta(days=181))
    assert await fleet.authenticate_agent(database, enrollment["agent_token"])
    await fleet.revoke_agent(database, ADMIN, active["id"])
    with pytest.raises(HTTPException):
        await fleet.heartbeat(database, active, {"capabilities": [ota.CAPABILITY]})
    monkeypatch.setattr(fleet, "utcnow", lambda: NOW + timedelta(days=360))
    with pytest.raises(HTTPException):
        await fleet.authenticate_agent(database, enrollment["agent_token"])
