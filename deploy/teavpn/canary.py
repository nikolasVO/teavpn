#!/usr/bin/env python3
"""Authenticated data-plane probes using the pre-existing service identity; no customer accounts."""
import concurrent.futures,hashlib,json,math,os,re,socket,stat,subprocess,sys,tempfile,time
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path
from pymongo import MongoClient

BRIDGE_HASH='66b0fbba82204266f873efafb04089095e230d334bd382f02512455008c7ca8c'
MOBILE_ENTRIES=Path('/etc/teavpn/mobile-entries.json')
MANAGEMENT={'ru3':'10.76.0.6','ru4':'10.76.0.7'}
FAMILIES={'proxy':'reality','mobile':'xhttp_tls','max':'reality_max'}
HTTPS_TIMING_FIELDS=('tls_ready_after_ms','first_byte_after_ms','request_duration_ms')


def https_timings(trailer):
    """Return HTTP status and allowlisted curl timings, never response contents.

    These are cumulative times from request start, through a local SOCKS proxy.
    In particular, TLS-ready time includes tunnel establishment; it is not an
    isolated TLS handshake duration or a network round-trip measurement.
    Older receipts without timing fields remain usable for authenticated health.
    """
    parts=trailer.split('\t')
    status=parts[0]
    empty=dict.fromkeys(HTTPS_TIMING_FIELDS)
    if len(parts)!=4:return status,empty
    try:
        values=[float(value)*1000 for value in parts[1:]]
    except (ValueError,OverflowError):
        return status,empty
    if (any(not math.isfinite(value) or not 0<=value<=60000 for value in values)
            or values!=sorted(values)):
        return status,empty
    return status,dict(zip(HTTPS_TIMING_FIELDS,(round(value,3) for value in values)))


def probe_measurements(started,requests):
    return {'route_probe_duration_ms':int((time.monotonic()-started)*1000),
            'latency_measurement':'authenticated_route_probe_duration',
            'rtt_ms':None,'https_probes':requests}


def route_identity(tag):
    match=re.fullmatch(r'(proxy|mobile|max)-(ru3|ru4)-(nl|de|ee|pl|lv|gb|fi|sg|kg)',tag or '')
    if not match:raise ValueError('Unexpected canary route')
    return match[1],match[2],match[3].upper()


def _publication_manifest(path):
    # The canary runs as root, but must apply the same publication trust boundary
    # as the API. A disabled receipt needs no transport/credential parsing.
    descriptor=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(descriptor) as stream:
        info=os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid!=0
                or stat.S_IMODE(info.st_mode)&0o022 or not 0<info.st_size<=65536):
            raise ValueError('Untrusted mobile publication receipt')
        value=json.load(stream)
    if (not isinstance(value,dict) or value.get('schema_version')!=1
            or type(value.get('enabled')) is not bool):
        raise ValueError('Invalid mobile publication receipt')
    return value


