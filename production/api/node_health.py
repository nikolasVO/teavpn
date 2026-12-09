"""Node/channel health monitoring: TLS probes + remote service checks, Telegram alerts on state change."""
import asyncio
import json
import logging
import math
import os
import ssl
import subprocess
import time
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

CHANNELS = [
    {"key": "ru1-xhttp", "name": "RU1 · XHTTP (мост, Москва)", "server": "RU", "location": "Москва", "host": "m1.broker01.site", "port": 443, "sni": "m1.broker01.site", "kind": "tls"},
    {"key": "ru2-xhttp", "name": "RU2 · XHTTP (мост, Новосибирск)", "server": "RU2", "location": "Новосибирск", "host": "m2.broker01.site", "port": 443, "sni": "m2.broker01.site", "kind": "tls"},
    {"key": "ru1-reality", "name": "RU1 · REALITY (мост)", "server": "RU", "location": "Москва", "host": "m1.broker01.site", "port": 443, "sni": "m1.broker01.site", "kind": "tls"},
    {"key": "ru2-reality", "name": "RU2 · REALITY (мост)", "server": "RU2", "location": "Новосибирск", "host": "m2.broker01.site", "port": 443, "sni": "m2.broker01.site", "kind": "tls"},
    {"key": "nl-xhttp", "name": "NL · XHTTP", "server": "NL", "location": "Амстердам", "host": "dostup24online.store", "port": 443, "sni": "dostup24online.store", "kind": "tls"},
    {"key": "de-xhttp", "name": "DE · XHTTP", "server": "DE", "location": "Франкфурт", "host": "de.dostup24online.store", "port": 443, "sni": "de.dostup24online.store", "kind": "tls"},
    {"key": "tw-xhttp", "name": "TW · XHTTP", "server": "TW", "location": "Амстердам", "host": "tw.vpntea.store", "port": 443, "sni": "tw.vpntea.store", "kind": "tls"},
    {"key": "de-reality", "name": "DE · REALITY", "server": "DE", "location": "Франкфурт", "host": "185.47.174.145", "port": 443, "sni": "de.dostup24online.store", "kind": "tls"},
    {"key": "nl-reality", "name": "NL · REALITY", "server": "NL", "location": "Амстердам", "host": "103.118.208.46", "port": 443, "sni": "dostup24online.store", "kind": "tls"},
    {"key": "tw-reality", "name": "TW · REALITY", "server": "TW", "location": "Амстердам", "host": "31.130.128.100", "port": 443, "sni": "tw.vpntea.store", "kind": "tls"},
    {"key": "ee-reality", "name": "EE · REALITY", "server": "EE", "location": "Эстония", "host": "144.31.178.194", "port": 443, "sni": "www.cloudflare.com", "kind": "tls"},
    {"key": "nl2-reality", "name": "NL2 · REALITY", "server": "NL2", "location": "Нидерланды", "host": "144.31.24.103", "port": 443, "sni": "www.cloudflare.com", "kind": "tls"},
    {"key": "nl-hy2", "name": "NL · Hysteria2 (UDP)", "server": "NL", "location": "Амстердам", "kind": "service", "service": "hysteria-server"},
    {"key": "de-hy2", "name": "DE · Hysteria2 (UDP)", "server": "DE", "location": "Франкфурт", "kind": "service", "service": "hysteria-server"},
    {"key": "cdn-ws", "name": "CDN · WebSocket", "server": "TW", "location": "Cloudflare", "host": "cdn.vpntea.store", "port": 8443, "sni": "cdn.vpntea.store", "kind": "tls"},
]

FAILS_BEFORE_ALERT = 2
HTTPS_TIMING_FIELDS = ('tls_ready_after_ms', 'first_byte_after_ms', 'request_duration_ms')


def _milliseconds(value):
    return (value if type(value) in (int, float) and 0 <= value <= 120000
            and math.isfinite(value) else None)


def _route_measurements(state):
    # Old receipts used latency_ms for the whole two-request scenario. Preserve
    # the alias for consumers, but never expose that duration as RTT/ping.
    duration = _milliseconds(state.get('route_probe_duration_ms', state.get('latency_ms')))
    raw = state.get('https_probes')
    requests = {}
    for target in ('literal_ip', 'domain'):
        value = raw.get(target) if isinstance(raw, dict) else None
        if not isinstance(value, dict):
            continue
        timings = {key: _milliseconds(value.get(key)) for key in HTTPS_TIMING_FIELDS}
        measured = list(timings.values())
        if any(value is None for value in measured) or measured != sorted(measured):
            timings = dict.fromkeys(HTTPS_TIMING_FIELDS)
        requests[target] = timings
    return {'latency_ms': duration, 'route_probe_duration_ms': duration,
            'latency_measurement': 'authenticated_route_probe_duration',
            'rtt_ms': None, 'https_probes': requests}


