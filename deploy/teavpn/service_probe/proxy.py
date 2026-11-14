"""Authenticated loopback CONNECT adapter inside an otherwise empty netns."""
import asyncio
import base64
import hmac
import json
import sys
from urllib.parse import urlsplit

from .broker import read_frame, write_frame
from .guard import MAX_REQUESTS, MAX_STREAMS, Rejected, hostname


async def serve(settings):
    requests = 0
    connections = 0
    tasks = set()
    expected = 'Basic '+base64.b64encode((settings['username']+':'+settings['password']).encode()).decode()
    async def handle(reader, writer):
        nonlocal requests, connections
        task = asyncio.current_task();tasks.add(task)
        peer = None
        async def exchange():
            nonlocal peer, requests
            raw = await reader.readuntil(b'\r\n\r\n')
            if len(raw) > 8192:
                raise Rejected('proxy_header_limit')
            lines = raw.decode('ascii').split('\r\n')
            method, authority, protocol = lines[0].split(' ')
            headers = {}
            for line in lines[1:]:
                if line:
                    key, value = line.split(':', 1)
                    if key.lower() in headers:
                        raise Rejected('duplicate_header')
                    headers[key.lower()] = value.strip()
            if not hmac.compare_digest(headers.get('proxy-authorization', ''), expected):
                writer.write(b'HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm="isolated-probe"\r\nContent-Length: 0\r\n\r\n')
                await writer.drain();return
            requests += 1
            if requests > MAX_REQUESTS or method != 'CONNECT' or protocol not in ('HTTP/1.0','HTTP/1.1'):
                raise Rejected('https_connect_only')
            parsed = urlsplit('//'+authority)
            if parsed.port != 443 or not parsed.hostname or parsed.username or parsed.password:
                raise Rejected('https_connect_only')
            host = hostname(parsed.hostname)
            upstream, peer = await asyncio.open_unix_connection(settings['broker_socket'])
            await write_frame(peer, {'host':host, 'port':443})
            receipt = await read_frame(upstream)
            if receipt.get('connected') is not True:
                raise Rejected('connector_failed')
            writer.write(b'HTTP/1.1 200 Connection Established\r\n\r\n');await writer.drain()
            async def pipe(source, target):
                while body := await source.read(65536):
                    target.write(body);await target.drain()
            streams = [asyncio.create_task(pipe(reader, peer)),asyncio.create_task(pipe(upstream, writer))]
            try:
                done, _ = await asyncio.wait(streams, return_when=asyncio.FIRST_COMPLETED)
                for stream in done:stream.result()
            finally:
                for stream in streams:stream.cancel()
                await asyncio.gather(*streams, return_exceptions=True)
        try:
            connections += 1
            if connections > MAX_REQUESTS*2 or len(tasks) > MAX_STREAMS*2:
                raise Rejected('proxy_connection_limit')
            # wait_for works with the existing production Python 3.10.
            await asyncio.wait_for(exchange(),35)
        except Exception:
            pass
        finally:
            if peer is not None:peer.close()
            writer.close();tasks.discard(task)
    server = await asyncio.start_server(handle, '127.0.0.1', 0, limit=8192)
    print(json.dumps({'port':server.sockets[0].getsockname()[1]}),flush=True)
    try:
        async with server:await server.serve_forever()
    finally:
        for task in tasks:task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def main():
    settings = json.load(sys.stdin)
    asyncio.run(serve(settings))


if __name__ == '__main__':main()
