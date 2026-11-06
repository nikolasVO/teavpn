#!/usr/bin/env python3
"""Authenticated data-plane probes using the pre-existing service identity; no customer accounts."""
import concurrent.futures,hashlib,json,os,socket,subprocess,sys,tempfile,time
from datetime import datetime,timezone
from pathlib import Path
from pymongo import MongoClient

BRIDGE_HASH='66b0fbba82204266f873efafb04089095e230d334bd382f02512455008c7ca8c'


def probe(outbound):
    with tempfile.TemporaryDirectory(prefix='teavpn-canary-') as temp:
        with socket.socket() as listener:listener.bind(('127.0.0.1',0));port=listener.getsockname()[1]
        config={'log':{'loglevel':'none'},'inbounds':[{'listen':'127.0.0.1','port':port,'protocol':'socks','settings':{'auth':'noauth','udp':False}}],'outbounds':[outbound]}
        candidate=Path(temp)/'config.json';candidate.write_text(json.dumps(config));candidate.chmod(0o600)
        tested=subprocess.run(['/usr/local/bin/xray','run','-test','-config',str(candidate)],capture_output=True,timeout=15)
        if tested.returncode:return {'up':False,'error':'config_validation_failed'}
        child=subprocess.Popen(['/usr/local/bin/xray','run','-config',str(candidate)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(30):
                try:
                    with socket.create_connection(('127.0.0.1',port),timeout=.2):break
                except OSError:time.sleep(.1)
            started=time.monotonic()
            response=subprocess.run(['curl','-fsS','--max-time','18','--connect-timeout','10','--socks5-hostname','127.0.0.1:'+str(port),'https://www.cloudflare.com/cdn-cgi/trace'],capture_output=True,text=True,timeout=22)
            fields=dict(line.split('=',1) for line in response.stdout.splitlines() if '=' in line)
            if response.returncode or not fields.get('ip'):return {'up':False,'error':'authenticated_data_probe_failed'}
            return {'up':True,'latency_ms':int((time.monotonic()-started)*1000),'egress_ip':fields['ip']}
        finally:
            child.terminate()
            try:child.wait(timeout=5)
            except subprocess.TimeoutExpired:child.kill();child.wait()


def main():
    os.umask(0o077)
    credentials=json.loads(Path('/etc/teavpn/mongo-operator.json').read_text());db=MongoClient(credentials['uri'])[credentials['database']]
    service=next((c for c in db.xray_clients.find({}) if hashlib.sha256(c['uuid'].encode()).hexdigest()==BRIDGE_HASH),None)
    if not service:raise RuntimeError('Existing service identity not found')
    sys.path.insert(0,'/opt/teavpn/current/api')
    from services.subscriptions import build_config
    template=build_config(service)
    candidates=[o for o in template['outbounds'] if o['protocol']=='vless']
    def one(outbound):return outbound['tag'],probe(outbound)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as workers:results=dict(workers.map(one,candidates))
    status={'checked_at':datetime.now(timezone.utc).isoformat(),'kind':'authenticated_tunnel','channels':results,'up':all(r['up'] for r in results.values())}
    db.release_checks.update_one({'id':'data-plane-canary'},{'$set':status},upsert=True)
    Path('/var/lib/teavpn').mkdir(mode=0o750,parents=True,exist_ok=True)
    Path('/var/lib/teavpn/canary.json').write_text(json.dumps(status,indent=2))
    print(json.dumps(status))
    if not status['up']:raise SystemExit(1)

if __name__=='__main__':main()
