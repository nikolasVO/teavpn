#!/usr/bin/env python3
"""Prepare a local checked-API payload; this command never contacts a server."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile

import deploy_checked_api_release as checked

ROOT = Path(__file__).resolve().parents[2]


def package(output):
    output = Path(output).resolve()
    if output.exists():
        raise ValueError('Choose a new output directory; existing artifacts are never overwritten')
    if output == ROOT or ROOT.is_relative_to(output) or output.is_relative_to(ROOT / 'production'):
        raise ValueError('Use a new artifacts/ directory outside application source')
    subprocess.run(['node', 'build-admin-office.mjs'], cwd=ROOT / 'production/web', check=True, capture_output=True)
    payload = output / 'payload'
    payload.mkdir(parents=True)
    api_root = ROOT / 'production/api'
    inputs = [p for p in api_root.rglob('*.py') if '__pycache__' not in p.parts]
    inputs += [ROOT / 'production' / relative for relative in checked.JSON_FILES]
    for source in inputs:
        if source.is_symlink() or not source.is_file():
            raise ValueError('Only regular API source files can be packaged')
        destination = payload / source.relative_to(ROOT / 'production')
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    build = ROOT / 'production/web/admin-office-build'
    metadata = json.loads((build / 'build-manifest.json').read_text())
    for relative, digest in metadata['files'].items():
        source = build / relative
        if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
            raise ValueError('Administration build changed during packaging')
        destination = payload / 'web/admin/office' / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    files = {path.relative_to(payload).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
             for path in sorted(payload.rglob('*')) if path.is_file()}
    (payload / 'manifest.json').write_text(json.dumps({'schema_version': 1, 'files': files}, indent=2) + '\n')
    checked.validate_payload(payload)
    archive = output / 'admin-office.tar.gz'
    with tarfile.open(archive, 'w:gz') as tar:
        for relative in [*files, 'manifest.json']:
            tar.add(payload / relative, arcname=relative, recursive=False)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (output / 'admin-office.tar.gz.sha256').write_text(digest + '  admin-office.tar.gz\n')
    return {'payload': str(payload), 'archive': str(archive), 'sha256': digest, 'files': len(files),
            'route': '/admin/office/', 'deployed': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    print(json.dumps(package(args.output), ensure_ascii=False))
