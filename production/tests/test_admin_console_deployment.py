import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'deploy/teavpn'))
import deploy_admin_office_release as release
import deploy_checked_api_release as checked


def payload(tmp_path):
    names = release.REQUIRED | checked.REQUIRED
    assets = {'web/admin/office/assets/office-' + 'a' * 16 + '.js': b'console.log(1)',
              'web/admin/office/assets/office-' + 'b' * 16 + '.css': b'body{}'}
    for relative in names:
        target = tmp_path / relative; target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('# synthetic source\n')
    for relative, content in assets.items():
        target = tmp_path / relative; target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(content)
    (tmp_path / 'web/admin/office/index.html').write_text('<link rel="stylesheet" href="/' + next(n for n in assets if n.endswith('.css')).removeprefix('web/')
        + '"><script src="/' + next(n for n in assets if n.endswith('.js')).removeprefix('web/') + '"></script>')
    def manifest():
        files = {p.relative_to(tmp_path).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in tmp_path.rglob('*') if p.is_file() and p.name != 'manifest.json'}
        (tmp_path / 'manifest.json').write_text(json.dumps({'schema_version': 1, 'files': files}))
    manifest()
    return tmp_path, manifest


def test_complete_console_payload_is_accepted(tmp_path):
    path, _ = payload(tmp_path)
    assert release.REQUIRED <= release.validate_payload(path)['files'].keys()


def test_missing_api_or_changed_asset_is_rejected(tmp_path):
    path, manifest = payload(tmp_path)
    (path / 'api/services/admin_console/access.py').unlink(); manifest()
    with pytest.raises(ValueError): release.validate_payload(path)


@pytest.mark.parametrize('name', ['api/.env', 'api/private/access.py', 'api/credentials.json', 'web/admin/office/extra.js'])
def test_credentials_private_files_and_extra_web_payload_are_rejected(tmp_path, name):
    path, manifest = payload(tmp_path)
    target = path / name; target.parent.mkdir(parents=True, exist_ok=True); target.write_text('fixture')
    manifest()
    with pytest.raises(ValueError): release.validate_payload(path)
