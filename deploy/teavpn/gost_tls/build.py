"""Build pinned, patched upstream dependencies inside the disposable lab image."""
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile


def build():
    root = Path('/build')
    release = json.loads((root / 'release.json').read_text())
    for name in ('openssl', 'engine', 'libprov'):
        archive = root / (name + '.tar.gz')
        if hashlib.sha256(archive.read_bytes()).hexdigest() != release[name]['sha256']:
            raise ValueError('Dependency hash mismatch: ' + name)
        with tarfile.open(archive) as tf:
            for member in tf.getmembers():
                if not (root / member.name).resolve().is_relative_to(root) or member.issym() or member.islnk():
                    raise ValueError('Unsafe source archive')
            tf.extractall(root)
        (root / (name + '-' + release[name]['commit'])).rename(root / name)
    openssl, engine = root / 'openssl', root / 'engine'
    submodule = engine / 'libprov'
    if submodule.exists():
        submodule.rmdir()
    (root / 'libprov').rename(submodule)
    for name in release['patches']:
        subprocess.run(['git', 'apply', '-p2', str(engine / 'patches' / name)], cwd=openssl, check=True)
    subprocess.run(['./Configure', 'shared', 'no-tests', '--prefix=/opt/gost', '--libdir=lib',
                    '-Wl,-rpath,/opt/gost/lib'], cwd=openssl, check=True)
    subprocess.run(['make', '-s', '-j4', 'build_sw'], cwd=openssl, check=True)
    subprocess.run(['make', '-s', 'install_sw'], cwd=openssl, check=True)


if __name__ == '__main__':
    build()
