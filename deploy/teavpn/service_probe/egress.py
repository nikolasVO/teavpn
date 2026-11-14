"""Forced-command SSH connector: reviewed public roots and bounded port443 tunnels.

An installed root-only configuration fixes allowed roots, source IPs and limits.
SSH keys use restrict,no-agent-forwarding,no-port-forwarding,no-pty and this exact
forced command. SSH_ORIGINAL_COMMAND is never executed or interpreted as shell.
GET/HEAD and browser resource restrictions are enforced by the isolated renderer;
this connector forwards encrypted TLS without terminating or inspecting it.
"""
import json
import os
from pathlib import Path
import selectors
import signal
import socket
import stat
import sys
import time

from .guard import (MAX_CONNECTION_BYTES, Rejected, allowed_host, hostname,
                    read_json_frame, resolve_public, write_json_frame)

CONFIG = Path('/etc/teavpn/service-probe-egress.json')


def private_config(path=CONFIG):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077:
        raise Rejected('private_egress_configuration_required')
    document = json.loads(path.read_text())
    document['allowed_domains'] = [hostname(value) for value in document['allowed_domains']]
    return document


def bridge(connection, incoming, outgoing, *, deadline, maximum):
    selector = selectors.DefaultSelector()
    selector.register(connection, selectors.EVENT_READ, 'network')
    selector.register(incoming, selectors.EVENT_READ, 'input')
    received = sent = 0
    try:
        while time.monotonic() < deadline:
            for key, _ in selector.select(min(.25, max(0, deadline-time.monotonic()))):
                if key.data == 'network':
                    body = connection.recv(min(65536, maximum-received+1))
                    if not body:
                        return
                    received += len(body)
                    if received > maximum:
                        raise Rejected('connection_byte_limit')
                    outgoing.write(body)
                    outgoing.flush()
                else:
                    body = os.read(incoming.fileno(), min(65536, maximum-sent+1))
                    if not body:
                        return
                    sent += len(body)
                    if sent > maximum:
                        raise Rejected('connection_byte_limit')
                    connection.sendall(body)
        raise Rejected('connection_deadline')
    finally:
        selector.close()


def serve(document, incoming=sys.stdin.buffer, outgoing=sys.stdout.buffer):
    request = read_json_frame(incoming)
    if set(request) != {'host', 'port', 'deadline_seconds'} or request['port'] != 443:
        raise Rejected('https_connect_only')
    host = hostname(request['host'])
    if not allowed_host(host, document['allowed_domains']):
        raise Rejected('unapproved_resource_domain')
    seconds = request['deadline_seconds']
    if type(seconds) not in (int, float) or not 0 < seconds <= 35:
        raise Rejected('invalid_deadline')
    started = time.monotonic()
    addresses = resolve_public(host)
    # Connect the exact address that was validated, never resolve again at dial.
    connection = None
    for address in addresses:
        try:
            candidate = socket.socket(socket.AF_INET6 if ':' in address else socket.AF_INET, socket.SOCK_STREAM)
            candidate.settimeout(min(3, max(.1, seconds-(time.monotonic()-started))))
            candidate.connect((address, 443))
            connection = candidate
            break
        except OSError:
            candidate.close()
    if connection is None:
        raise Rejected('public_connection_failed')
    try:
        write_json_frame(outgoing, {'connected': True, 'validated_ip': address})
        bridge(connection, incoming, outgoing, deadline=started+seconds,
               maximum=min(document.get('max_connection_bytes', MAX_CONNECTION_BYTES), MAX_CONNECTION_BYTES))
    finally:
        connection.close()


def main():
    os.umask(0o077)
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(Rejected('hard_deadline')))
    signal.setitimer(signal.ITIMER_REAL, 40)
    try:
        if os.geteuid() != 0 or os.environ.get('SSH_ORIGINAL_COMMAND', '') not in ('', 'teavpn-service-probe-v1'):
            raise Rejected('forced_command_only')
        document = private_config()
        peer = os.environ.get('SSH_CONNECTION', '').split()
        if len(peer) != 4 or peer[0] not in document['allowed_source_ips']:
            raise Rejected('unapproved_monitor_source')
        serve(document)
    except Exception:
        # Do not expose a hostname, IP, SSH environment or proxy data in stderr.
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
