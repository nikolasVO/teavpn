"""Idempotent physical inventory registration by an authenticated installer."""
from services import router_fleet as fleet
from pymongo.errors import DuplicateKeyError
from pydantic import Field, ValidationError


class InstallationInput(fleet.StrictModel):
    asset_tag: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    identity: fleet.Identity


async def prepare(db, admin, body):
    fleet.require_write(admin)
    data = InstallationInput.model_validate(body)
    identity = data.identity.model_dump(exclude_none=True)
    values = {k: v for k, v in identity.items() if k in ("serial", "mac", "model", "board_name", "firmware_version")}
    try:
        fleet.InventoryInput.model_validate({"asset_tag": data.asset_tag, **values})
    except ValidationError:
        fleet.fail(400, "Некорректная идентичность роутера")
    physical = [{k: values[k]} for k in ("serial", "mac") if values.get(k)]
    if not physical:
        fleet.fail(400, "Установщик должен подтвердить серийный номер или MAC роутера")
    async def operation(session):
        matches = await db.router_fleet.find({"$or": physical}, session=session).limit(2).to_list(2)
        if len(matches) > 1:
            fleet.fail(409, "Серийный номер и MAC относятся к разным карточкам")
        if matches:
            row = matches[0]
            fleet.check_identity(row, identity)
        else:
            import uuid
            row = {"id": str(uuid.uuid4()), "asset_tag": data.asset_tag, **values,
                   "created_at": fleet.utcnow().isoformat(), "tags": ["station-installed"]}
            await db.router_fleet.insert_one(row, session=session)
            await fleet.audit(db, admin, "installation_registered", row["id"], {"asset_tag": data.asset_tag}, session)
        return row
    try:
        row = await fleet.transaction(db, operation)
    except DuplicateKeyError:
        fleet.fail(409, "Метка или физическая идентичность уже зарегистрирована; повторите проверку карточки")
    agent = await db.router_fleet_agents.find_one({"router_id": row["id"], "kind": "router", "status": "active"})
    if agent:
        return {"router_id": row["id"], "already_enrolled": True}
    code = await fleet.issue_enrollment(db, admin, {"kind": "router", "router_id": row["id"], "name": "TeaVPN Station", "expires_in": 900})
    return {"router_id": row["id"], "already_enrolled": False, **code}
