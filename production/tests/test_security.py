import hashlib
import hmac
import json
from urllib.parse import urlencode
import pytest

from core.security import verify_webapp, verify_widget
from core.dependencies import create_jwt_token, verify_jwt_token
from fastapi import HTTPException

TOKEN = "12345:test-only-token"
NOW = 1_800_000_000


def signed_webapp(**changes):
    data = {"auth_date": str(NOW), "user": json.dumps({"id": 123, "first_name": "Test"})}
    data.update(changes)
    key = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    data["hash"] = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(data)


def test_webapp_accepts_valid_signed_identity():
    assert verify_webapp(signed_webapp(), TOKEN, NOW)["id"] == 123


@pytest.mark.parametrize("data", ["", "test_mode", "dev_mode", "user=123", "auth_date=1&hash=invalid"])
def test_development_and_unsigned_auth_fail_closed(data):
    assert verify_webapp(data, TOKEN, NOW) is None


def test_missing_token_tampering_expiry_future_and_duplicate_keys_are_rejected():
    assert verify_webapp(signed_webapp(), "", NOW) is None
    assert verify_webapp(signed_webapp().replace("123", "124"), TOKEN, NOW) is None
    assert verify_webapp(signed_webapp(auth_date=str(NOW - 601)), TOKEN, NOW) is None
    assert verify_webapp(signed_webapp(auth_date=str(NOW + 31)), TOKEN, NOW) is None
    assert verify_webapp(signed_webapp() + "&auth_date=1", TOKEN, NOW) is None


def test_widget_requires_valid_recent_signature():
    data = {"id": 123, "first_name": "Test", "auth_date": NOW}
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    data["hash"] = hmac.new(hashlib.sha256(TOKEN.encode()).digest(), check.encode(), hashlib.sha256).hexdigest()
    assert verify_widget(data, TOKEN, NOW)
    assert not verify_widget(data, TOKEN, NOW + 601)
    assert not verify_widget(dict(data, id=124), TOKEN, NOW)


def test_tokens_have_issuer_audience_and_tampering_is_rejected():
    token = create_jwt_token("synthetic-user")
    payload = verify_jwt_token(token)
    assert payload["sub"] == "synthetic-user" and payload["role"] == "user"
    assert payload["iss"] == "teavpn" and payload["aud"] == "teavpn-clients"
    parts = token.split(".")
    parts[1] = parts[1][:-2] + "AA"
    with pytest.raises(HTTPException):
        verify_jwt_token(".".join(parts))

@pytest.mark.asyncio
async def test_live_telegram_route_rejects_fallback_identity_without_database_write(monkeypatch):
    from routes import auth
    monkeypatch.setattr(auth, 'get_db', lambda: object())
    for data in [auth.TelegramAuthData(init_data='test_mode'), auth.TelegramAuthData(dev_client_id='12345')]:
        with pytest.raises(HTTPException) as exc:
            endpoint = next(r.endpoint for r in auth.router.routes if r.path.endswith('/telegram'))
            await endpoint(data)
        assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_mock_payment_and_unsigned_profile_download_are_closed():
    from routes.orders import pay_order
    from routes.certificates import download_certificate_file
    with pytest.raises(HTTPException) as exc:
        await pay_order('synthetic', current_user={'sub':'synthetic'})
    assert exc.value.status_code == 410
    with pytest.raises(HTTPException) as exc:
        await download_certificate_file('synthetic')
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_scheduler_admin_dependency_and_actual_await(monkeypatch):
    import server
    import inspect
    from core.dependencies import get_admin_user
    assert inspect.signature(server.scheduler_run_job_handler).parameters['admin'].default.dependency is get_admin_user
    called=[]
    async def run(key):called.append(key);return {'success':True}
    monkeypatch.setattr(server, 'run_job_now', run)
    monkeypatch.setattr(server, 'SCHEDULER_AVAILABLE', True)
    result=await server.scheduler_run_job_handler('synthetic', admin={'sub':'synthetic'})
    assert result['success'] and called == ['synthetic']
