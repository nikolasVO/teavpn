"""Both verified customer identities keep the same existing router/profile."""
import copy

import pytest
from fastapi import HTTPException

import telegram_bot
from services import router_provisioning as provisioning
from test_router_existing_account import USER, OTHER_USER, TG, PROFILE, populate
from test_router_provisioning import database

ALIAS_TG = "6359559278"
ALIAS_ID = "62345678-1234-4234-8234-123456789abc"


def linked(db):
    populate(db)
    db.users.documents.append({"id": ALIAS_ID, "telegram_id": ALIAS_TG,
        "identity_key": "telegram:" + ALIAS_TG, "status": "active", "canonical_user_id": USER})


@pytest.mark.asyncio
async def test_operator_lookup_resolves_both_ids_without_transferring_resources(database):
    linked(database)
    before = copy.deepcopy(database.xray_clients.documents)
    for telegram_id in (TG, ALIAS_TG):
        user = await provisioning.resolve_existing_customer(database, telegram_id, expected_user_id=USER)
        assert user["id"] == USER
    assert database.xray_clients.documents == before
    for wrong_owner in (ALIAS_ID, OTHER_USER):
        with pytest.raises(HTTPException) as error:
            await provisioning.resolve_existing_customer(database, ALIAS_TG, expected_user_id=wrong_owner)
        assert error.value.status_code == 409


@pytest.mark.asyncio
async def test_bot_both_identities_use_existing_profile_without_sending_messages(database, monkeypatch):
    linked(database)
    sent = []
    async def capture(*args, **kwargs):
        sent.append((args, kwargs))
    monkeypatch.setattr(telegram_bot, "send_message", capture)
    for telegram_id in (TG, ALIAS_TG):
        await telegram_bot.handle_xray_new(123, telegram_id, "Test", database)
        await telegram_bot.handle_xray_status(123, telegram_id, database)
    assert sent[0] == sent[2]
    assert sent[1] == sent[3]
    assert "private-existing-subscription-token" in sent[0][0][1]
    assert len(database.xray_clients.documents) == 1
    assert database.xray_clients.documents[0]["id"] == PROFILE


@pytest.mark.asyncio
async def test_disabled_shared_owner_denies_alias_router_and_bot_access(database, monkeypatch):
    linked(database)
    database.users.documents[0]["status"] = "disabled"
    async def forbidden_send(*args, **kwargs):
        raise AssertionError("Disabled account must not send subscription credentials")
    monkeypatch.setattr(telegram_bot, "send_message", forbidden_send)
    with pytest.raises(HTTPException):
        await provisioning.resolve_existing_customer(database, ALIAS_TG)
    with pytest.raises(HTTPException):
        await telegram_bot.handle_xray_new(123, ALIAS_TG, "Test", database)
