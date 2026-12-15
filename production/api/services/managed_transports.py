"""Attested mobile transports for clients with the existing local pool compiler."""
from copy import deepcopy
import re

from fastapi import HTTPException

from services.mobile_profiles import build_mobile_config
from services.relay_routing import rank_outbounds


async def managed_routes(db, client, base, country, legacy):
    """Keep country authorization and strict policy; optional publication adds routes.

    No new identity is provisioned here. build_mobile_config verifies the root
    receipt, its TLS expiry and each installed owner/country-scoped UUID.
    Old clients never call this helper. A missing optional publication retains
    the original native pool rather than withdrawing an already valid lease.
    """
    if client.get('pinned_ru_enrolled') is True:
        return deepcopy(legacy)
    try:
        profile = build_mobile_config(client, base, country=country)
        pattern = re.compile(r'(?:mobile|max|proxy)-ru[34]-' + re.escape(country.lower()))
        routes = [deepcopy(row) for row in profile['outbounds']
                  if row.get('protocol') == 'vless' and pattern.fullmatch(row.get('tag', ''))]
        if not 1 <= len(routes) <= 8:
            return deepcopy(legacy)
        for row in routes:
            stream = row['streamSettings']
            if stream.get('network') == 'xhttp':
                # Setting only some XMUX fields disables the other defaults.
                # Retire old carriers for new streams without killing the
                # existing streams still using them.
                stream['xhttpSettings'].setdefault('extra', {})['xmux'] = {
                    'maxConcurrency': '1-2', 'maxConnections': 0,
                    'cMaxReuseTimes': '64-128', 'hMaxRequestTimes': '600-900',
                    'hMaxReusableSecs': '300-600', 'hKeepAlivePeriod': 30}
        return await rank_outbounds(db, routes)
    except HTTPException as error:
        if error.status_code != 503:
            raise
        return deepcopy(legacy)


async def native_single_route(db, client, base, country, legacy):
    """An attested, country-scoped encrypted route supported by native Build 9.

    Never return a guessed public key or unprovisioned identity. Ordinary route
    health filtering runs first; RU4 is preferred among healthy MAX entries.
    """
    routes = await managed_routes(db, client, base, country, legacy)
    pattern = re.compile(r'max-ru[34]-' + re.escape(country.lower()))
    available = [row for row in routes if pattern.fullmatch(row.get('tag', ''))
                 and row.get('protocol') == 'vless'
                 and row.get('streamSettings', {}).get('network') == 'tcp'
                 and row.get('streamSettings', {}).get('security') == 'reality'
                 and row['streamSettings'].get('realitySettings', {}).get('serverName') == 'max.ru']
    if not available:
        raise HTTPException(503, 'Verified native VPN route temporarily unavailable')
    return sorted(available, key=lambda row: row['tag'] != 'max-ru4-' + country.lower())[0]
