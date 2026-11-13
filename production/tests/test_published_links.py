import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'deploy/teavpn'))
import migrate_published_links as migration


def test_inline_catalog_preserves_minified_exports_and_other_platforms():
    android = {'file': 'TeaVPN-Android-0.2.2.apk', 'version': '0.2.2', 'bytes': 10, 'sha256': 'old'}
    other = {'file': 'unchanged.zip', 'version': '0.2.1', 'bytes': 20, 'sha256': 'same'}
    original = {'pc': 'https://vpntea.store/downloads/apps/old/', 'qi': {'android': android, 'windows': other}}
    js = "const model=JSON.parse('" + json.dumps(original) + "');"
    new_android = dict(android, file='TeaVPN-Android-0.2.3.apk', version='0.2.3', sha256='new')
    catalog = {'baseUrl': 'https://teavpn.cc/downloads/apps/20261113/', 'artifacts': {'android': new_android, 'windows': other}}
    changed = migration.inline_catalog(js, catalog)
    string_literal = changed.removeprefix('const model=JSON.parse(').removesuffix(');')
    parsed = json.loads(json.loads(string_literal))
    assert parsed == {'pc': catalog['baseUrl'], 'qi': catalog['artifacts']}


def test_publication_keeps_old_js_and_switches_entrypoint(tmp_path):
    root = tmp_path / 'web'
    root.mkdir()
    before = b'const origin="https://vpntea.store";'
    name = 'bridge-' + hashlib.sha256(before).hexdigest()[:16] + '.js'
    (root / name).write_bytes(before)
    (root / 'index.html').write_text('<script src="/' + name + '"></script>')
    (root / 'release.json').write_text(json.dumps({'release': 'old', 'files': {}}))
    result = migration.apply(root, {}, 'new', tmp_path / 'backup')
    target = result['asset_aliases'][name]
    assert (root / name).read_bytes() == before
    assert 'vpntea.store' not in (root / target).read_text()
    assert target in (root / 'index.html').read_text()
    manifest = json.loads((root / 'release.json').read_text())
    assert manifest['files'][target]['sha256'] == migration.digest(root / target)
