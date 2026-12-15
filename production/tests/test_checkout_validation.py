"""Payer errors must be readable by the deployed checkout before provider calls."""
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.dependencies import get_current_user
from routes import commerce
from services import xhub_payments


@pytest.fixture
def checkout(monkeypatch):
    app = FastAPI()
    app.include_router(commerce.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: {"sub": "buyer"}
    invoice = AsyncMock(return_value={"url": "https://pay.example.org/invoice"})
    monkeypatch.setattr(xhub_payments, "invoice", invoice)
    monkeypatch.setattr(commerce, "get_db", lambda: None)
    return TestClient(app), invoice


BASE = {
    "method": "sbp", "customer_email": "buyer@mail.ru",
    "customer_phone": "+7 (900) 123-45-67", "consent_to_payment_data": True,
}


@pytest.mark.parametrize("patch,expected", [
    ({"customer_email": "buyer@domain..ru"}, "email плательщика"),
    ({"customer_email": "buyer@mail.ru."}, "email плательщика"),
    ({"customer_phone": "89001234567"}, "телефон плательщика"),
    ({"consent_to_payment_data": False}, "согласие"),
    ({"customer_email": ""}, "email и телефон"),
])
def test_invalid_payer_has_readable_detail_without_creating_invoice(checkout, patch, expected):
    client, invoice = checkout
    response = client.post("/api/commerce/orders/saved-order/invoice", json={**BASE, **patch})
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert expected in response.json()["detail"]
    invoice.assert_not_awaited()


def test_valid_payer_still_uses_normalized_phone_and_explicit_consent(checkout):
    client, invoice = checkout
    response = client.post("/api/commerce/orders/saved-order/invoice", json=BASE)
    assert response.status_code == 200
    buyer = invoice.await_args.args[3]
    assert str(buyer.customer_email) == BASE["customer_email"]
    assert buyer.customer_phone == "+79001234567"
    assert buyer.consent_to_payment_data is True
