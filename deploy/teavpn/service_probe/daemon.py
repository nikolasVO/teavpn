"""Single central worker; Mongo coordination stays outside every browser netns."""
import argparse
import asyncio
import fcntl
import importlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import signal
import stat
import sys

from .broker import load_egresses
from .guard import Rejected
from .namespace import RUNTIME,cleanup_stopped_jobs
from .profiles import load_profiles
from .worker import probe


def private_json(path):
    source=Path(path);info=source.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o077:
        raise Rejected('private_worker_configuration_required')
    return json.loads(source.read_text())


def backend_module(api_path):
    """Load the pure queue package without services/__init__'s web server imports."""
    package=Path(api_path)/'services/pinned_ru'
    name='teavpn_probe_backend'
    spec=importlib.util.spec_from_file_location(name,package/'__init__.py',
        submodule_search_locations=[str(package)])
    module=importlib.util.module_from_spec(spec)
    sys.modules[name]=module
    spec.loader.exec_module(module)
    return importlib.import_module(name+'.service_monitor')


async def run(settings,*,once=False):
    from motor.motor_asyncio import AsyncIOMotorClient
    backend=backend_module(settings['api_package_path'])
    claim_job,complete_job,heartbeat_job,worker_heartbeat,ensure_indexes=(
        getattr(backend,name) for name in ('claim_job','complete_job','heartbeat_job','worker_heartbeat','ensure_indexes'))
    if importlib.metadata.version('playwright')!='1.64.1':raise Rejected('unreviewed_playwright_version')
    if settings['observation_url']!='https://teavpn.cc/api/pinned-ru/egress-observation':
        raise Rejected('controlled_observation_endpoint_required')
    registry=Path(settings['profiles_file']).lstat()
    if registry.st_uid!=0:
        raise Rejected('profile_registry_must_be_root_owned')
    stopping=asyncio.Event()
    loop=asyncio.get_running_loop()
    for value in (signal.SIGTERM,signal.SIGINT):loop.add_signal_handler(value,stopping.set)
    credentials=private_json(settings['mongo_operator_file'])
    connection=AsyncIOMotorClient(credentials['uri'],serverSelectionTimeoutMS=5000,socketTimeoutMS=5000)
    db=connection[credentials['database']]
    await ensure_indexes(db)
    worker_id=settings['worker_id']
    egresses=load_egresses(settings['egress_registry_file'])
    metadata=[{'id':row['id'],'approved':True,'role':'RU' if row['country_code']=='RU' else 'FOREIGN',
               'country_code':row['country_code'],'approved_exit_ips':[row['expected_exit_ip']]} for row in egresses.values()]
    try:
        await cleanup_stopped_jobs()
        while not stopping.is_set():
            profiles=load_profiles(settings['profiles_file'])
            await worker_heartbeat(db,worker_id,browser_version='playwright-1.64.1',egresses=metadata,
                capabilities=['chromium','loopback-only-netns','remote-public-dns-pin','controlled-exit-ip'])
            job=await claim_job(db,worker_id,lease_seconds=120)
            if job is None:
                if once:return
                try:await asyncio.wait_for(stopping.wait(),5)
                except asyncio.TimeoutError:pass
                continue
            profile=profiles[job['service_id']];egress=egresses[job['egress_id']]
            if (profile['revision']!=job['profile_revision'] or profile['scenario_id']!=job['scenario_id']
                    or egress['expected_exit_ip']!=job['expected_exit_ip']):
                raise Rejected('claimed_job_registry_changed')
            task=asyncio.create_task(probe(profile,egress,settings))
            try:
                while not task.done():
                    done,_=await asyncio.wait([task],timeout=20)
                    if not done and not await heartbeat_job(db,job['_id'],worker_id,job['lease_token']):
                        task.cancel();await asyncio.gather(task,return_exceptions=True)
                        raise Rejected('worker_lease_lost')
                result=await task
                await complete_job(db,job,result,job['lease_token'])
                print(json.dumps({'service_id':job['service_id'],'egress_id':job['egress_id'],
                    'status':result['status'],'egress_verified':result['egress_verified'],'reason':result['reason']}),flush=True)
            finally:
                if not task.done():task.cancel();await asyncio.gather(task,return_exceptions=True)
            if once:return
    finally:
        connection.close()


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',default='/etc/teavpn/service-probes/worker.json')
    parser.add_argument('--once',action='store_true')
    parser.add_argument('--cleanup',action='store_true')
    args=parser.parse_args()
    if args.cleanup:
        asyncio.run(cleanup_stopped_jobs());return
    if not RUNTIME.exists():
        RUNTIME.mkdir(mode=0o711);RUNTIME.chmod(0o711)
    info=RUNTIME.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
        raise Rejected('unsafe_supervisor_runtime')
    descriptor=os.open(RUNTIME/'worker.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    with os.fdopen(descriptor,'a') as lock:
        info=os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o077:
            raise Rejected('unsafe_worker_lock')
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        asyncio.run(run(private_json(args.config),once=args.once))


if __name__=='__main__':main()