def published_candidates(template,service,expected,mobile_manifest=None):
    """Probe exactly the baseline routes, plus every attested mobile transport."""
    if not expected or not set(expected)<={'NL','DE','EE','PL','LV','GB','FI','SG','KG'}:
        raise RuntimeError('An explicit current exit allowlist is required')
    baseline=[deepcopy(o) for o in template['outbounds'] if o['protocol']=='vless']
    required={'proxy-'+ingress+'-'+country.lower() for ingress in MANAGEMENT for country in expected}
    if {outbound.get('tag') for outbound in baseline}!=required or len(baseline)!=len(required):
        raise RuntimeError('The public template must contain exactly the current relay routes')
    path=MOBILE_ENTRIES if mobile_manifest is None else Path(mobile_manifest)
    try:
        path.lstat()
    except FileNotFoundError:
        return baseline,{'mobile_publication':'absent'}
    try:
        value=_publication_manifest(path)
        if not value['enabled']:
            return baseline,{'mobile_publication':'disabled'}
        from services.mobile_profiles import build_mobile_config,validate_manifest
        entries=validate_manifest(value)
        expected_added=set()
        for entry in entries:
            for country in entry['countries']:
                if country not in expected:raise ValueError('Published country lacks an exit allowlist')
                suffix=entry['name'].lower()+'-'+country.lower()
                expected_added.add('mobile-'+suffix)
                if entry.get('max_reality_ready') is True:expected_added.add('max-'+suffix)
        # The pre-existing service identity predates client ACK receipts. This
        # in-memory copy is used solely for real authenticated probes; it is
        # never stored and does not grant a customer any new transport.
        probe_service={**service,'relay_ingress_ready':[entry['name'] for entry in entries]}
        # Measure every RU transport independently. A client's emergency
        # balancer must not hide a failed ingress or enter this candidate set.
        probe_template=deepcopy(template)
        probe_template.get('teavpn',{}).pop('resilience',None)
        mobile=build_mobile_config(probe_service,probe_template,entries=value)
        baseline_by_tag={outbound['tag']:outbound for outbound in baseline}
        added=[];seen=set()
        for outbound in mobile['outbounds']:
            if outbound.get('protocol')!='vless':continue
            tag=outbound.get('tag');family,ingress,country=route_identity(tag)
            if country not in expected or tag in seen:
                raise ValueError('Unexpected mobile probe route')
            seen.add(tag)
            canonical=baseline_by_tag['proxy-'+ingress+'-'+country.lower()]
            if family=='proxy':
                if outbound!=canonical:raise ValueError('Canonical fallback changed')
                continue
            peer=outbound['settings']['vnext'][0];source=canonical['settings']['vnext'][0]
            stream=outbound['streamSettings']
            if (peer['address']!=source['address'] or peer['port']!=source['port']
                    or peer['users'][0]['id']!=source['users'][0]['id']):
                raise ValueError('Unexpected mobile probe identity')
            if (family=='mobile' and (stream.get('network')!='xhttp' or stream.get('security')!='tls')
                    or family=='max' and (stream.get('network')!='tcp' or stream.get('security')!='reality')):
                raise ValueError('Unexpected mobile probe transport')
            added.append(deepcopy(outbound))
        if not added or {outbound['tag'] for outbound in added}!=expected_added:
            raise ValueError('Published mobile probe routes are incomplete')
        return baseline+added,{'mobile_publication':'ready'}
    except Exception:
        # Keep checking the established six routes, while making invalid or
        # unreadable publication a visible failure of the overall canary.
        return baseline,{'mobile_publication':'invalid','configuration_error':'mobile_publication_invalid'}


def collect_results(candidates,expected,overlay=False,*,fallbacks=None):
    def one(outbound):
        family,ingress,country=route_identity(outbound['tag'])
        candidate=deepcopy(outbound)
        if overlay:candidate['settings']['vnext'][0]['address']=MANAGEMENT[ingress]
        result=probe(candidate)
        allowed = [country] + list((fallbacks or {}).get(country, []))
        approved = {address for code in allowed for address in expected.get(code, [])}
        if result.get('up') and result.get('egress_ip') not in approved:
            result={**result,'up':False,'error':'unexpected_exit_country'}
        elif result.get('up') and result.get('domain_egress_ip') not in approved:
            result={**result,'up':False,'error':'unexpected_dns_exit_country',
                    'domain_resolution_verified':False,'dns_probe_code':0}
        effective = next((code for code in allowed if result.get('egress_ip') in expected.get(code, [])), None)
        return outbound['tag'],{**result,'transport_family':FAMILIES[family],
            'preferred_country':country, 'effective_country':effective,
            'failover_active': bool(result.get('up') and effective and effective != country)}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as workers:
        return dict(workers.map(one,candidates))


def receipt(results,overlay,publication):
    families={family:sum(row['transport_family']==family for row in results.values())
              for family in FAMILIES.values()}
    return {'checked_at':datetime.now(timezone.utc).isoformat(),'kind':'authenticated_tunnel',
        'probe_transport':'management_overlay' if overlay else 'public_ingress',
        'channels':results,'up':bool(results) and all(row['up'] for row in results.values())
            and not publication.get('configuration_error'),
        'published_route_count':len(results),'verified_route_count':sum(bool(row['up']) for row in results.values()),
        'transport_family_counts':{key:count for key,count in families.items() if count},**publication}


