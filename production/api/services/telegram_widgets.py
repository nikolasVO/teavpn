"""Dormant Telegram HTML Widget renderer. No production transport is enabled."""
import html
import zlib
from services.commerce import VPN_PRICES, ROUTER_PRICES

ENABLED = False  # User explicitly requested the integration remain switched off.


def storefront_html():
    lines = [f"<p>VPN: {html.escape(str(p))} ₽ / {m} мес.</p>" for m, p in VPN_PRICES.items()]
    for model, plans in ROUTER_PRICES.items():
        lines += [f"<p>Router {model.upper()}: {price} ₽ / {months} мес.</p>" for months, price in plans.items()]
    document = '<div><h3>TeaVPN</h3>' + ''.join(lines) + '<p>Оформление — в Mini App TeaVPN.</p></div>'
    raw = document.encode()
    if len(raw) > 32768 or len(zlib.compress(raw, 9)) > 4096:
        raise ValueError("Telegram widget exceeds size limits")
    return document


def send_widget_payload(chat_id):
    # Prepared to the documented sendWidget contract; never sent while disabled.
    return {"chat_id": chat_id, "html": storefront_html(), "allow_queries": False}
