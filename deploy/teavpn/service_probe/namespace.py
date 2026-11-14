"""Root supervisor: disposable loopback-only netns, distinct proxy/browser UIDs."""
import asyncio
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import signal
import sys
import tempfile
import time

from .broker import Broker, SSHConnector, kill_child
from .guard import Rejected, approved_url

RUNTIME = Path('/run/teavpn-service-probes')
MAX_MEMORY = 768*1024*1024


def signal_namespace_member(pid,inode,sig):
    """Pin the kernel process before rechecking the owned namespace identity."""
    if not hasattr(os,'pidfd_open') or not hasattr(signal,'pidfd_send_signal'):
        raise Rejected('pidfd_cleanup_required')
    descriptor=None
    try:
        descriptor=os.pidfd_open(pid)
        if Path('/proc',str(pid),'ns/net').stat().st_ino!=inode:return False
        signal.pidfd_send_signal(descriptor,sig)
        return True
    except (ProcessLookupError,FileNotFoundError):return False
    finally:
        if descriptor is not None:os.close(descriptor)


def resource_boundary():
    if sys.platform != 'linux' or os.geteuid() != 0:
        raise Rejected('isolated_supervisor_requires_linux_root')
    entry = next(row[3:] for row in Path('/proc/self/cgroup').read_text().splitlines() if row.startswith('0::'))
    directory = Path('/sys/fs/cgroup')/entry.lstrip('/')
    memory = (directory/'memory.max').read_text().strip()
    pids = (directory/'pids.max').read_text().strip()
    quota, period = (directory/'cpu.max').read_text().split()
    if memory == 'max' or int(memory)>MAX_MEMORY or pids=='max' or int(pids)>256 or quota=='max' or int(quota)/int(period)>.4:
        raise Rejected('worker_requires_memory_cpu_task_bounds')


async def command(*arguments, timeout=10):
    process = await asyncio.create_subprocess_exec(*arguments, stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL)
    try:
        output,_ = await asyncio.wait_for(process.communicate(),timeout)
        if process.returncode:
            raise Rejected('namespace_operation_failed')
        return output.decode().strip()
    except BaseException:
        if process.returncode is None:process.kill();await process.wait()
        raise


