#!/usr/bin/env python3
"""Loopback-only TCP bridge to the two authenticated TeaVPN application hosts.

Client TLS remains end to end. Independent HTTPS readiness probes select a host
with majority database access, without relying on public DNS convergence.
"""
import asyncio
import json
import ssl

TARGETS=[('193.106.175.36','ru-primary'),('10.79.0.12','lv2-standby')]
health={host:False for host,_ in TARGETS}
active=0


async def ready(host,node):
    writer=None
    try:
        reader,writer=await asyncio.wait_for(asyncio.open_connection(
            host,443,ssl=ssl.create_default_context(),server_hostname='teavpn.cc'),3)
        writer.write(b'GET /api/ready HTTP/1.1\r\nHost: teavpn.cc\r\nConnection: close\r\n\r\n')
        await writer.drain()
        response=await asyncio.wait_for(reader.read(65536),6)
        # A response can span multiple TLS records.
        while len(response)<65536:
            block=await asyncio.wait_for(reader.read(65536-len(response)),2)
            if not block:break
            response+=block
        header,body=response.split(b'\r\n\r\n',1)
        value=json.loads(body)
        return header.split(b'\r\n',1)[0].split()[1]==b'200' and value.get('ok') is True and value.get('node_id')==node
    except (OSError,ValueError,IndexError,asyncio.TimeoutError):return False
    finally:
        if writer:
            writer.close()
            try:await writer.wait_closed()
            except OSError:pass


async def refresh():
    values=await asyncio.gather(*(ready(host,node) for host,node in TARGETS))
    health.update({host:state for (host,_),state in zip(TARGETS,values)})


async def monitor():
    while True:
        await refresh();await asyncio.sleep(5)


async def handle(reader,writer,port):
    global active
    if active>=512:writer.close();return
    active+=1;remote_writer=None;tasks=[]
    try:
        for host,_ in TARGETS:
            if not health[host]:continue
            try:
                remote_reader,remote_writer=await asyncio.wait_for(asyncio.open_connection(host,port),3)
                break
            except (OSError,asyncio.TimeoutError):continue
        if remote_writer is None:return
        async def pump(source,destination):
            while True:
                data=await asyncio.wait_for(source.read(65536),3600)
                if not data:return
                destination.write(data);await asyncio.wait_for(destination.drain(),30)
        tasks=[asyncio.create_task(pump(reader,remote_writer)),asyncio.create_task(pump(remote_reader,writer))]
        await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        for stream in [writer,remote_writer]:
            if stream:
                stream.close()
                try:await stream.wait_closed()
                except OSError:pass
        active-=1


async def main():
    await refresh()
    servers=[await asyncio.start_server(lambda r,w:handle(r,w,443),'127.0.0.1',18443,limit=131072),
             await asyncio.start_server(lambda r,w:handle(r,w,80),'127.0.0.1',18080,limit=131072)]
    await asyncio.gather(monitor(),*(server.serve_forever() for server in servers))


if __name__=='__main__':asyncio.run(main())
