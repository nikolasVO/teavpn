#!/usr/bin/env python3
"""Bounded TCP framing for authenticated WireGuard datagrams on filtered links.

The server forwards exclusively to the local WireGuard socket. WireGuard still
performs peer authentication and encryption; this is not a general proxy.
Set the WireGuard interface MTU explicitly to 1420: a loopback endpoint can make
wg-quick select the loopback MTU, which is too large for this framing protocol.
"""
import asyncio
import argparse
import socket
import struct
import ssl
from pathlib import Path

MAX_PACKET = 2048  # WG MTU 1420 plus authenticated transport headers.
TLS_SHUTDOWN_TIMEOUT = 5


async def read_packet(reader):
    size = struct.unpack('!H', await asyncio.wait_for(reader.readexactly(2), 90))[0]
    if not 1 <= size <= MAX_PACKET: raise ValueError('Invalid packet size')
    return await asyncio.wait_for(reader.readexactly(size), 10)


async def bridge(reader, writer, udp, target=None):
    loop = asyncio.get_running_loop()
    async def tcp_to_udp():
        while True:
            packet = await read_packet(reader)
            udp.sendto(packet, ('127.0.0.1', 51879))
    async def udp_to_tcp():
        while True:
            packet = await loop.sock_recv(udp, MAX_PACKET + 1)
            if len(packet)>MAX_PACKET:
                raise ValueError('Oversized WireGuard packet; set interface MTU to 1420')
            writer.write(struct.pack('!H', len(packet)) + packet)
            await asyncio.wait_for(writer.drain(), 30)
    tasks = [asyncio.create_task(tcp_to_udp()), asyncio.create_task(udp_to_tcp())]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            if task.exception(): print(type(task.exception()).__name__, str(task.exception())[:100], flush=True)
    finally:
        for task in tasks: task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        writer.close()
        try:
            await asyncio.wait_for(writer.wait_closed(), TLS_SHUTDOWN_TIMEOUT)
        except asyncio.CancelledError:
            writer.transport.abort()
            raise
        except (OSError, asyncio.TimeoutError):
            # A vanished peer may never finish TLS shutdown; release its socket
            # so the client can reconnect and the server can accept it again.
            writer.transport.abort()


async def server(allowed=None, tls_dir='/etc/teavpn/overlay-tls'):
    active = set()
    allowed = set(allowed or ['193.106.175.36', '193.106.175.39', '193.106.175.37'])
    async def accept(reader, writer):
        peer = writer.get_extra_info('peername')[0]
        if peer not in allowed or peer in active:
            writer.close(); return
        active.add(peer)
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.setblocking(False); udp.bind(('127.0.0.1', 0))
        try: await bridge(reader, writer, udp)
        finally: udp.close(); active.discard(peer)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(str(Path(tls_dir)/'cert.pem'), str(Path(tls_dir)/'key.pem'))
    listener = await asyncio.start_server(accept, '0.0.0.0', 51880, limit=131072, ssl=context)
    async with listener: await listener.serve_forever()


async def client(host, local_port=51880, cafile='/etc/teavpn/overlay-tls/cert.pem', remote_port=51880):
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.setblocking(False); udp.bind(('127.0.0.1', local_port))
    while True:
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(host, remote_port, ssl=ssl.create_default_context(cafile=cafile), server_hostname='teavpn-overlay'), 8)
            writer.transport.set_write_buffer_limits(high=131072)
            await bridge(reader, writer, udp, ('127.0.0.1', 51879))
        except (OSError, ValueError, asyncio.TimeoutError) as error:
            print(type(error).__name__, str(error)[:100], flush=True)
        await asyncio.sleep(2)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_subparsers(dest='mode',required=True)
    server_args=modes.add_parser('server')
    server_args.add_argument('--allowed-peer',action='append')
    server_args.add_argument('--tls-dir',default='/etc/teavpn/overlay-tls')
    client_args=modes.add_parser('client')
    client_args.add_argument('host')
    client_args.add_argument('--local-port',type=int,default=51880)
    client_args.add_argument('--remote-port',type=int,default=51880)
    client_args.add_argument('--cafile',default='/etc/teavpn/overlay-tls/cert.pem')
    args=parser.parse_args()
    if args.mode=='client' and not 1<=args.local_port<=65535:parser.error('Invalid local UDP port')
    if args.mode=='client' and not 1<=args.remote_port<=65535:parser.error('Invalid remote TCP port')
    asyncio.run(server(args.allowed_peer,args.tls_dir) if args.mode=='server'
                else client(args.host,args.local_port,args.cafile,args.remote_port))
