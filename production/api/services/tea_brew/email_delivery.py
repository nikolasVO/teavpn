"""Transactional sign-in codes through an explicitly configured TLS provider."""
import asyncio
import json
import os
import smtplib
import ssl
import urllib.request
import uuid
from email.message import EmailMessage
from email.utils import parseaddr

from services import mobile_account as mobile


def configuration():
    provider = os.environ.get("TEAVPN_EMAIL_PROVIDER", "smtp").strip().lower()
    sender = os.environ.get("TEAVPN_EMAIL_FROM") or os.environ.get("TEAVPN_SMTP_FROM", "")
    # These are operator-controlled settings, but reject malformed mail headers
    # before advertising a working login method or creating a provider request.
    if not sender or any(c in sender for c in "\r\n"):
        return None
    _, address = parseaddr(sender)
    if (not address or address.count("@") != 1 or address not in sender
            or any(c.isspace() for c in address)):
        return None
    if provider == "resend":
        key = os.environ.get("TEAVPN_RESEND_API_KEY") or os.environ.get("RESEND_API_KEY", "")
        return {"provider": provider, "sender": sender, "key": key} if key else None
    if provider == "smtp":
        host, username, password = (os.environ.get("TEAVPN_SMTP_" + name, "")
                                    for name in ("HOST", "USERNAME", "PASSWORD"))
        try:
            port = int(os.environ.get("TEAVPN_SMTP_PORT", "587"))
        except ValueError:
            return None
        if host and username and password and 1 <= port <= 65535:
            return {"provider": provider, "sender": sender, "host": host,
                    "port": port, "username": username, "password": password}
    return None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def deliver(settings, email, code):
    subject = "TeaVPN · код входа"
    text = ("Код входа в TeaVPN: " + code + "\nДействует 10 минут. Никому его не сообщайте. "
            "Если вы не запрашивали вход, проигнорируйте письмо.")
    if settings["provider"] == "resend":
        request = urllib.request.Request("https://api.resend.com/emails", method="POST",
            data=json.dumps({"from": settings["sender"], "to": [email],
                             "subject": subject, "text": text}).encode(),
            headers={"Authorization": "Bearer " + settings["key"],
                     "Content-Type": "application/json", "User-Agent": "TeaVPN/0.4.0",
                     "Idempotency-Key": "teavpn-auth-" + str(uuid.uuid4())})
        # Never forward the bearer key to a redirected endpoint or environment proxy.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(request, timeout=10) as response:
            raw = response.read(32769)
            if response.status != 200 or len(raw) > 32768:
                raise ValueError("Invalid email provider response")
        result = json.loads(raw)
        if not isinstance(result, dict) or not isinstance(result.get("id"), str):
            raise ValueError("Missing email receipt")
        uuid.UUID(result["id"])
        return
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = settings["sender"], email, subject
    message.set_content(text)
    with smtplib.SMTP(settings["host"], settings["port"], timeout=10) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(settings["username"], settings["password"])
        if smtp.send_message(message):
            raise ValueError("Email recipient rejected")


async def send_code(email, code):
    settings = configuration()
    if not settings:
        mobile.fail(503, "Вход по коду пока не настроен. Используйте email и пароль.")
    try:
        await asyncio.to_thread(deliver, settings, email, code)
        return
    except Exception:
        pass
    # Provider exceptions may contain a bearer key, recipient or message. Do not
    # propagate their context into API errors or logs, and do not silently switch
    # providers after an uncertain send.
    mobile.fail(503, "Не удалось отправить код. Повторите позже.")