class IsolatedJob:
    def __init__(self, settings, *, connector_factory=SSHConnector):
        self.settings=settings;self.connector_factory=connector_factory
        self.name='tvprobe-'+secrets.token_hex(12)
        self.directory=RUNTIME/self.name
        self.inode=None;self.children=[];self.broker=None
        self.proxy=pwd.getpwnam(settings.get('proxy_user','teavpn-proxy'))
        self.renderer=pwd.getpwnam(settings.get('renderer_user','teavpn-browser'))
        if len({0,self.proxy.pw_uid,self.renderer.pw_uid})!=3:
            raise Rejected('separate_unprivileged_proxy_and_renderer_users_required')

    def record(self):
        source=Path('/proc/self/stat').read_text().rsplit(')',1)[1].split()[19]
        path=self.directory/'owner.json';temporary=self.directory/'.owner.tmp'
        with temporary.open('w') as stream:
            os.fchmod(stream.fileno(),0o600)
            json.dump({'schema_version':1,'name':self.name,'inode':self.inode,'pid':os.getpid(),'started':source},stream)
            stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,path)

    async def child(self,module,identity,request,environment):
        process=await asyncio.create_subprocess_exec('/usr/sbin/ip','netns','exec',self.name,
            '/usr/bin/setpriv','--reuid',str(identity.pw_uid),'--regid',str(identity.pw_gid),
            '--clear-groups','--bounding-set=-all','--no-new-privs',sys.executable,'-m',module,
            stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL,
            env=environment,start_new_session=True)
        self.children.append(process)
        process.stdin.write(json.dumps(request).encode());await process.stdin.drain();process.stdin.close()
        return process

    async def run(self, profile, egress):
        resource_boundary()
        if not RUNTIME.exists():
            RUNTIME.mkdir(mode=0o711);RUNTIME.chmod(0o711)
        info=RUNTIME.lstat()
        import stat
        if not stat.S_ISDIR(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
            raise Rejected('unsafe_supervisor_runtime')
        self.directory.mkdir(mode=0o711)
        self.directory.chmod(0o711)  # Parent root umask077 must not block child traversal.
        self.record()
        home=self.directory/'browser';home.mkdir(mode=0o700);os.chown(home,self.renderer.pw_uid,self.renderer.pw_gid)
        private=self.directory/'proxy';private.mkdir(mode=0o700);os.chown(private,self.proxy.pw_uid,self.proxy.pw_gid)
        await command('/usr/sbin/ip','netns','add',self.name)
        self.inode=Path('/run/netns',self.name).stat().st_ino
        self.record()
        await command('/usr/sbin/ip','-n',self.name,'link','set','lo','up')
        observation=self.settings['observation_url']
        from urllib.parse import urlsplit
        observation_host=urlsplit(observation).hostname
        approved_url(observation,[observation_host])
        username,password=secrets.token_hex(16),secrets.token_hex(32)
        socket_path=private/'broker.sock'
        self.broker=Broker(socket_path,self.connector_factory(egress),profile['allowed_domains']+[observation_host],self.proxy.pw_uid)
        await self.broker.start()
        source=str(Path(__file__).resolve().parents[1])
        common={'PATH':'/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin','PYTHONPATH':source,
                'PYTHONNOUSERSITE':'1','PYTHONDONTWRITEBYTECODE':'1',
                'PLAYWRIGHT_BROWSERS_PATH':self.settings['browsers_path']}
        proxy=await self.child('service_probe.proxy',self.proxy,
            {'broker_socket':str(socket_path),'username':username,'password':password},
            {**common,'HOME':str(private),'TMPDIR':str(private)})
        readiness=await asyncio.wait_for(proxy.stdout.readline(),5)
        if not readiness or len(readiness)>1024:raise Rejected('isolated_proxy_start_failed')
        receipt=json.loads(readiness);port=receipt['port']
        if set(receipt)!={'port'} or type(port)is not int or not 1<=port<=65535:
            raise Rejected('invalid_isolated_proxy_readiness')
        rendered=await self.child('service_probe.renderer',self.renderer,
            {'namespace_inode':str(self.inode),'profile':profile,'egress_id':egress['id'],
             'expected_exit_ip':egress['expected_exit_ip'],'observation_url':observation,'observation_host':observation_host,
             'proxy_port':port,'proxy_username':username,'proxy_password':password},
            {**common,'HOME':str(home),'TMPDIR':str(home)})
        raw=await asyncio.wait_for(rendered.stdout.read(64_001),45)
        await asyncio.wait_for(rendered.wait(),2)
        if rendered.returncode or len(raw)>64_000:
            raise Rejected('isolated_renderer_failed_or_response_limit')
        result=json.loads(raw)
        result['network_isolation']='loopback_only_netns_private_unix_broker'
        result['transport']='restricted_forced_command_ssh'
        result['broker']={'connections':self.broker.connections,'network_bytes':self.broker.bytes,'failure_codes':sorted(self.broker.failures)}
        if self.broker.failures and result['status']=='AVAILABLE':
            result.update(status='PARTIAL_FAILURE',reason='broker_resource_or_transport_failure',confidence='low',scenario_completed=False)
        return result

    async def close(self):
        if self.broker is not None:await self.broker.close()
        for process in reversed(self.children):await kill_child(process)
        if self.inode is not None:
            path=Path('/run/netns',self.name)
            placeholder = (path.exists() and not path.is_symlink() and path.stat().st_uid==0
                           and path.stat().st_size==0 and path.stat().st_dev==path.parent.stat().st_dev)
            if not path.exists() or (path.stat().st_ino!=self.inode and not placeholder):
                raise Rejected('owned_namespace_identity_changed')
            # Every remaining native child in this newly created namespace is
            # owned by this transaction. Existing VPN processes have another ns.
            def members():
                result=[]
                for item in Path('/proc').iterdir():
                    if item.name.isdigit():
                        try:
                            if (item/'ns/net').stat().st_ino==self.inode:result.append(int(item.name))
                        except (OSError,ProcessLookupError):pass
                return result
            if not hasattr(os,'pidfd_open') or not hasattr(signal,'pidfd_send_signal'):
                raise Rejected('pidfd_cleanup_required')
            for sig in (signal.SIGTERM,signal.SIGKILL):
                for pid in members():
                    signal_namespace_member(pid,self.inode,sig)
                await asyncio.sleep(.15)
            if members():raise Rejected('owned_namespace_process_cleanup_failed')
            if placeholder:path.unlink()
            else:await command('/usr/sbin/ip','netns','delete',self.name)
        if self.directory.exists():
            if self.directory.parent!=RUNTIME or self.directory.is_symlink():raise Rejected('owned_runtime_identity_changed')
            shutil.rmtree(self.directory)


async def cleanup_stopped_jobs():
    """ExecStopPost/startup recovery; only exact root-owned recorded namespaces."""
    import stat
    if os.geteuid()!=0:raise Rejected('root_cleanup_required')
    if not RUNTIME.exists():return
    for directory in RUNTIME.iterdir():
        if not re.fullmatch(r'tvprobe-[0-9a-f]{24}',directory.name):continue
        marker=directory/'owner.json'
        info=marker.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o077:
            raise Rejected('unsafe_cleanup_marker')
        value=json.loads(marker.read_text())
        if value['name']!=directory.name:raise Rejected('cleanup_namespace_mismatch')
        try:
            source=Path('/proc',str(value['pid']),'stat').read_text().rsplit(')',1)[1].split()[19]
            if source==value['started']:continue
        except FileNotFoundError:pass
        manager=object.__new__(IsolatedJob)
        manager.name=value['name'];manager.directory=directory;manager.inode=value['inode'];manager.children=[];manager.broker=None
        if manager.inode is None and Path('/run/netns',manager.name).exists():
            raise Rejected('unrecorded_namespace_requires_operator_review')
        await manager.close()
