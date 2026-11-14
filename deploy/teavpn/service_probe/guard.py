"""Shared URL/DNS boundaries for the renderer, broker and forced SSH connector."""
import ipaddress
import json
import re
import socket
from urllib.parse import urlsplit

MAX_FRAME = 32_768
MAX_CONNECTION_BYTES = 4_000_000
MAX_JOB_BYTES = 16_000_000
MAX_REQUESTS = 80
MAX_STREAMS = 8
SCENARIO_SECONDS = 30


class Rejected(ValueError):
    pass


def hostname(value):
    if not isinstance(value, str) or any(ord(c) < 33 for c in value) or '%' in value:
        raise Rejected('invalid_hostname')
    value = value.rstrip('.').lower()
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        try:
            value = value.encode('idna').decode('ascii')
        except UnicodeError:
            raise Rejected('invalid_hostname') from None
        labels = value.split('.')
        if len(labels) < 2 or len(value) > 253 or not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in labels):
            raise Rejected('invalid_hostname')
        return value
    return public_ip(str(address))


def public_ip(value):
    try:
        address = ipaddress.ip_address(value)
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        if not address.is_global or address.is_multicast or address.is_unspecified or '%' in value:
            raise ValueError()
        return str(address)
    except (ValueError, TypeError):
        raise Rejected('nonpublic_address') from None


def allowed_host(value, roots):
    value = hostname(value)
    return any(value == root or value.endswith('.' + root) for root in roots)


def approved_url(value, roots):
    if not isinstance(value, str) or len(value) > 4096 or any(ord(c) < 32 for c in value):
        raise Rejected('invalid_url')
    try:
        parsed = urlsplit(value)
        if parsed.scheme != 'https' or parsed.username or parsed.password or parsed.port not in (None, 443) or not parsed.hostname:
            raise Rejected('https_only')
        host = hostname(parsed.hostname)
    except ValueError:
        raise Rejected('invalid_url') from None
    if not allowed_host(host, roots):
        raise Rejected('unapproved_resource_domain')
    return host


def resolve_public(host, *, resolver=socket.getaddrinfo):
    host = hostname(host)
    # Check every returned address, not only the first attractive public one.
    answers = resolver(host, 443, type=socket.SOCK_STREAM)
    if not answers or len(answers) > 64:
        raise Rejected('dns_answer_limit')
    values = sorted({public_ip(row[4][0]) for row in answers})
    return sorted(values, key=lambda address: (':' in address, address))


def read_json_frame(stream):
    prefix = stream.read(4)
    if len(prefix) != 4:
        raise Rejected('missing_frame')
    length = int.from_bytes(prefix, 'big')
    if not 1 <= length <= MAX_FRAME:
        raise Rejected('frame_limit')
    value = stream.read(length)
    if len(value) != length:
        raise Rejected('short_frame')
    return json.loads(value)


def write_json_frame(stream, value):
    body = json.dumps(value, separators=(',', ':')).encode()
    if not 1 <= len(body) <= MAX_FRAME:
        raise Rejected('frame_limit')
    stream.write(len(body).to_bytes(4, 'big') + body)
    stream.flush()
