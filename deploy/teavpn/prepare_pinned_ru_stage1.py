#!/usr/bin/env python3
"""Prepare reviewable stage-1 files offline; never SSH, deploy, enroll or revoke."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'production/api'))
from services.pinned_ru.compiler import compile_gateway
from services.pinned_ru.delivery import CAPABILITIES
from services.pinned_ru.policy import MODE, MIN_CLIENT_VERSION, MIN_ROUTER_VERSION, canonical_bytes, mandatory_domains

CRITICAL = ['core.py', 'engine.py', 'worker.py', 'pinned_ru.py', 'pinned_ru_domains.txt',
            'controller.uc', 'xray-gate.uc', 'xray-launch', 'firewall-hook']


def router_contract(directory):
    return {'policy_schema': 1, 'mode': MODE, 'runtime_files': {
        name: hashlib.sha256((directory/name).read_bytes()).hexdigest() for name in CRITICAL}}


def prepare(output, *, public_key=None, key_id=None, snapshot=None, manifest=None, binary=None):
    output = Path(output)
    if output.exists():
        raise ValueError('Use a new private output directory')
    if bool(snapshot) != bool(manifest):
        raise ValueError('Snapshot and reviewed manifest must be provided together')
    output.mkdir(parents=True, mode=0o700)
    lib = ROOT/'routers/firmware/package/files/usr/lib/teavpn'
    shutil.copytree(ROOT/'production/api/services/pinned_ru', output/'backend/pinned_ru', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(lib, output/'router/usr/lib/teavpn', ignore=shutil.ignore_patterns('__pycache__'))
    contract = router_contract(lib)
    (output/'router/usr/lib/teavpn/pinned_ru_contract.json').write_bytes(canonical_bytes(contract))
    policy = {'schema_version': 1, 'policy_version': 1, 'issued_at': datetime.now(timezone.utc).isoformat(),
        'mode': MODE, 'mandatory_domains': mandatory_domains(), 'min_safe_policy_schema': 1,
        'min_safe_client_version': MIN_CLIENT_VERSION, 'min_safe_router_version': MIN_ROUTER_VERSION, 'capabilities': CAPABILITIES}
    (output/'policy-template.json').write_bytes(canonical_bytes(policy))
    anchors = {}
    if public_key:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        import re
        if not isinstance(key_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', key_id):
            raise ValueError('Explicit public key id required')
        key = serialization.load_pem_public_key(Path(public_key).read_bytes())
        if not isinstance(key, rsa.RSAPublicKey) or key.key_size < 2048:
            raise ValueError('RSA >=2048 public key required')
        anchors[key_id] = base64.b64encode(key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
        keys_dir = output/'router/etc/teavpn/policy-keys'; keys_dir.mkdir(parents=True)
        (keys_dir/(key_id+'.pem')).write_bytes(key.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    (output/'android-assets').mkdir()
    (output/'android-assets/pinned-ru-keys.json').write_bytes(canonical_bytes(anchors))
    checked = False
    if snapshot:
        source = json.loads(Path(snapshot).read_text()); reviewed = json.loads(Path(manifest).read_text())
        config, assignments = compile_gateway(source, reviewed, {p['owner_uuid'] for p in reviewed['profiles']})
        target = output/'gateway-candidate.json'; target.write_bytes(canonical_bytes(config)); target.chmod(0o600)
        (output/'assignments.json').write_bytes(canonical_bytes(assignments)); (output/'assignments.json').chmod(0o600)
        if binary:
            subprocess.run([str(binary), 'run', '-test', '-config', str(target)], capture_output=True, timeout=20, check=True)
            checked = True
    report = {'baseline_commit': 'b5e3ef17c57fadfa1d6330b8329f915d1b8b206e', 'mode': MODE,
        'routing_scope': 'all_public_ru_safe', 'strict_split_supported': False, 'production_ready': False,
        'trust_anchor_prepared': bool(anchors), 'core_config_validated': checked, 'activated': False,
        'required_owner_actions': ['approved_measured_RU_egresses', 'dedicated_strict_process_and_inbound', 'disable_router_flow_offload',
            'owner_signing_and_trust_anchor_build', 'lockdown_device_tests', 'single_accounting_integration', 'pilot_approval']}
    (output/'preparation.json').write_text(json.dumps(report, indent=2)+'\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--public-key', type=Path); parser.add_argument('--key-id')
    parser.add_argument('--snapshot', type=Path); parser.add_argument('--manifest', type=Path)
    parser.add_argument('--xray', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    print(json.dumps(prepare(args.output, public_key=args.public_key, key_id=args.key_id,
        snapshot=args.snapshot, manifest=args.manifest, binary=args.xray)))


if __name__ == '__main__':
    main()
