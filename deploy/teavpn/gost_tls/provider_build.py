"""Build the provider after the expensive OpenSSL layer has been cached."""
from pathlib import Path
import subprocess


def build():
    engine = Path('/build/engine')
    subprocess.run(['cmake', '-S', str(engine), '-B', str(engine / '_build'),
                    '-DOPENSSL_ROOT_DIR=/opt/gost', '-DCMAKE_INSTALL_PREFIX=/opt/gost',
                    '-DCMAKE_INSTALL_LIBDIR=lib', '-DCMAKE_BUILD_TYPE=Release',
                    '-DOPENSSL_ENGINES_DIR=/opt/gost/lib/engines-3',
                    '-DTLS13_PATCHED_OPENSSL=1', '-DGOST_BUILD_ENGINE=OFF', '-DGOST_BUILD_PROVIDER=ON'], check=True)
    subprocess.run(['cmake', '--build', str(engine / '_build'), '--target', 'gost_prov', '-j4'], check=True)
    target = Path('/opt/gost/lib/ossl-modules/gostprov.so')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes((engine / '_build/bin/gostprov.so').read_bytes())
    Path('/opt/gost/openssl.cnf').write_text('''config_diagnostics = 1
openssl_conf = initialization
[initialization]
providers = providers
[providers]
default = default_section
gostprov = gost_section
[default_section]
activate = 1
[gost_section]
module = /opt/gost/lib/ossl-modules/gostprov.so
activate = 1
''')
    Path('/opt/gost/release.json').write_text(Path('/build/release.json').read_text())


if __name__ == '__main__':
    build()