def probe(outbound):
    with tempfile.TemporaryDirectory(prefix='teavpn-canary-') as temp:
        with socket.socket() as listener:listener.bind(('127.0.0.1',0));port=listener.getsockname()[1]
        config={'log':{'loglevel':'none'},'inbounds':[{'listen':'127.0.0.1','port':port,'protocol':'socks','settings':{'auth':'noauth','udp':False}}],'outbounds':[outbound]}
        candidate=Path(temp)/'config.json';candidate.write_text(json.dumps(config));candidate.chmod(0o600)
        tested=subprocess.run(['/usr/local/bin/xray','run','-test','-config',str(candidate)],capture_output=True,timeout=15)
        if tested.returncode:return {'up':False,'error':'config_validation_failed','domain_resolution_verified':False}
        child=subprocess.Popen(['/usr/local/bin/xray','run','-config',str(candidate)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(30):
                try:
                    with socket.create_connection(('127.0.0.1',port),timeout=.2):break
                except OSError:time.sleep(.1)
            started=time.monotonic()
            # A literal public IP cannot be redirected by hostname-specific RU
            # exceptions. This measures the EU tunnel even when the web site
            # used by an earlier probe is legitimately using RU fallback.
            traces=[];requests={}
            for index,(target,destination) in enumerate((('literal_ip','https://1.1.1.1/cdn-cgi/trace'),
                                                ('domain','https://www.cloudflare.com/cdn-cgi/trace'))):
                try:
                    response=subprocess.run(['curl','-fsS','--max-time','18','--connect-timeout','10',
                        '--socks5-hostname','127.0.0.1:'+str(port),'--write-out',
                        '\n%{http_code}\t%{time_appconnect}\t%{time_starttransfer}\t%{time_total}',
                        destination],capture_output=True,text=True,timeout=22)
                    body,_,trailer=response.stdout.rpartition('\n')
                    status,requests[target]=https_timings(trailer)
                    fields=dict(line.split('=',1) for line in body.splitlines() if '=' in line)
                    code=response.returncode
                except subprocess.TimeoutExpired:
                    status='';fields={};code=124
                    requests[target]=dict.fromkeys(HTTPS_TIMING_FIELDS)
                if code or status!='200' or not fields.get('ip'):
                    failure={'up':False,'domain_resolution_verified':False,
                             'error':'authenticated_dns_probe_failed' if index else 'authenticated_data_probe_failed',
                             'dns_probe_code' if index else 'probe_code':code,
                             **probe_measurements(started,requests)}
                    if traces:failure['egress_ip']=traces[0]
                    return failure
                traces.append(fields['ip'])
            metrics=probe_measurements(started,requests)
            # Compatibility alias for existing route selectors. This has always
            # timed both HTTPS checks, never ICMP/TCP RTT; use the named field.
            return {'up':True,'latency_ms':metrics['route_probe_duration_ms'],**metrics,
                    'egress_ip':traces[0],'domain_egress_ip':traces[1],'domain_resolution_verified':True}
        finally:
            child.terminate()
            try:child.wait(timeout=5)
            except subprocess.TimeoutExpired:child.kill();child.wait()


def main():
    os.umask(0o077)
    credentials=json.loads(Path('/etc/teavpn/mongo-operator.json').read_text());db=MongoClient(credentials['uri'])[credentials['database']]
    if '--leader-only' in sys.argv:
        settings=json.loads(Path('/etc/teavpn/controller.json').read_text())
        leader=db.ha_leases.find_one({'_id':'background-tasks','node_id':settings['node_id'],
                                    '$expr':{'$gt':['$expires_at','$$NOW']}})
        if not leader:return
    service=next((c for c in db.xray_clients.find({}) if hashlib.sha256(c['uuid'].encode()).hexdigest()==BRIDGE_HASH),None)
    if not service:raise RuntimeError('Existing service identity not found')
    sys.path.insert(0,'/opt/teavpn/current/api')
    from services.subscriptions import build_config
    template=build_config(service)
    expected_file=Path('/etc/teavpn/relay-expected-exits.json')
    expected=json.loads(expected_file.read_text()) if expected_file.exists() else {}
    settings_file=Path('/etc/teavpn/controller.json')
    settings=json.loads(settings_file.read_text()) if settings_file.exists() else {}
    overlay=settings.get('canary_overlay', settings.get('node_id')=='lv-standby') and '--public' not in sys.argv
    candidates,publication=published_candidates(template,service,expected)
    policy_file=Path('/etc/teavpn/country-failover.json')
    fallbacks={}
    if policy_file.exists():
        policy=_publication_manifest(policy_file)
        if policy['enabled']:
            fallbacks=policy.get('fallbacks',{})
            if (not isinstance(fallbacks,dict) or set(fallbacks)-set(expected)
                    or any(not isinstance(rows,list) or not set(rows)<=set(expected)
                           for rows in fallbacks.values())):
                raise ValueError('Invalid approved country reserves')
    status=receipt(collect_results(candidates,expected,overlay,fallbacks=fallbacks),overlay,publication)
    db.release_checks.update_one({'id':'data-plane-canary'},{'$set':status},upsert=True)
    Path('/var/lib/teavpn').mkdir(mode=0o750,parents=True,exist_ok=True)
    Path('/var/lib/teavpn/canary.json').write_text(json.dumps(status,indent=2))
    print(json.dumps(status))
    if not status['up']:raise SystemExit(1)

if __name__=='__main__':main()
