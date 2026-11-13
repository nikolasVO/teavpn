"""The mobile HTTPS front accepts a valid cross-signed application chain."""
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import re
import subprocess

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('mobile_ingress_front', ROOT / 'deploy/teavpn/mobile_ingress.py')
mobile = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mobile)


def test_verified_application_proxy_accepts_two_intermediates(tmp_path):
    config = mobile.nginx_config()
    assert 'proxy_ssl_verify on;' in config
    assert 'proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;' in config
    depth = int(re.search(r'proxy_ssl_verify_depth\s+(\d+);', config)[1])
    now = datetime.now(timezone.utc)
    chain = []
    for index in range(4):
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'teavpn.cc' if index == 3 else 'synthetic-issuer-' + str(index))])
        issuer, signing_key = (chain[-1][0].subject, chain[-1][1]) if chain else (name, key)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(issuer)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=1))
                .add_extension(x509.BasicConstraints(ca=index != 3, path_length=None), critical=True)
                .sign(signing_key, hashes.SHA256()))
        chain.append((cert, key))
    root, intermediates, leaf = tmp_path/'root.pem', tmp_path/'intermediates.pem', tmp_path/'leaf.pem'
    root.write_bytes(chain[0][0].public_bytes(serialization.Encoding.PEM))
    intermediates.write_bytes(b''.join(cert.public_bytes(serialization.Encoding.PEM) for cert, _ in chain[1:3]))
    leaf.write_bytes(chain[3][0].public_bytes(serialization.Encoding.PEM))
    command = ['openssl', 'verify', '-CAfile', str(root), '-untrusted', str(intermediates), '-verify_depth']
    # Nginx's implicit depth of one caused the real upstream 502 despite a
    # trusted issuer and matching hostname. Verification must stay enabled.
    assert subprocess.run(command + ['1', str(leaf)], capture_output=True).returncode != 0
    assert subprocess.run(command + [str(depth), str(leaf)], capture_output=True).returncode == 0
