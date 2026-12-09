#!/usr/bin/env python3
"""Build the isolated router management API/UI/Station payload, without deploying."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tarfile

import deploy_fleet_release as deployment

ROOT = Path(__file__).resolve().parents[2]


def package(output):
    output = Path(output).resolve()
    if output.exists() or not output.is_relative_to(ROOT / 'artifacts'):
        raise ValueError('Use a new directory under artifacts/')
    subprocess.run(['node', 'build-router-fleet.mjs'], cwd=ROOT / 'production/web', check=True, capture_output=True)
    payload = output / 'payload'
    payload.mkdir(parents=True)
    files = ['api/routes/router_fleet.py', 'api/services/router_fleet.py', 'api/services/router_ota.py',
             'api/services/router_support.py', 'api/services/router_installation.py']
    for name in files:
        target = payload/name; target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT/'production'/name, target)
    shutil.copytree(ROOT/'production/web/build-router-fleet/payload/web', payload/'web')
    spec = importlib.util.spec_from_file_location('station_packager', ROOT/'routers/station/package_station.py')
    station = importlib.util.module_from_spec(spec); spec.loader.exec_module(station)
    tools = payload/'web/router-tools'; station.package(tools)
    source = (ROOT/'production/web/router-fleet-navigation.js').read_bytes()
    (tools/('fleet-navigation-'+hashlib.sha256(source).hexdigest()[:16]+'.js')).write_bytes(source)
    deployment.validate_payload(payload)
    hashes = deployment.tree_hashes(payload)
    archive = output/'router-management.tar.gz'
    with tarfile.open(archive, 'w:gz') as tar:
        for path in sorted(hashes): tar.add(payload/path, arcname=path, recursive=False)
    receipt = {'payload':str(payload), 'archive':str(archive), 'sha256':deployment.sha(archive), 'files':hashes, 'deployed':False}
    (output/'manifest.json').write_text(json.dumps(receipt, indent=2)+'\n')
    return {key:value for key,value in receipt.items() if key != 'files'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--output',required=True)
    print(json.dumps(package(parser.parse_args().output)))