def _measurement_description(result):
    duration = result.get('latency_ms')
    if duration is None:
        return 'проверка успешна'
    label = ('проверка маршрута' if result.get('latency_measurement') == 'authenticated_route_probe_duration'
             else 'подключение TLS')
    return f'{label} {duration} мс'


def _remote_servers():
    import json
    from pathlib import Path
    return {n['name']:n for n in json.loads(Path('/etc/teavpn/nodes.json').read_text())}


async def _probe_tls(host: str, port: int, sni: str, timeout: float = 8.0) -> dict:
    ctx = ssl.create_default_context()
    start = time.monotonic()
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port, ssl=ctx, server_hostname=sni), timeout=timeout)
        latency = int((time.monotonic() - start) * 1000)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return {"up": True, "latency_ms": latency, "tls_connection_duration_ms": latency,
                "latency_measurement": "tls_connection_duration", "rtt_ms": None}
    except Exception as e:
        return {"up": False, "latency_ms": None, "tls_connection_duration_ms": None,
                "latency_measurement": "tls_connection_duration", "rtt_ms": None,
                "error": type(e).__name__ + ": " + str(e)[:120]}


def _ssh_services(server: dict):
    from services.node_control import control
    return control('health',server['name'])[server['name']]


async def _collect(db=None) -> list:
    from services.subscriptions import build_config
    from services.relay_routing import country_for_tag
    configuration = build_config({'uuid': '00000000-0000-4000-8000-000000000000'})
    relay = [o for o in configuration['outbounds'] if country_for_tag(o.get('tag', ''))]
    if relay:
        # A valid REALITY camouflage handshake does not prove authenticated forwarding.
        from pathlib import Path
        try:
            # The collector runs as the API user; the root canary's private
            # local receipt is deliberately 0600. Use its published Mongo
            # observation, as route selection already does, on both API hosts.
            receipt = (await db.release_checks.find_one({'id': 'data-plane-canary'}, {'_id': 0}) or {}
                       if db is not None else json.loads(Path('/var/lib/teavpn/canary.json').read_text()))
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(receipt['checked_at'])).total_seconds()
        except (OSError, ValueError, KeyError, TypeError):
            receipt, age = {}, 999999
        rows = []
        for outbound in relay:
            tag = outbound['tag']; country = country_for_tag(tag)
            state = receipt.get('channels', {}).get(tag, {}) if 0 <= age <= 300 else {}
            rows.append({'key': tag, 'name': tag.replace('proxy-', '').upper(),
                         'server': tag.split('-')[1].upper(), 'location': country,
                         'up': state.get('up') is True, **_route_measurements(state),
                         'error': None if state.get('up') is True else state.get('error', 'No recent authenticated probe'),
                         'effective_country': state.get('effective_country'),
                         'failover_active': state.get('failover_active', False)})
        return rows
    loop = asyncio.get_running_loop()
    remotes = _remote_servers()
    service_states = {}
    needed = {c["server"] for c in CHANNELS if c["kind"] == "service"}
    for name in needed:
        if name in remotes:
            service_states[name] = await loop.run_in_executor(None, _ssh_services, remotes[name])

    results = []
    from services.subscriptions import build_config
    # Track the same addresses that subscriptions currently publish.
    configuration = build_config({'uuid': '00000000-0000-4000-8000-000000000000'})
    outbounds = {o['tag']: o for o in configuration['outbounds'] if o['protocol'] == 'vless'}
    tags = dict(zip(
        ['ru1-xhttp', 'ru2-xhttp', 'ru1-reality', 'ru2-reality', 'nl-xhttp', 'de-xhttp',
         'tw-xhttp', 'tw-reality', 'de-reality', 'nl-reality', 'cdn-ws'],
        ['proxy-xhttp-ru1', 'proxy-xhttp-ru2', 'proxy-reality-ru1', 'proxy-reality-ru2',
         'proxy-xhttp', 'proxy-xhttp-de', 'proxy-xhttp-tw', 'proxy-reality-main',
         'proxy-reality-de', 'proxy-reality-nl', 'proxy-cdn-ws']))
    tags.update({'ee-reality': 'proxy-reality-ee', 'nl2-reality': 'proxy-reality-nl2'})
    tls = []
    for channel in CHANNELS:
        if channel['kind'] != 'tls':
            continue
        outbound = outbounds[tags[channel['key']]]
        target = outbound['settings']['vnext'][0]
        stream = outbound['streamSettings']
        settings = stream.get('realitySettings', stream.get('tlsSettings', {}))
        tls.append(dict(channel, host=target['address'], port=target['port'], sni=settings['serverName']))
    probes = await asyncio.gather(*[_probe_tls(c["host"], c["port"], c["sni"]) for c in tls])
    for c, p in zip(tls, probes):
        results.append({**{k: c[k] for k in ("key", "name", "server", "location")}, **p})
    for c in CHANNELS:
        if c["kind"] != "service":
            continue
        st = service_states.get(c["server"], {})
        up = st.get(c["service"]) == "active"
        results.append({**{k: c[k] for k in ("key", "name", "server", "location")}, "up": up, "latency_ms": None,
                        "error": None if up else f"{c['service']}={st.get(c['service'], st.get('_ssh', 'unknown'))}"})
    return results


