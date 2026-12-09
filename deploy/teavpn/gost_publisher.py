#!/usr/bin/env python3
"""Refresh public GOST readiness for all authorized native mobile profiles."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime,timezone
import hashlib,importlib.util,json,os,select,subprocess,sys,tempfile
from pathlib import Path
from pymongo import MongoClient

DIRECTORY=Path('/etc/teavpn/gost-publisher')
PUBLICATION=Path('/etc/teavpn/gost-entries.json')
SERVICE_HASH='66b0fbba82204266f873efafb04089095e230d334bd382f02512455008c7ca8c'


def atomic(path,value):
    fd,temp=tempfile.mkstemp(dir=path.parent,prefix='.gost-publish-')
    try:
        with os.fdopen(fd,'w') as stream:json.dump(value,stream,indent=2);stream.write('\n');stream.flush();os.fsync(stream.fileno())
        os.chmod(temp,0o644);os.replace(temp,path)
    finally:Path(temp).unlink(missing_ok=True)


def probe(entry,outbound,binary,canary):
    with tempfile.TemporaryDirectory(prefix='teavpn-gost-probe-') as temp:
        ca=Path(temp)/'ca.pem';ca.write_text(entry['server_certificate_pem']);ca.chmod(0o600)
        child=subprocess.Popen([binary,'client','127.0.0.1','0',entry['host'],str(entry['port']),
            'gost.teavpn.cc',str(ca),'-','-','-','90'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            env={**os.environ,'OPENSSL_CONF':'/dev/null','LD_LIBRARY_PATH':''})
        try:
            if not select.select([child.stdout],[],[],5)[0]:return {'up':False,'error':'bridge_start_timeout'}
            ready=json.loads(child.stdout.readline());selected=deepcopy(outbound)
            selected['settings']['vnext'][0].update(address='127.0.0.1',port=ready['port'])
            return canary.probe(selected)
        finally:
            child.terminate()
            try:child.wait(timeout=5)
            except subprocess.TimeoutExpired:child.kill();child.wait()


def main():
    os.umask(0o077)
    plan=json.loads((DIRECTORY/'entries.json').read_text());binary=plan['binary']
    if hashlib.sha256(Path(binary).read_bytes()).hexdigest()!=plan['executable_sha256']:raise ValueError('Runtime checksum changed')
    cred=json.loads(Path('/etc/teavpn/mongo-operator.json').read_text());client=MongoClient(cred['uri'],serverSelectionTimeoutMS=5000);db=client[cred['database']]
    try:service=next((r for r in db.xray_clients.find({'is_service':True}) if hashlib.sha256(r['uuid'].encode()).hexdigest()==SERVICE_HASH),None)
    finally:client.close()
    if not service:raise RuntimeError('Existing service identity unavailable')
    sys.path.insert(0,'/opt/teavpn/current/api');from services.subscriptions import build_config
    template=build_config(service)
    spec=importlib.util.spec_from_file_location('teavpn_canary','/usr/local/lib/teavpn/canary.py');canary=importlib.util.module_from_spec(spec);spec.loader.exec_module(canary)
    expected=json.loads(Path('/etc/teavpn/relay-expected-exits.json').read_text());policy=json.loads(Path('/etc/teavpn/country-failover.json').read_text())
    country='DE';allowed=[country]+(policy.get('fallbacks',{}).get(country,[]) if policy.get('enabled') is True else [])
    approved={ip for code in allowed for ip in expected.get(code,[])}
    def one(entry):
        outbound=next((o for o in template['outbounds'] if o.get('tag')=='proxy-'+entry['name'].lower()+'-de'),None)
        if not outbound:return entry,{'up':False,'error':'canonical_route_unavailable'}
        try:
            result=probe(entry,outbound,binary,canary)
            result['up']=bool(result.get('up') and result.get('egress_ip') in approved and result.get('domain_egress_ip') in approved)
            if not result['up'] and not result.get('error'):result['error']='unexpected_exit'
            return entry,result
        except (OSError,ValueError,KeyError,subprocess.SubprocessError):return entry,{'up':False,'error':'gost_probe_failed'}
    previous={}
    if PUBLICATION.exists():
        try:previous={row['host']:row for row in json.loads(PUBLICATION.read_text()).get('entries',[])}
        except (ValueError,KeyError,TypeError):pass
    now=datetime.now(timezone.utc);rows=[];results={}
    with ThreadPoolExecutor(max_workers=2) as pool:
        for entry,result in pool.map(one,plan['entries']):
            results[entry['name']]=result
            if result['up']:
                rows.append({**entry,'upstream_port':443,'authenticated_probe_passed':True,'checked_at':now.isoformat()})
            else:
                old=previous.get(entry['host'])
                if old and 0<=(now-datetime.fromisoformat(old['checked_at'])).total_seconds()<=600:rows.append(old)
    document={'schema_version':1,'enabled':bool(rows),'scope':'all_capable_native_mobile_clients','entries':rows}
    atomic(PUBLICATION,document)
    report={'checked_at':now.isoformat(),'results':results,'published_entries':len(rows),'scope':document['scope'],'passed':all(r['up'] for r in results.values())}
    state=Path('/var/lib/teavpn');state.mkdir(exist_ok=True,parents=True);atomic(state/'gost-canary.json',report)
    print(json.dumps(report,indent=2))
    return 0 if report['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
