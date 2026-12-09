#!/usr/bin/env python3
"""Build the pinned GOST transport for iPhone/iPad and both simulator architectures."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request

IOS = Path(__file__).resolve().parents[1]
ROOT = IOS.parents[1]
SOURCE = ROOT / 'shared/network/gost-bridge'
WORK = ROOT / 'artifacts/gost-bridge'
sys.path.insert(0, str(SOURCE))
from apple_archive import verify_archive


def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def current(framework):
    record = framework.with_name('TeaGOST-build.json')
    try:
        value = json.loads(record.read_text())
        return (value.get('package_format_version') == 4 and value['source_lock_sha256'] == sha(SOURCE / 'core-lock.json')
                and value['bridge_sha256'] == sha(SOURCE / 'bridge.c')
                and value['header_sha256'] == sha(SOURCE / 'bridge.h')
                and value['builder_sha256'] == sha(SOURCE / 'build.py')
                and value['packager_sha256'] == sha(SOURCE / 'package_apple.py')
                and value['apple_verifier_sha256'] == sha(SOURCE / 'apple_archive.py')
                and all((framework / name).is_file() and sha(framework / name) == digest
                        for name, digest in value['files_sha256'].items()))
    except (OSError, KeyError, ValueError): return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cmake', default='cmake'); parser.add_argument('--jobs', type=int, default=4)
    args = parser.parse_args()
    framework = IOS / 'Vendor/TeaGOST.xcframework'
    if current(framework):
        print('Verified TeaGOST native core from pinned sources'); return
    if not shutil.which(args.cmake):
        raise ValueError('CMake is required to build the pinned GOST core')
    lock = json.loads((SOURCE / 'core-lock.json').read_text())
    archives = WORK / 'sources'; archives.mkdir(parents=True, exist_ok=True)
    for name in ('openssl', 'engine', 'libprov'):
        path = archives / (name + '.tar.gz'); entry = lock[name]
        if path.exists() and sha(path) == entry['sha256']: continue
        project = entry['upstream'].removeprefix('https://github.com/')
        url = f'https://codeload.github.com/{project}/tar.gz/{entry["commit"]}'
        with tempfile.NamedTemporaryFile(dir=archives, delete=False) as output:
            temporary = Path(output.name)
            try:
                size = 0
                with urllib.request.urlopen(url, timeout=60) as response:
                    while True:
                        block = response.read(1048576)
                        if not block: break
                        size += len(block)
                        if size > 80 * 1048576: raise ValueError('Native dependency exceeds size bound')
                        output.write(block)
                output.close()
                if sha(temporary) != entry['sha256']: raise ValueError('Native dependency checksum mismatch')
                temporary.replace(path)
            finally: temporary.unlink(missing_ok=True)
    targets = ['ios-arm64', 'ios-simulator-arm64', 'ios-simulator-x86_64']
    for target in targets:
        work = WORK / target
        record = work / 'build.json'
        if record.exists():
            value = json.loads(record.read_text())
            if (value.get('target') == target and value['source_lock_sha256'] == sha(SOURCE / 'core-lock.json')
                    and all(value['source_sha256'][name] == sha(SOURCE / name) for name in ('bridge.c', 'bridge.h', 'main.c', 'build.py'))
                    and value.get('apple_verifier_sha256') == sha(SOURCE / 'apple_archive.py')
                    and value['artifact_sha256'] == sha(work / 'libTeaGOST.a')):
                verify_archive(work / 'libTeaGOST.a', target)
                continue
        command = [sys.executable, str(SOURCE / 'build.py'), '--target', target, '--archives', str(archives),
                   '--work', str(work), '--cmake', args.cmake, '--jobs', str(args.jobs)]
        if work.exists(): command.append('--resume')
        subprocess.run(command, check=True)
    framework.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=framework.parent) as temp:
        candidate = Path(temp) / framework.name
        subprocess.run([sys.executable, str(SOURCE / 'package_apple.py'), '--device', str(WORK / targets[0]),
            '--simulator', str(WORK / targets[1]), '--simulator', str(WORK / targets[2]), '--output', str(candidate)], check=True)
        if not current(candidate): raise ValueError('Packaged native core failed checksum validation')
        if framework.is_symlink(): raise ValueError('Refusing to replace a symlinked native core')
        if framework.exists(): shutil.rmtree(framework)
        candidate.rename(framework)
        candidate.with_name('TeaGOST-build.json').replace(framework.with_name('TeaGOST-build.json'))
    print('Built and verified TeaGOST for iPhone/iPad and both simulators')


if __name__ == '__main__': main()
