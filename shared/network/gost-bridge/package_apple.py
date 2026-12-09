#!/usr/bin/env python3
"""Package verified device/simulator archives as an ignored TeaGOST XCFramework."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from apple_archive import verify_archive

SOURCE = Path(__file__).resolve().parent


def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device', type=Path, required=True)
    parser.add_argument('--simulator', type=Path, action='append', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    inputs = [args.device, *args.simulator]
    for path in inputs:
        build = json.loads((path / 'build.json').read_text())
        if (build['source_lock_sha256'] != sha(SOURCE / 'core-lock.json') or not build['provider_builtin']
                or build['artifact_sha256'] != sha(path / 'libTeaGOST.a')
                or any(build['source_sha256'][name] != sha(SOURCE / name) for name in ('bridge.c', 'bridge.h', 'main.c', 'build.py'))):
            raise ValueError('Apple archive differs from the current locked transport sources')
        verify_archive(path / 'libTeaGOST.a', build['target'])
    if json.loads((args.device / 'build.json').read_text())['target'] != 'ios-arm64':
        raise ValueError('Expected iPhone arm64 archive')
    if any(not json.loads((path / 'build.json').read_text())['target'].startswith('ios-simulator-') for path in args.simulator):
        raise ValueError('Expected simulator archives')
    args.output.parent.mkdir(exist_ok=True, parents=True)
    if args.output.exists(): raise ValueError('Refusing to overwrite an existing XCFramework')
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp); headers = work / 'Headers'; module = headers / 'TeaGOST'; module.mkdir(parents=True)
        shutil.copyfile(SOURCE / 'bridge.h', module / 'bridge.h')
        (module / 'module.modulemap').write_text('module TeaGOST { header "bridge.h" export * }\n')
        simulator = work / 'libTeaGOST.a'
        if len(args.simulator) == 1: shutil.copyfile(args.simulator[0] / 'libTeaGOST.a', simulator)
        else: subprocess.run(['xcrun', 'lipo', '-create', *[str(p / 'libTeaGOST.a') for p in args.simulator], '-output', str(simulator)], check=True)
        subprocess.run(['xcodebuild', '-create-xcframework', '-library', str((args.device / 'libTeaGOST.a').resolve()),
                        '-headers', str(headers), '-library', str(simulator), '-headers', str(headers),
                        '-output', str(args.output.resolve())], check=True)
    lock = {'package_format_version': 4, 'source_lock_sha256': sha(SOURCE / 'core-lock.json'),
            'bridge_sha256': sha(SOURCE / 'bridge.c'), 'header_sha256': sha(SOURCE / 'bridge.h'),
            'builder_sha256': sha(SOURCE / 'build.py'), 'packager_sha256': sha(SOURCE / 'package_apple.py'),
            'apple_verifier_sha256': sha(SOURCE / 'apple_archive.py'),
            'files_sha256': {str(p.relative_to(args.output)): sha(p) for p in args.output.rglob('*') if p.is_file()}}
    args.output.with_name('TeaGOST-build.json').write_text(json.dumps(lock, indent=2) + '\n')


if __name__ == '__main__': main()
