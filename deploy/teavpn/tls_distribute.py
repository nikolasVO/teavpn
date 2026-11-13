#!/usr/bin/env python3
"""Retry certificate replication using an independently restricted SSH identity."""
import base64,json,subprocess
from pathlib import Path


def target_domains(target, domains):
    selected = target.get('domains', domains) if isinstance(target, dict) else domains
    if (not isinstance(selected, list) or not selected
            or any(not isinstance(domain, str) for domain in selected)
            or len(selected) != len(set(selected)) or not set(selected) <= set(domains)):
        raise ValueError('Invalid target certificate scope')
    return selected


def delivery_warning(output, target):
    try:
        status = json.loads(output)
        error = status.get('mobile_manifest_error')
        if error:
            return {'target': target, 'mobile_manifest_error': error}
    except (ValueError, AttributeError, TypeError):
        pass
    return None


def main():
    config=json.loads(Path('/etc/teavpn/tls-distribution.json').read_text())
    scopes = [target_domains(target, config['domains']) for target in config['targets']]
    bundle={domain:{key:base64.b64encode((Path(config.get('sources',{}).get(domain,'/etc/letsencrypt/live/'+domain))/file).read_bytes()).decode()
                    for key,file in [('fullchain','fullchain.pem'),('privkey','privkey.pem')]}
            for domain in config['domains']}
    encoded=json.dumps(bundle).encode()
    warnings=[]
    if config.get('install_local'):
        local = subprocess.run(['/usr/local/sbin/teavpn-install-tls',','.join(config['domains']),'--no-relay'],
                       input=encoded,capture_output=True,timeout=45,check=True)
        warning = delivery_warning(local.stdout, 'local')
        if warning:warnings.append(warning)
    failed=[]
    for target, scope in zip(config['targets'], scopes):
        host=target['address'] if isinstance(target,dict) else target
        options=['-o','HostKeyAlias='+target['identity']] if isinstance(target,dict) else []
        selected = json.dumps({domain: bundle[domain] for domain in scope}).encode()
        try:
            result=subprocess.run(['ssh','-i','/etc/teavpn/tls-distribution','-o','IdentitiesOnly=yes','-o','BatchMode=yes',
                '-o','ConnectTimeout=8','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile=/etc/teavpn/tls-known-hosts',
                *options,'root@'+host],input=selected,capture_output=True,timeout=45)
        except subprocess.TimeoutExpired:
            failed.append(host)
            continue
        if result.returncode:failed.append(host)
        warning = delivery_warning(result.stdout, host)
        if warning:warnings.append(warning)
    print(json.dumps({'certificate_targets':len(config['targets']),'failed':failed,'warnings':warnings}))
    if failed:raise SystemExit(1)


if __name__=='__main__':main()
