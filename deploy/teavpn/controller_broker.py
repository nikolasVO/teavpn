#!/usr/bin/env python3
"""Authenticated local IPC for the fixed root controller, outside API sandbox.

Requests contain an action and optional inventory name only. Customer manifests,
paths, executable names, shell text and credentials are never accepted over IPC.
"""
import json
import os
import pwd
import re
import socket
import socketserver
import selectors
import signal
import tempfile
import time
import stat
import struct
import subprocess
import threading
from pathlib import Path

SOCKET='/run/teavpn-control/control.sock'
ACTIONS={'sync','info','stats','health','domains','drain','strict_health'}
MAX_RESULT=64*1024*1024-128
LIMIT=threading.BoundedSemaphore(4)
API_UID=pwd.getpwnam('teavpn-api').pw_uid


def run_limited(command,output):
    environment={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LANG':'C.UTF-8',
                 'PYTHONNOUSERSITE':'1','PYTHONSAFEPATH':'1'}
    child=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                           start_new_session=True,env=environment)
    errors=bytearray();size=0;deadline=time.monotonic()+420
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(child.stdout,selectors.EVENT_READ,'stdout')
            selector.register(child.stderr,selectors.EVENT_READ,'stderr')
            while selector.get_map():
                remaining=deadline-time.monotonic()
                if remaining<=0:raise TimeoutError('Controller deadline')
                for event,_ in selector.select(min(remaining,1)):
                    block=os.read(event.fileobj.fileno(),65536)
                    if not block:selector.unregister(event.fileobj);continue
                    if event.data=='stdout':
                        size+=len(block)
                        if size>MAX_RESULT:raise ValueError('Controller output limit')
                        output.write(block)
                    else:
                        errors.extend(block)
                        if len(errors)>1048576:raise ValueError('Controller error limit')
        result=child.wait(timeout=max(.1,deadline-time.monotonic()))
        if result:
            path=Path('/var/lib/teavpn-control/last-error')
            path.write_bytes(errors);path.chmod(0o600)
            raise RuntimeError('Controller failed')
    finally:
        try:
            os.killpg(child.pid,signal.SIGKILL)
        except ProcessLookupError:
            pass
        if child.poll() is None:
            child.wait(timeout=5)
        child.stdout.close();child.stderr.close()


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(10)
        _,uid,_=struct.unpack('3i',self.request.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
        if uid not in (0,API_UID):return
        raw=self.rfile.readline(1025)
        try:
            if len(raw)>1024:raise ValueError('Request too large')
            request=json.loads(raw)
            if not isinstance(request,dict) or set(request)-{'action','node'}:raise ValueError('Invalid fields')
            action=request.get('action');node=request.get('node')
            if action not in ACTIONS:raise ValueError('Invalid action')
            if node is not None and (not isinstance(node,str) or not re.fullmatch(r'[A-Z][A-Z0-9]{0,15}',node)):raise ValueError('Invalid node')
            command=['/usr/local/sbin/teavpn-xray-control',action]+([node] if node is not None else [])
            with tempfile.TemporaryFile() as output:
                run_limited(command,output)
                self.request.settimeout(30)
                self.wfile.write(b'{"ok":true,"result":')
                output.seek(0)
                while True:
                    block=output.read(65536)
                    if not block:break
                    self.wfile.write(block)
                self.wfile.write(b'}')
            return
        except Exception as error:
            response={'ok':False,'error':type(error).__name__}
        self.request.settimeout(30)
        self.wfile.write(json.dumps(response).encode())


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads=True
    def process_request(self,request,address):
        if not LIMIT.acquire(blocking=False):request.close();return
        try:super().process_request(request,address)
        except BaseException:LIMIT.release();raise
    def process_request_thread(self,request,address):
        try:super().process_request_thread(request,address)
        finally:LIMIT.release()


def main():
    os.umask(0o077)
    path=Path(SOCKET)
    if path.exists():
        info=path.lstat()
        if info.st_uid or not stat.S_ISSOCK(info.st_mode):raise RuntimeError('Unexpected socket path')
        path.unlink()
    with Server(SOCKET,Handler) as server:
        path.chmod(0o660)
        server.serve_forever()


if __name__=='__main__':main()
