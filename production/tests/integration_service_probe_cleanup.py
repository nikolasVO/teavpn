"""Opt-in Linux root regression: pidfd cleanup and worker-lock symlink refusal."""
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import tempfile
import time

from service_probe import daemon
from service_probe.namespace import RUNTIME,signal_namespace_member


def main():
    assert os.environ.get('TEAVPN_BROWSER_FIXTURE')=='1' and os.geteuid()==0
    name='tvprobe-'+secrets.token_hex(12)
    subprocess.run(['/usr/sbin/ip','netns','add',name],check=True)
    inode=Path('/run/netns',name).stat().st_ino
    parent_inode=Path('/proc/self/ns/net').stat().st_ino
    foreign=subprocess.Popen(['/bin/sleep','60'],start_new_session=True)
    own=subprocess.Popen(['/usr/sbin/ip','netns','exec',name,'/bin/sleep','60'],start_new_session=True)
    try:
        deadline=time.monotonic()+3
        while Path('/proc',str(own.pid),'ns/net').stat().st_ino!=inode:
            assert time.monotonic()<deadline;time.sleep(.02)
        assert signal_namespace_member(foreign.pid,inode,signal.SIGTERM) is False
        assert foreign.poll() is None
        assert signal_namespace_member(own.pid,inode,signal.SIGTERM) is True
        assert own.wait(timeout=3)==-signal.SIGTERM
        assert foreign.poll() is None
    finally:
        if own.poll() is None:signal_namespace_member(own.pid,inode,signal.SIGKILL);own.wait(timeout=3)
        signal_namespace_member(foreign.pid,parent_inode,signal.SIGTERM);foreign.wait(timeout=3)
        subprocess.run(['/usr/sbin/ip','netns','delete',name],check=True)
    RUNTIME.mkdir(mode=0o711,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='probe-lock-fixture-') as temporary:
        victim=Path(temporary)/'victim';victim.write_bytes(b'owned sentinel');victim.chmod(0o600)
        lock=RUNTIME/'worker.lock';assert not lock.exists();lock.symlink_to(victim)
        before=victim.stat()
        try:
            sys.argv=['probe-daemon','--config','/nonexistent-owned-fixture.json']
            try:daemon.main()
            except OSError as error:assert error.errno==40
            else:raise AssertionError('Worker lock followed symlink')
            assert victim.read_bytes()==b'owned sentinel'
            assert victim.stat().st_mode==before.st_mode
        finally:lock.unlink()
    assert not Path('/run/netns',name).exists()
    print(json.dumps({'foreign_pid_preserved':True,'owned_pidfd_signal_succeeded':True,
        'worker_lock_symlink_rejected':True,'symlink_victim_bytes_and_mode_unchanged':True,
        'own_namespace_removed':True,'passed':True}))


if __name__=='__main__':main()
