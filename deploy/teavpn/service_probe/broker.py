"""Private job broker, outside the renderer network namespace."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import stat
import struct
import time

from .guard import (MAX_FRAME, MAX_JOB_BYTES, MAX_REQUESTS, MAX_STREAMS,
                    Rejected, allowed_host, hostname, public_ip)


async def read_frame(reader):
    length = int.from_bytes(await reader.readexactly(4), 'big')
    if not 1 <= length <= MAX_FRAME:
        raise Rejected('frame_limit')
    return json.loads(await reader.readexactly(length))


async def write_frame(writer, value):
    body = json.dumps(value, separators=(',', ':')).encode()
    if not 1 <= len(body) <= MAX_FRAME:
        raise Rejected('frame_limit')
    writer.write(len(body).to_bytes(4, 'big')+body)
    await writer.drain()


async def kill_child(process):
    if process.returncode is None:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            await asyncio.wait_for(process.wait(), 1)
        except asyncio.TimeoutError:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await process.wait()


class SSHConnector:
    """Root-only monitor identity; the server permits only the forced connector."""
    def __init__(self, egress):
        self.egress = egress
        for field in ('identity_file', 'known_hosts_file'):
            path = Path(egress[field])
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
                raise Rejected('unsafe_monitor_ssh_file')
            if field == 'identity_file' and info.st_mode & 0o077:
                raise Rejected('monitor_key_must_be_private')
        if egress.get('approved') is not True or egress.get('user', 'root') != 'root':
            raise Rejected('unapproved_diagnostic_egress')
        # Management addresses may be private, but must be exact root registry IPs.
        import ipaddress
        ipaddress.ip_address(egress['management_host'])
        self.processes = set()

    async def open(self, host, seconds):
        row = self.egress
        command = ['/usr/bin/ssh', '-F', '/dev/null', '-T', '-i', row['identity_file'],
                   '-o', 'IdentitiesOnly=yes', '-o', 'BatchMode=yes',
                   '-o', 'StrictHostKeyChecking=yes', '-o', 'UserKnownHostsFile='+row['known_hosts_file'],
                   '-o', 'HostKeyAlias='+row.get('host_key_alias', row['management_host']),
                   '-o', 'ClearAllForwardings=yes', '-o', 'RequestTTY=no',
                   '-o', 'IdentityAgent=none', '-o', 'ForwardAgent=no',
                   '-o', 'ConnectTimeout=5', '-o', 'ControlMaster=no',
                   '-o', 'ServerAliveInterval=10', '-o', 'ServerAliveCountMax=1',
                   '-p', str(row.get('port', 22)), 'root@'+row['management_host'],
                   'teavpn-service-probe-v1']
        process = await asyncio.create_subprocess_exec(*command, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, start_new_session=True)
        self.processes.add(process)
        try:
            await write_frame(process.stdin, {'host': host, 'port': 443, 'deadline_seconds': min(35, seconds)})
            receipt = await asyncio.wait_for(read_frame(process.stdout), min(8, seconds))
            if receipt.get('connected') is not True:
                raise Rejected('secure_connector_failed')
            public_ip(receipt['validated_ip'])
            return process.stdout, process.stdin, process
        except BaseException:
            await kill_child(process)
            self.processes.discard(process)
            raise

    async def finish(self, handle):
        await kill_child(handle)
        self.processes.discard(handle)

    async def close(self):
        await asyncio.gather(*(self.finish(process) for process in list(self.processes)))


class Broker:
    def __init__(self, socket_path, connector, allowed_domains, proxy_uid, *, seconds=45):
        self.path = Path(socket_path)
        self.connector = connector
        self.roots = [hostname(value) for value in allowed_domains]
        self.proxy_uid = proxy_uid
        self.deadline = time.monotonic()+seconds
        self.connections = self.bytes = 0
        self.semaphore = asyncio.Semaphore(MAX_STREAMS)
        self.tasks = set()
        self.failures = set()
        self.server = None

    async def start(self):
        self.server = await asyncio.start_unix_server(self.handle, path=str(self.path), limit=MAX_FRAME)
        os.chmod(self.path, 0o600)
        os.chown(self.path, self.proxy_uid, -1)

    async def close(self):
        if self.server:
            self.server.close()
            await self.server.wait_closed()
        for task in list(self.tasks):
            task.cancel()
        await asyncio.gather(*list(self.tasks), return_exceptions=True)
        await self.connector.close()
        self.path.unlink(missing_ok=True)

    async def pipe(self, reader, writer):
        while time.monotonic() < self.deadline:
            body = await reader.read(65536)
            if not body:
                return
            self.bytes += len(body)
            if self.bytes > MAX_JOB_BYTES:
                raise Rejected('job_byte_limit')
            writer.write(body)
            await writer.drain()
        raise Rejected('job_deadline')

    async def handle(self, reader, writer):
        task = asyncio.current_task()
        self.tasks.add(task)
        handle = None
        try:
            transport = writer.get_extra_info('socket')
            if hasattr(socket, 'SO_PEERCRED'):
                _, uid, _ = struct.unpack('3i', transport.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if uid != self.proxy_uid:
                    raise Rejected('unapproved_broker_peer')
            async with self.semaphore:
                self.connections += 1
                if self.connections > MAX_REQUESTS or time.monotonic() >= self.deadline:
                    raise Rejected('job_request_limit')
                request = await asyncio.wait_for(read_frame(reader), 2)
                if set(request) != {'host', 'port'} or request['port'] != 443:
                    raise Rejected('https_connect_only')
                host = hostname(request['host'])
                if not allowed_host(host, self.roots):
                    raise Rejected('unapproved_resource_domain')
                seconds = min(35, self.deadline-time.monotonic())
                upstream, downstream, handle = await asyncio.wait_for(self.connector.open(host, seconds), min(10, seconds))
                await write_frame(writer, {'connected': True})
                streams = [asyncio.create_task(self.pipe(reader, downstream)), asyncio.create_task(self.pipe(upstream, writer))]
                try:
                    done, _ = await asyncio.wait(streams, timeout=max(.1, self.deadline-time.monotonic()), return_when=asyncio.FIRST_COMPLETED)
                    if not done:
                        raise Rejected('job_deadline')
                    for stream in done:
                        stream.result()
                finally:
                    for stream in streams:
                        stream.cancel()
                    await asyncio.gather(*streams, return_exceptions=True)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self.failures.add(str(error) if isinstance(error, Rejected) else 'connector_error')
        finally:
            if handle is not None:
                await self.connector.finish(handle)
            writer.close()
            try:
                await writer.wait_closed()
            except (OSError, ConnectionError):
                pass
            self.tasks.discard(task)


def load_egresses(path):
    source = Path(path)
    info = source.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077:
        raise Rejected('private_egress_registry_required')
    document = json.loads(source.read_text())
    result = {}
    for row in document['egresses']:
        if row['id'] in result:
            raise Rejected('duplicate_egress')
        public_ip(row['expected_exit_ip'])
        if row.get('approved') is not True or row.get('country_code') not in ('RU', 'DE', 'NL', 'PL'):
            raise Rejected('unapproved_diagnostic_egress')
        result[row['id']] = row
    return result
