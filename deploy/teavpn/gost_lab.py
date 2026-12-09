#!/usr/bin/env python3
"""Build and exercise an experimental GOST carrier without changing TeaVPN routes."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).parent / 'gost_tls'
RELEASE = Path(__file__).with_name('gost-lab-release.json')
WORK = ROOT / 'artifacts/gost-lab'


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(data)
    return digest.hexdigest()


def source_digest():
    digest = hashlib.sha256(RELEASE.read_bytes())
    for name in ('Dockerfile', 'build.py', 'provider_build.py', 'lab.py'):
        digest.update(name.encode() + (SOURCE / name).read_bytes())
    return digest.hexdigest()


def private_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')
    os.replace(temporary, path)


def fetch(name, release):
    path = WORK / (name + '.tar.gz')
    if path.exists():
        if sha256(path) != release[name]['sha256']:
            raise ValueError('Existing dependency hash mismatch: ' + name)
        return path
    entry = release[name]
    project = entry['upstream'].removeprefix('https://github.com/')
    url = f'https://codeload.github.com/{project}/tar.gz/{entry["commit"]}'
    temporary = path.with_suffix('.download')
    try:
        count = 0
        with urllib.request.urlopen(url, timeout=60) as response, temporary.open('xb') as output:
            while True:
                data = response.read(1024 * 1024)
                if not data:
                    break
                count += len(data)
                if count > 80 * 1024 * 1024:
                    raise ValueError('Source archive exceeds size budget')
                output.write(data)
        if sha256(temporary) != entry['sha256']:
            raise ValueError('Downloaded dependency hash mismatch: ' + name)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def validate_xray(path):
    path = path.resolve(strict=True)
    if not path.is_file() or path.stat().st_size > 128 * 1024 * 1024:
        raise ValueError('A bounded Linux amd64 Xray executable is required')
    with path.open('rb') as stream:
        header = stream.read(20)
    if header[:6] != b'\x7fELF\x02\x01' or header[18:20] != b'\x3e\x00':
        raise ValueError('The laboratory requires Linux amd64 Xray, not a macOS executable')
    return path


def prepare(xray):
    xray = validate_xray(xray)
    expected_source_digest = source_digest()
    release = json.loads(RELEASE.read_text())
    context = WORK / 'context'
    context.mkdir(parents=True, exist_ok=True, mode=0o700)
    for name in ('openssl', 'engine', 'libprov'):
        shutil.copyfile(fetch(name, release), context / (name + '.tar.gz'))
    for name in ('Dockerfile', 'build.py', 'provider_build.py', 'lab.py'):
        shutil.copyfile(SOURCE / name, context / name)
    shutil.copyfile(RELEASE, context / 'release.json')
    shutil.copyfile(xray, context / 'xray')
    (context / 'xray').chmod(0o755)
    # This context contains only the explicit laboratory inputs, never a repo COPY.
    (context / '.dockerignore').write_text('*\n!Dockerfile\n!build.py\n!provider_build.py\n!lab.py\n!release.json\n!openssl.tar.gz\n!engine.tar.gz\n!libprov.tar.gz\n!xray\n')
    with (WORK / 'docker-build.log').open('w') as log:
        proc = subprocess.run(['docker', 'build', '--platform', 'linux/amd64', '--progress=plain',
                               '-t', release['image'], str(context)], stdout=log,
                              stderr=subprocess.STDOUT, timeout=1200)
    if proc.returncode:
        raise ValueError('Laboratory image build failed; see artifacts/gost-lab/docker-build.log')
    if source_digest() != expected_source_digest:
        raise ValueError('Laboratory sources changed during build; run prepare again')
    image = subprocess.run(['docker', 'image', 'inspect', '--format', '{{.Id}}', release['image']],
                           capture_output=True, text=True, timeout=15, check=True).stdout.strip()
    settings = {'schema_version': 1, 'role': 'experimental-only', 'image_id': image,
                'source_digest': expected_source_digest, 'xray_sha256': sha256(xray),
                'xray_provenance': 'Explicit operator-supplied executable; hash recorded, not independently authenticated by this lab.'}
    private_json(WORK / 'settings.json', settings)
    return {'prepared': True, 'image_id': image, 'role': 'experimental-only'}


def docker_args(image_id, name, repeats):
    return ['docker', 'run', '--rm', '--name', name, '--platform', 'linux/amd64',
            '--network', 'none', '--read-only', '--cap-drop', 'ALL',
            '--security-opt', 'no-new-privileges', '--pids-limit', '96', '--memory', '512m',
            '--cpus', '2', '--tmpfs', '/tmp:rw,noexec,nosuid,size=32m,mode=1777',
            image_id, '--repeats', str(repeats)]


def selftest(repeats):
    settings = json.loads((WORK / 'settings.json').read_text())
    if settings['source_digest'] != source_digest():
        raise ValueError('Laboratory sources changed; run prepare again')
    name = 'teavpn-gost-lab-' + uuid.uuid4().hex[:12]
    try:
        proc = subprocess.run(docker_args(settings['image_id'], name, repeats), capture_output=True,
                              text=True, timeout=180)
    finally:
        subprocess.run(['docker', 'rm', '-f', name], capture_output=True, timeout=15)
    if len(proc.stdout) > 1024 * 1024:
        raise ValueError('Laboratory report exceeds size budget')
    try:
        report = json.loads(proc.stdout)
    except ValueError:
        raise ValueError('Container produced no valid report; no raw output exported') from None
    if report.get('xray_sha256') != settings['xray_sha256']:
        raise ValueError('Unexpected Xray executable in laboratory report')
    report['image_id'] = settings['image_id']
    report['xray_provenance'] = settings['xray_provenance']
    report['container_exit_code'] = proc.returncode
    path = WORK / 'reports' / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    private_json(path, report)
    return {'report': str(path), 'role': 'experimental-only',
            'passed': report.get('passed') is True and proc.returncode == 0,
            'transfers': len(report.get('observations', [])),
            'verified_transfers': sum(row['passed'] for row in report.get('observations', [])),
            'negative_controls': report.get('negative_controls', {}), 'vless': report.get('vless', []),
            'error': report.get('error'), 'isp_bypass_verified': False, 'certified_product': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='mode', required=True)
    preparation = sub.add_parser('prepare')
    preparation.add_argument('--xray', type=Path, required=True, help='Explicit existing Linux amd64 Xray executable')
    testing = sub.add_parser('selftest')
    testing.add_argument('--repeats', type=int, default=3)
    args = parser.parse_args()
    os.umask(0o077)
    if args.mode == 'selftest' and not 1 <= args.repeats <= 5:
        parser.error('Use 1..5 repeats')
    try:
        result = prepare(args.xray) if args.mode == 'prepare' else selftest(args.repeats)
        print(json.dumps(result, indent=2))
        return 0 if result.get('prepared') or result.get('passed') else 1
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(json.dumps({'error': str(exc) if isinstance(exc, ValueError) else type(exc).__name__}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
