#!/usr/bin/env python3
"""Confirm destination-specific failures before allowing a temporary Russian exit.

Only public HTTPS names from a root allowlist or the existing access log are
considered. HEAD probes pin the same public address on both sides. No URLs,
request bodies, cookies or customer identifiers are persisted by this probe.
"""
import concurrent.futures
import collections
import ipaddress
import json
import os
import re
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from node_control import atomic_json, ACCESS_LINE, ACCESS_LOG

BASE=Path('/etc/teavpn')
STATE=BASE/'ru-fallback-auto.json'
# These destinations measure the foreign route itself. Sending them through RU
# would make a recovered foreign route fail its exit-country canary again.
MONITOR_HOSTS=frozenset({'www.cloudflare.com', 'www.gstatic.com'})


def hostname(value):
    try:value=value.lower().rstrip('.').encode('idna').decode('ascii')
    except (AttributeError,UnicodeError):return None
    if not re.fullmatch(r'(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',value):return None
    return value


def candidates():
    policy=BASE/'ru-fallback-sites.json'
    explicit=json.loads(policy.read_text()).get('domains',[]) if policy.exists() else []
    recent=[]
    if ACCESS_LOG.exists():
        with ACCESS_LOG.open('rb') as stream:
            stream.seek(max(0,ACCESS_LOG.stat().st_size-1048576))
            for line in stream.read().decode('utf-8','replace').splitlines():
                match=ACCESS_LINE.match(line)
                if match and match.groups()[5]=='443':recent.append(match.groups()[4])
    values=[hostname(v) for v in explicit+list(reversed(recent))]
    return list(dict.fromkeys(v for v in values if v and v not in MONITOR_HOSTS))[:32]


def public_address(name):
    # A separate process bounds blocking resolver time.
    code='import socket,json,sys;print(json.dumps(sorted({x[4][0] for x in socket.getaddrinfo(sys.argv[1],443,type=socket.SOCK_STREAM)})))'
    try:
        result=subprocess.run(['/usr/bin/python3','-c',code,name],capture_output=True,text=True,timeout=4,check=True)
        addresses=[ipaddress.ip_address(v) for v in json.loads(result.stdout)]
        if not addresses or any(not a.is_global for a in addresses):return None
        return str(next((a for a in addresses if a.version==4),None)) if any(a.version==4 for a in addresses) else None
    except (OSError,ValueError,subprocess.SubprocessError):return None


def head(name,address,port=None):
    command=['curl','-q','--silent','--head','--output','/dev/null','--write-out','%{http_code}',
             '--connect-timeout','2','--max-time','4','--max-filesize','65536',
             '--proto','=https','--resolve',name+':443:'+address]
    command+=['--proxy','socks5://127.0.0.1:'+str(port),'--noproxy',''] if port else ['--proxy','','--noproxy','*']
    try:
        result=subprocess.run(command+['https://'+name+'/'],capture_output=True,text=True,timeout=6)
        code=int(result.stdout or 0)
        if result.returncode==0 and 200<=code<400:return 'ok'
        if code in (403,451) or result.returncode in (5,6,7,28,35,52,55,56):return 'bad'
    except (OSError,ValueError,subprocess.SubprocessError):pass
    return 'unknown'


def main():
    os.umask(0o077)
    role=json.loads((BASE/'relay-role.json').read_text())
    if role.get('mode')!='ingress':return
    countries=list(role['countries'])
    state=json.loads(STATE.read_text()) if STATE.exists() else {'countries':{},'samples':{},'cursor':0}
    names=candidates()
    if not names:return
    start=state.get('cursor',0)%len(names);chosen=(names+names)[start:start+min(16,len(names))]
    state['cursor']=(start+len(chosen))%len(names)
    current=json.loads(Path('/usr/local/etc/xray/config.json').read_text())
    exits=[o for o in current['outbounds'] if o['tag'].startswith('tea-exit-')]
    ports={};inbounds=[];rules=[]
    for outbound in exits:
        with socket.socket() as listener:listener.bind(('127.0.0.1',0));port=listener.getsockname()[1]
        tag=outbound['tag'];ports[tag]=port
        inbounds.append({'listen':'127.0.0.1','port':port,'tag':tag,'protocol':'socks','settings':{'auth':'noauth','udp':False}})
        rules.append({'type':'field','inboundTag':[tag],'outboundTag':tag})
    with tempfile.TemporaryDirectory(prefix='teavpn-ru-probe-') as temp:
        path=Path(temp)/'xray.json';path.write_text(json.dumps({'log':{'loglevel':'none'},'inbounds':inbounds,'outbounds':exits,'routing':{'rules':rules}}));path.chmod(0o600)
        subprocess.run(['/usr/local/bin/xray','run','-test','-config',str(path)],capture_output=True,check=True,timeout=15)
        process=subprocess.Popen(['/usr/local/bin/xray','run','-config',str(path)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            time.sleep(.3)
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                addresses=dict(zip(chosen,pool.map(public_address,chosen)))
                checks={name:(pool.submit(head,name,address),
                        {tag:pool.submit(head,name,address,port) for tag,port in ports.items()})
                        for name,address in addresses.items() if address}
                observations={name:(direct.result(),{tag:f.result() for tag,f in exits.items()})
                              for name,(direct,exits) in checks.items()}
            for name,(ru,results) in observations.items():
                now=int(time.time())
                for country in countries:
                    probes=[v for tag,v in results.items() if tag.startswith('tea-exit-'+country.lower()+'-')]
                    sample=state.setdefault('samples',{}).setdefault(country,{}).setdefault(name,{'bad':0,'good':0})
                    bad=bool(probes) and all(v=='bad' for v in probes) and ru=='ok'
                    good=bool(probes) and any(v=='ok' for v in probes)
                    sample['bad']=min(3,sample.get('bad',0)+1) if bad else 0
                    sample['good']=min(3,sample.get('good',0)+1) if good else 0
                    enabled=state.setdefault('countries',{}).setdefault(country,{})
                    if sample['bad']>=3:enabled[name]=now+21600
                    if sample['good']>=3:enabled.pop(name,None)
                    sample['checked_at']=now
        finally:
            process.terminate()
            try:process.wait(timeout=5)
            except subprocess.TimeoutExpired:process.kill();process.wait()
    now=int(time.time())
    state['countries']={country:values for country,values in state['countries'].items() if country in countries}
    state['samples']={country:values for country,values in state.get('samples',{}).items() if country in countries}
    for country,values in state['countries'].items():
        state['countries'][country]={name:deadline for name,deadline in values.items() if deadline>now and name in names}
    for country,values in state.get('samples',{}).items():state['samples'][country]={name:sample for name,sample in values.items() if name in names}
    state['updated_at']=now;atomic_json(STATE,state)
    print(json.dumps({'destinations_checked':len(chosen),'temporary_exceptions':sum(len(v) for v in state['countries'].values())}))


if __name__=='__main__':main()
