"""Checks the public widget payload, without pretending browsers are Telegram."""
from html.parser import HTMLParser
import random
import string
import zlib

import pytest

from services import telegram_widget_view as view
from services.commerce import ROUTER_PRICES, VPN_PRICES


class CatalogParser(HTMLParser):
    def __init__(self, document):
        super().__init__()
        self.plan = None
        self.prices = {}
        self.external = []
        self.feed(document)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'section':
            self.plan = attrs['id'].removeprefix('plan-')
        if tag == 'button' and 'data-month' in attrs:
            self.prices.setdefault(self.plan, {})[int(attrs['data-month'])] = int(attrs['data-price'])
        if 'src' in attrs or 'href' in attrs:
            self.external.append(attrs)


def test_widget_prices_are_authoritative_and_payload_is_small():
    document = view.storefront_html()
    parsed = CatalogParser(document)
    assert parsed.prices == {'vpn': VPN_PRICES, **ROUTER_PRICES}
    assert not parsed.external
    assert len(document.encode()) <= 32768
    assert len(zlib.compress(document.encode(), 9)) <= 4096
    assert '\0' not in document


def test_widget_has_only_local_interaction_and_explains_checkout():
    document = view.storefront_html()
    for forbidden in ('fetch(', 'XMLHttpRequest', '.request(', '<form', '<input', '<select', '<textarea', 'widget_query'):
        assert forbidden not in document
    assert 'addEventListener' in document
    assert 'localStorage.setItem' in document
    assert 'Выберите тариф ещё раз в Mini App' in document
    assert 'Оплата пока недоступна' in document
    assert '500 ГБ в месяц на аккаунт' in document
    assert 'До 5 устройств' in document
    assert '200 ₽/мес.' in document and '+100 ГБ: 100 ₽' in document
    assert document.count('Нужен адрес доставки') == 2
    assert document.count('Скорость VPN зависит от сети') == 2


def test_renderer_binds_updated_server_prices(monkeypatch):
    monkeypatch.setitem(view.VPN_PRICES, 1, 777)
    monkeypatch.setitem(view.ROUTER_PRICES['ultra'], 12, 22222)
    parsed = CatalogParser(view.storefront_html())
    assert parsed.prices['vpn'][1] == 777
    assert parsed.prices['ultra'][12] == 22222


def test_dynamic_text_and_attributes_are_escaped():
    panel = view._panel('x"<', '<title>', '<desc>', {'3"': '<script>'}, '<detail>')
    assert '<script>' not in panel
    assert '&lt;script&gt;' in panel
    assert '&lt;title&gt;' in panel
    assert 'id="plan-x&quot;&lt;"' in panel
    assert 'data-month="3&quot;"' in panel


def test_raw_size_limit_rejects_oversized_source(monkeypatch):
    monkeypatch.setattr(view, '_panel', lambda *args, **kwargs: 'a' * 33000)
    with pytest.raises(ValueError, match='size limits'):
        view.storefront_html()


def test_compressed_size_limit_rejects_incompressible_source(monkeypatch):
    rng = random.Random(42)
    value = ''.join(rng.choices(string.ascii_letters + string.digits, k=7000))
    monkeypatch.setattr(view, '_panel', lambda *args, **kwargs: value)
    with pytest.raises(ValueError, match='size limits'):
        view.storefront_html()


def test_nul_is_rejected(monkeypatch):
    monkeypatch.setattr(view, '_panel', lambda *args, **kwargs: '\0')
    with pytest.raises(ValueError, match='size limits'):
        view.storefront_html()
