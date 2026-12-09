"""Mandatory enrollment and an actual round trip before installer handoff."""
import time
import uuid

from . import StationError


def connect(cloud, panel, asset_tag, *, sleep=time.sleep, attempts=24):
    if not cloud.admin_token:
        raise StationError("MANAGEMENT_ADMIN_REQUIRED")
    local = panel.request("GET", "fleet")
    identity = local.get("identity")
    if (not isinstance(identity, dict) or not (identity.get("mac") or identity.get("serial"))
            or local.get("independent_management") is not True or "service_console_v1" not in local.get("capabilities", [])):
        raise StationError("MANAGEMENT_RUNTIME_REQUIRED")
    prepare = cloud.request("POST", "/admin/routers/installation", {"asset_tag": asset_tag, "identity": identity}, token=cloud.admin_token)
    router_id = prepare.get("router_id")
    try:
        if not isinstance(router_id, str) or str(uuid.UUID(router_id)) != router_id:
            raise ValueError()
    except ValueError:
        raise StationError("MANAGEMENT_RESPONSE_INVALID") from None
    if not local.get("enrolled"):
        if prepare.get("already_enrolled"):
            raise StationError("MANAGEMENT_BINDING_MISMATCH")
        local = panel.request("POST", "fleet/enroll", {"enrollment_code": prepare["enrollment_code"]})
    if local.get("router_id") != router_id or not local.get("enabled"):
        raise StationError("MANAGEMENT_BINDING_MISMATCH")
    job_id = None
    for _ in range(attempts):
        info = cloud.request("GET", "/admin/routers/" + router_id, token=cloud.admin_token)
        router = info.get("router", {})
        if router.get("agent_id") == local.get("agent_id") and router.get("online"):
            if job_id is None:
                created = cloud.request("POST", "/admin/routers/jobs", {"router_ids": [router_id], "action": "diagnostics", "parameters": {}, "idempotency_key": str(uuid.uuid4())}, token=cloud.admin_token)
                jobs = created.get("jobs", [])
                if len(jobs) != 1:
                    raise StationError("MANAGEMENT_RESPONSE_INVALID")
                job_id = jobs[0]["id"]
            for job in info.get("jobs", []):
                if job.get("id") == job_id:
                    if job.get("status") == "succeeded":
                        return {"router_id": router_id, "agent_id": local["agent_id"], "diagnostics_job_id": job_id, "verified": True}
                    if job.get("status") in ("failed", "cancelled", "unknown"):
                        raise StationError("MANAGEMENT_CHECK_FAILED")
        sleep(5)
    raise StationError("MANAGEMENT_CHECK_PENDING")
