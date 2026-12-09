"""Public release boundaries: no key material, unrelated build replacement or overwrite."""
from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat

import pytest

ROOT = Path(__file__).resolve().parents[2]


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'deploy/teavpn' / (name + '.py'))
    value = importlib.util.module_from_spec(spec); spec.loader.exec_module(value)
    return value


publisher = module('publish_android_release')
echo = module('install_probe_observation')
CERTIFICATE = '2f10e06c88a0c2aeeb56930c65ed22e96c7bfd5330afe9716a569e3705dfb16b'


@pytest.fixture
def prepared(tmp_path):
    downloads = tmp_path / 'downloads'; old = downloads / '20261113'; old.mkdir(parents=True)
    payload = tmp_path / 'payload'; payload.mkdir()
    artifacts = {}
    for key in ('android', 'windows', 'macIntel', 'macArm', 'linux', 'androidTv', 'webos'):
        name = key + '.bin'; body = ('previous-' + key).encode(); path = old / name; path.write_bytes(body); path.chmod(0o644)
        artifacts[key] = {'file': name, 'bytes': len(body), 'sha256': hashlib.sha256(body).hexdigest(), 'mode': 'demo'}
    previous = {'release': '20261113', 'baseUrl': 'https://teavpn.cc/downloads/apps/20261113/', 'artifacts': artifacts}
    (old / 'manifest.json').write_text(json.dumps(previous))
    catalog = deepcopy(previous); catalog.update(release='20261114', baseUrl='https://teavpn.cc/downloads/apps/20261114/')
    body = b'reviewed-signed-apk-bytes'; (payload / 'TeaVPN-Android-0.2.8.apk').write_bytes(body)
    catalog['artifacts']['android'] = {'file': 'TeaVPN-Android-0.2.8.apk', 'bytes': len(body),
        'sha256': hashlib.sha256(body).hexdigest(), 'certificate_sha256': CERTIFICATE,
        'application_id': 'app.teavpn.android', 'version': '0.2.8', 'version_code': 10}
    (payload / 'README.txt').write_text('Public installation instructions\n')
    (payload / 'manifest.json').write_text(json.dumps(catalog))
    (payload / 'publication-plan.json').write_text(json.dumps({'previous': previous, 'catalog': catalog}))
    (payload / 'SHA256SUMS').write_text(''.join(f'{v["sha256"]}  {v["file"]}\n' for v in catalog['artifacts'].values())
        + publisher.digest(payload / 'README.txt') + '  README.txt\n')
    return payload, downloads, old


def test_verified_publish_preserves_old_builds_and_does_not_publish_control_plan(prepared):
    payload, downloads, old = prepared
    before = {path.name: path.read_bytes() for path in old.iterdir()}
    previous_umask = os.umask(0o077)
    try: result = publisher.publish(payload, downloads, CERTIFICATE)
    finally: os.umask(previous_umask)
    assert result['passed'] and result['artifacts_verified'] == 7
    assert result['website_switch_performed'] is False
    target = downloads / '20261114'
    assert not (target / 'publication-plan.json').exists()
    assert stat.S_IMODE(target.stat().st_mode) == 0o755
    assert stat.S_IMODE((target / 'TeaVPN-Android-0.2.8.apk').stat().st_mode) == 0o644
    assert {path.name: path.read_bytes() for path in old.iterdir()} == before
    assert (target / 'windows.bin').stat().st_ino == (old / 'windows.bin').stat().st_ino


@pytest.mark.parametrize('failure', ['certificate', 'legacy-digest', 'legacy-manifest', 'existing-release'])
def test_publication_rejects_unreviewed_state_without_exposing_a_new_release(prepared, failure):
    payload, downloads, old = prepared
    expected = CERTIFICATE
    if failure == 'certificate': expected = 'a' * 64
    if failure == 'legacy-digest': (old / 'windows.bin').write_bytes(b'unreviewed')
    if failure == 'legacy-manifest': (old / 'manifest.json').write_text('{}')
    if failure == 'existing-release':
        existing = downloads / '20261114'; existing.mkdir(); (existing / 'unrelated').write_text('preserve')
    with pytest.raises(ValueError): publisher.publish(payload, downloads, expected)
    if failure == 'existing-release': assert (downloads / '20261114/unrelated').read_text() == 'preserve'
    else: assert not (downloads / '20261114').exists()
    assert not list(downloads.glob('.android-stage-*'))


def test_echo_patch_is_limited_to_the_canonical_virtual_host():
    source = 'server {\n    server_name teavpn.cc;\n}\nserver {\n    server_name www.teavpn.cc;\n}\n'
    changed = echo.patch_config(source)
    assert changed.replace('    include ' + str(echo.SNIPPET) + ';\n', '') == source
    assert changed.count(str(echo.SNIPPET)) == 1
    with pytest.raises(ValueError): echo.patch_config(changed)
    with pytest.raises(ValueError): echo.patch_config(source.replace('teavpn.cc;', 'retired.invalid;'))
