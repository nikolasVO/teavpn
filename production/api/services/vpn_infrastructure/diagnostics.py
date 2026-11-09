"""Bounded first-hop diagnostics for registered public endpoints only.

DNS answers are checked and the chosen IP is pinned for TCP/TLS to prevent DNS
rebinding. A successful TLS handshake is never advertised as a working VPN.
No HTTP redirects, arbitrary URLs, payload capture or user traffic monitoring.
"""
import asyncio
from datetime import datetime, timezone
import ipaddress
import math
import re
import socket
import ssl
import time
from uuid import uuid4

from .protocols import AWG, endpoint_for, validate_endpoint, _template_outbound


class DiagnosticError(ValueError):
    pass


def public_addresses(answers):
    addresses = list(dict.fromkeys(answer[4][0] for answer in answers))
    if not addresses or len(addresses) > 32:
        raise DiagnosticError('DNS returned no bounded public address set')
    # Reject the whole answer, not just its private members.
    if any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise DiagnosticError('Endpoint resolves to a prohibited address')
    return addresses


async def probe_server(server, protocol, *, timeout=4.0):
    endpoint = endpoint_for(server, protocol)
    validate_endpoint(protocol, endpoint)
    if endpoint.get('template_tag'):
        canonical = _template_outbound(endpoint['template_tag'])
        host = canonical['settings']['vnext'][0]['address']
        port = canonical['settings']['vnext'][0]['port']
        settings = canonical['streamSettings']
        server_name = settings.get('tlsSettings', settings.get('realitySettings', {})).get('serverName', host)
    else:
        host, port = endpoint['host'], endpoint['port']
        server_name = endpoint.get('server_name') or host
    if not 0.1 <= timeout <= 10:
        raise DiagnosticError('Diagnostic timeout is out of range')
    stages = {key: {'status': 'not_tested', 'rtt_ms': None}
              for key in ('dns','tcp','tls','vpn_handshake','transit')}
    result = {'id': str(uuid4()), 'scope': 'server', 'source': 'server_probe',
              'target_id': server['id'], 'protocol': protocol,
              'observed_at': datetime.now(timezone.utc).isoformat(),
              'status': 'unknown', 'stages': stages, 'vpn_verified': False,
              'packet_loss_percent': None}
    loop = asyncio.get_running_loop()
    started = time.monotonic()
    try:
        answers = await asyncio.wait_for(loop.getaddrinfo(host.strip('[]'), port, type=socket.SOCK_DGRAM if protocol == AWG else socket.SOCK_STREAM), timeout)
        addresses = public_addresses(answers)
        stages['dns'] = {'status': 'ok', 'rtt_ms': round((time.monotonic() - started) * 1000, 2)}
    except Exception as exc:
        stages['dns'] = {'status': 'error', 'rtt_ms': None, 'error': type(exc).__name__}
        result['failed_stage'] = 'dns'
        return result
    if protocol == AWG:
        # A UDP send is not proof of reachability; only an authenticated AWG
        # handshake can provide that evidence via the operator runtime.
        result['unverified_reason'] = 'AWG authenticated handshake requires an installed peer'
        return result
    reader, writer = None, None
    started = time.monotonic()
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(addresses[0], port), timeout)
        stages['tcp'] = {'status': 'ok', 'rtt_ms': round((time.monotonic() - started) * 1000, 2)}
    except Exception as exc:
        stages['tcp'] = {'status': 'error', 'rtt_ms': None, 'error': type(exc).__name__}
        result['failed_stage'] = 'tcp'
        return result
    try:
        if protocol == 'vless_xhttp_tls':
            context = ssl.create_default_context()
            context.set_alpn_protocols(endpoint.get('alpn') or ['h2','http/1.1'])
            started = time.monotonic()
            await asyncio.wait_for(writer.start_tls(context, server_hostname=server_name), timeout)
            stages['tls'] = {'status': 'ok', 'rtt_ms': round((time.monotonic() - started) * 1000, 2),
                             'alpn': writer.get_extra_info('ssl_object').selected_alpn_protocol()}
        else:
            # Ordinary TLS to a REALITY endpoint can reach the camouflage site;
            # it says nothing about an authenticated REALITY handshake.
            result['unverified_reason'] = 'REALITY requires an authenticated Xray probe'
    except Exception as exc:
        stages['tls'] = {'status': 'error', 'rtt_ms': None, 'error': type(exc).__name__}
        result['failed_stage'] = 'tls'
    finally:
        if writer:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout)
            except Exception:
                pass
    return result


def anonymous_network_report(payload, *, consent, allowed_route_ids):
    """Discard identity, addresses and free-form logs before persistence."""
    if consent is not True:
        raise DiagnosticError('Explicit diagnostic consent is required')
    if not isinstance(payload, dict) or set(payload) - {'route_id','operator_asn','network_type','stages'}:
        raise DiagnosticError('Only anonymous diagnostic fields are accepted')
    if payload.get('route_id') not in allowed_route_ids:
        raise DiagnosticError('Route was not authorized for this device')
    asn = payload.get('operator_asn')
    if asn is not None and (type(asn) is not int or not 1 <= asn <= 4294967295):
        raise DiagnosticError('Invalid operator ASN')
    if payload.get('network_type') not in ('wifi','cellular','ethernet','unknown'):
        raise DiagnosticError('Invalid network type')
    stages = payload.get('stages', {})
    if not isinstance(stages, dict) or not stages or set(stages) - {'dns','tcp','tls','vpn_handshake','transit'}:
        raise DiagnosticError('Invalid diagnostic stages')
    sanitized = {}
    for name, value in stages.items():
        if not isinstance(value, dict) or set(value) - {'status','rtt_ms'} or value.get('status') not in ('ok','error','not_tested'):
            raise DiagnosticError('Invalid diagnostic stage result')
        rtt = value.get('rtt_ms')
        if rtt is not None and (type(rtt) not in (int, float) or not math.isfinite(rtt) or not 0 <= rtt <= 60000):
            raise DiagnosticError('Invalid RTT measurement')
        sanitized[name] = {'status': value['status'], 'rtt_ms': rtt}
    return {'id': str(uuid4()), 'source': 'client_report', 'scope': 'client', 'consent': True,
            'route_id': payload['route_id'], 'operator_asn': asn, 'network_type': payload['network_type'],
            'stages': sanitized, 'observed_at': datetime.now(timezone.utc).isoformat(),
            'status': 'unverified'}