async def _alert(text: str, db=None):
    ids = [x.strip() for x in os.environ.get("ADMIN_TELEGRAM_IDS", "").split(",") if x.strip()]
    if db is not None:
        doc = await db.settings.find_one({"key": "alert_chat_ids"}, {"_id": 0})
        ids += [str(x) for x in (doc or {}).get("value", [])]
    ids = list(dict.fromkeys(ids))
    if not ids:
        logger.warning("No alert chat ids; alert not sent: %s", text.replace("\n", " | "))
        return
    try:
        from telegram_bot import send_message
        for cid in ids:
            await send_message(int(cid), text)
    except Exception as e:
        logger.error("Telegram alert failed: %s", e)


async def run_health_check(db):
    now = datetime.now(timezone.utc).isoformat()
    results = await _collect(db)
    went_down, went_up = [], []
    for r in results:
        prev = await db.node_health.find_one({"key": r["key"]}, {"_id": 0}) or {}
        fails = 0 if r["up"] else prev.get("fail_count", 0) + 1
        was_down = prev.get("status") == "down"
        status = "down" if fails >= FAILS_BEFORE_ALERT else ("degraded" if fails else "up")
        if status == "down" and not was_down:
            went_down.append(r)
        if r["up"] and was_down:
            went_up.append(r)
        doc = {"key": r["key"], "name": r["name"], "server": r["server"], "location": r["location"],
               "effective_country": r.get("effective_country"), "failover_active": r.get("failover_active", False),
               "status": status, "latency_ms": r.get("latency_ms"), "error": r.get("error"),
               "latency_measurement": r.get("latency_measurement"), "rtt_ms": None,
               "route_probe_duration_ms": r.get("route_probe_duration_ms"),
               "tls_connection_duration_ms": r.get("tls_connection_duration_ms"),
               "https_probes": r.get("https_probes", {}),
               "fail_count": fails, "checked_at": now,
               "last_up_at": now if r["up"] else prev.get("last_up_at"),
               "down_since": (prev.get("down_since") or now) if not r["up"] else None}
        await db.node_health.update_one({"key": r["key"]}, {"$set": doc}, upsert=True)
    if went_down:
        await _alert("🔴 <b>VPN TEA: канал недоступен</b>\n" + "\n".join(f"• {r['name']} — {r.get('error') or 'нет ответа'}" for r in went_down), db)
    if went_up:
        await _alert("🟢 <b>VPN TEA: канал восстановлен</b>\n" + "\n".join(f"• {r['name']} — {_measurement_description(r)}" for r in went_up), db)
    logger.info("Health check: %d/%d channels up", sum(1 for r in results if r["up"]), len(results))
    return results


async def get_status(db, public: bool = False) -> dict:
    docs = await db.node_health.find({}, {"_id": 0}).to_list(100)
    from services.subscriptions import build_config
    from services.relay_routing import country_for_tag
    published = {o['tag'] for o in build_config({'uuid': '00000000-0000-4000-8000-000000000000'})['outbounds']
                 if country_for_tag(o.get('tag', ''))}
    if published:
        docs = [d for d in docs if d['key'] in published]
        docs = [{**d, **_route_measurements(d)} for d in docs]
    order = {c["key"]: i for i, c in enumerate(CHANNELS)}
    docs.sort(key=lambda d: order.get(d["key"], 99))
    if public:
        docs = [{k: d.get(k) for k in ("key", "name", "server", "location", "status", "latency_ms",
                 "latency_measurement", "route_probe_duration_ms", "tls_connection_duration_ms",
                 "rtt_ms", "https_probes", "checked_at", "effective_country", "failover_active")} for d in docs]
    up = sum(1 for d in docs if d.get("status") == "up")
    return {"channels": docs, "up": up, "total": len(docs),
            "checked_at": max((d.get("checked_at") or "" for d in docs), default=None)}
