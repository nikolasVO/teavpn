"""Exercise real email configuration and wire encoding; no real messages sent."""
import json
import os
import ssl
import urllib.error
import uuid

from fastapi import HTTPException
import pytest

from services.tea_brew import auth, email_delivery as delivery


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for key in os.environ:
        if key.startswith(('TEAVPN_EMAIL_', 'TEAVPN_SMTP_', 'TEAVPN_RESEND_')) or key == 'RESEND_API_KEY':
            monkeypatch.delenv(key)


def resend(monkeypatch):
    monkeypatch.setenv('TEAVPN_EMAIL_PROVIDER', 'resend')
    monkeypatch.setenv('TEAVPN_EMAIL_FROM', 'TeaVPN <login@example.com>')
    monkeypatch.setenv('RESEND_API_KEY', 'synthetic-provider-key')


def test_provider_requires_explicit_sender_and_valid_configuration(monkeypatch):
    monkeypatch.setenv('RESEND_API_KEY', 'synthetic-provider-key')
    assert not auth.providers()['email_otp']['enabled']
    resend(monkeypatch)
    assert auth.providers()['email_otp']['enabled']
    monkeypatch.setenv('TEAVPN_RESEND_API_KEY', 'isolated-auth-key')
    assert delivery.configuration()['key'] == 'isolated-auth-key'
    for sender in ('', 'invalid', 'bad\nBcc: victim@example.com', 'space @example.com'):
        monkeypatch.setenv('TEAVPN_EMAIL_FROM', sender)
        assert delivery.configuration() is None
    monkeypatch.setenv('TEAVPN_EMAIL_FROM', 'login@example.com')
    monkeypatch.setenv('TEAVPN_EMAIL_PROVIDER', 'unknown')
    assert delivery.configuration() is None


class Response:
    status = 200
    def __init__(self, value): self.raw = value
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self, length): return self.raw[:length]


def test_resend_wire_request_keeps_code_out_of_url_and_blocks_redirects(monkeypatch):
    resend(monkeypatch)
    requests = []
    def open_request(self, request, timeout):
        requests.append(request)
        assert timeout == 10
        assert any(isinstance(h, delivery.NoRedirect) for h in self.handlers)
        assert not any(isinstance(h, delivery.urllib.request.ProxyHandler) and h.proxies for h in self.handlers)
        return Response(json.dumps({'id': str(uuid.uuid4())}).encode())
    monkeypatch.setattr(delivery.urllib.request.OpenerDirector, 'open', open_request)
    delivery.deliver(delivery.configuration(), 'recipient@example.com', '123456')
    request = requests[0]
    assert request.full_url == 'https://api.resend.com/emails' and request.method == 'POST'
    assert request.get_header('Authorization') == 'Bearer synthetic-provider-key'
    body = json.loads(request.data)
    assert body['to'] == ['recipient@example.com'] and body['from'] == 'TeaVPN <login@example.com>'
    assert '123456' in body['text'] and 'html' not in body
    assert request.get_header('Idempotency-key').startswith('teavpn-auth-')
    assert delivery.NoRedirect().redirect_request(request, None, 302, '', {}, 'https://other.example') is None


@pytest.mark.asyncio
@pytest.mark.parametrize('reply', [b'{}', b'not-json', b'{"id":"invalid"}', b'x' * 32769])
async def test_resend_requires_receipt_and_sanitizes_provider_failures(monkeypatch, reply):
    resend(monkeypatch)
    monkeypatch.setattr(delivery.urllib.request.OpenerDirector, 'open', lambda *args, **kw: Response(reply))
    with pytest.raises(HTTPException) as error:
        await delivery.send_code('recipient@example.com', '123456')
    assert error.value.status_code == 503
    assert error.value.__context__ is None
    assert '123456' not in str(error.value) and 'recipient' not in str(error.value)


@pytest.mark.asyncio
async def test_provider_http_error_never_leaks_credentials_or_falls_back_to_smtp(monkeypatch):
    resend(monkeypatch)
    def rejected(*args, **kwargs):
        raise urllib.error.HTTPError('https://secret-key@example.com/123456', 403, 'private response', {}, None)
    monkeypatch.setattr(delivery.urllib.request.OpenerDirector, 'open', rejected)
    monkeypatch.setattr(delivery.smtplib, 'SMTP', lambda *args, **kwargs: pytest.fail('Unexpected provider fallback'))
    with pytest.raises(HTTPException) as error:
        await delivery.send_code('recipient@example.com', '123456')
    assert error.value.status_code == 503 and error.value.__context__ is None
    assert 'secret-key' not in str(error.value)


def test_existing_smtp_uses_verified_starttls_and_requires_recipient_acceptance(monkeypatch):
    for key, value in {'HOST': 'smtp.example.com', 'FROM': 'login@example.com',
                       'USERNAME': 'synthetic', 'PASSWORD': 'synthetic-password'}.items():
        monkeypatch.setenv('TEAVPN_SMTP_' + key, value)
    assert auth.providers()['email_otp']['enabled']
    stages = []
    class SMTP:
        def __init__(self, host, port, timeout):
            assert (host, port, timeout) == ('smtp.example.com', 587, 10)
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def starttls(self, context):
            assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
            stages.append('tls')
        def login(self, *args): stages.append('auth')
        def send_message(self, message):
            assert stages == ['tls', 'auth']
            assert message['To'] == 'recipient@example.com'
            return {'recipient@example.com': (550, b'rejected')}
    monkeypatch.setattr(delivery.smtplib, 'SMTP', SMTP)
    with pytest.raises(ValueError, match='recipient rejected'):
        delivery.deliver(delivery.configuration(), 'recipient@example.com', '123456')
    monkeypatch.setenv('TEAVPN_SMTP_PORT', 'bad-port')
    assert delivery.configuration() is None
