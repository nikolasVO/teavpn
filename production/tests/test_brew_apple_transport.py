"""Apple key validation and actual JWT/form encoding using synthetic credentials."""
import urllib.error
from urllib.parse import parse_qs

import jwt
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import HTTPException

from services.tea_brew import auth


@pytest.fixture
def apple_settings(tmp_path, monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    path = tmp_path / "synthetic.p8"
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    path.chmod(0o600)
    for name, value in {"TEAM_ID": "TESTTEAM01", "KEY_ID": "TESTKEY001", "PRIVATE_KEY_FILE": str(path)}.items():
        monkeypatch.setenv("TEAVPN_APPLE_" + name, value)
    monkeypatch.setenv("TEAVPN_IDENTITY_ENCRYPTION_KEY", Fernet.generate_key().decode())
    return key, path


def test_apple_provider_requires_readable_p256_pkcs8(apple_settings, monkeypatch):
    _, path = apple_settings
    assert auth.apple_configured()
    original = path.read_bytes()
    for invalid in (b"\0" * 257, b"", b"not a key", original * 100):
        path.write_bytes(invalid)
        assert not auth.apple_configured()
    for wrong_key in (ec.generate_private_key(ec.SECP384R1()), rsa.generate_private_key(public_exponent=65537, key_size=2048)):
        path.write_bytes(wrong_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                serialization.NoEncryption()))
        assert not auth.apple_configured()
    path.write_bytes(original)
    monkeypatch.setenv("TEAVPN_IDENTITY_ENCRYPTION_KEY", "invalid")
    assert not auth.apple_configured()
    monkeypatch.setenv("TEAVPN_IDENTITY_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("TEAVPN_APPLE_TEAM_ID", "invalid")
    assert not auth.apple_configured()
    path.unlink()
    assert not auth.apple_configured()


def test_client_secret_is_es256_bound_to_native_client_and_five_minutes(apple_settings):
    key, _ = apple_settings
    secret = auth.apple_client_secret()
    assert jwt.get_unverified_header(secret)["kid"] == "TESTKEY001"
    claims = jwt.decode(secret, key.public_key(), algorithms=["ES256"], audience="https://appleid.apple.com", issuer="TESTTEAM01")
    assert claims["sub"] == "app.teavpn.ios" and claims["exp"] - claims["iat"] == 300


class Response:
    status = 200
    def __init__(self, value): self.raw = value
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self, length): return self.raw[:length]


def test_exchange_uses_fixed_tls_endpoint_and_never_redirects_credentials(apple_settings, monkeypatch):
    key, _ = apple_settings
    def open_request(self, request, timeout):
        assert request.full_url == "https://appleid.apple.com/auth/token" and request.method == "POST"
        assert timeout == 10 and any(isinstance(h, auth.AppleNoRedirect) for h in self.handlers)
        assert not any(isinstance(h, auth.urllib.request.ProxyHandler) and h.proxies for h in self.handlers)
        fields = parse_qs(request.data.decode())
        assert fields["code"] == ["synthetic-authorization-code"] and fields["client_id"] == [auth.APPLE_CLIENT_ID]
        assert fields["grant_type"] == ["authorization_code"] and "redirect_uri" not in fields
        jwt.decode(fields["client_secret"][0], key.public_key(), algorithms=["ES256"], audience="https://appleid.apple.com")
        assert auth.AppleNoRedirect().redirect_request(request, None, 302, "", {}, "https://other.example") is None
        return Response(b'{"id_token":"synthetic","refresh_token":"synthetic"}')
    monkeypatch.setattr(auth.urllib.request.OpenerDirector, "open", open_request)
    assert auth.apple_request("token", {"code": "synthetic-authorization-code", "grant_type": "authorization_code"})["refresh_token"] == "synthetic"


@pytest.mark.parametrize("reply", [b"not json", b"[]", b'{"error":"private-response"}', b"x" * 32769])
def test_provider_failures_are_bounded_and_sanitized(apple_settings, monkeypatch, reply):
    monkeypatch.setattr(auth.urllib.request.OpenerDirector, "open", lambda *a, **k: Response(reply))
    with pytest.raises(RuntimeError) as error:
        auth.apple_request("token", {"code": "synthetic-private-code"})
    assert error.value.__context__ is None and str(error.value) == "Apple request failed"


def test_revoke_accepts_empty_200_and_hides_http_exceptions(apple_settings, monkeypatch):
    monkeypatch.setattr(auth.urllib.request.OpenerDirector, "open", lambda *a, **k: Response(b""))
    assert auth.apple_request("revoke", {"token": "synthetic", "token_type_hint": "refresh_token"}) == {}
    def reject(*args, **kwargs):
        raise urllib.error.HTTPError("https://secret@example.com/private-code", 400, "private response", {}, None)
    monkeypatch.setattr(auth.urllib.request.OpenerDirector, "open", reject)
    with pytest.raises(RuntimeError) as error:
        auth.apple_request("revoke", {"token": "synthetic-private-refresh"})
    assert error.value.__context__ is None and "private" not in str(error.value)


def test_identity_rejects_bad_signatures_expiry_algorithm_and_missing_claims(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(auth.JWKS, "get_signing_key_from_jwt", lambda _: SimpleNamespace(key=key.public_key()))
    stamp = datetime.now(timezone.utc)
    claims = {"iss": "https://appleid.apple.com", "aud": auth.APPLE_CLIENT_ID, "sub": "synthetic.apple", "nonce": "n" * 43,
              "iat": stamp, "exp": stamp + timedelta(minutes=5)}
    invalid = [jwt.encode({**claims, "exp": stamp - timedelta(seconds=1)}, key, algorithm="RS256"),
               jwt.encode({k: v for k, v in claims.items() if k != "nonce"}, key, algorithm="RS256"),
               jwt.encode(claims, rsa.generate_private_key(public_exponent=65537, key_size=2048), algorithm="RS256"),
               jwt.encode(claims, "synthetic-secret-at-least-32-bytes", algorithm="HS256")]
    for token in invalid:
        with pytest.raises(HTTPException) as error:
            auth.verify_apple(token, claims["nonce"])
        assert error.value.status_code == 401 and error.value.__context__ is None
