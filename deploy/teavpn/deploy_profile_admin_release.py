#!/usr/bin/env python3
"""Deploy only profile authorization and its additive page with checked rollback.

Run alongside deploy_checked_api_release.py. The existing release is cloned;
its storefront, SPA, configuration, accounts and billing are preserved.
"""
from html.parser import HTMLParser
from pathlib import Path
import re

import deploy_checked_api_release as base

API = {'api/core/dependencies.py', 'api/routes/xray.py',
       'api/services/manual_profiles.py', 'api/services/provisioning.py'}
INDEX = 'web/admin/profiles/index.html'
ASSET = re.compile(r'web/admin/profiles/assets/profiles-([0-9a-f]{16})\.(js|css)')
ORIGINAL_CHECK = base.check_api


def validate_payload(payload):
    payload = Path(payload)
    if payload.is_symlink() or not payload.is_dir():
        raise ValueError('A real payload directory is required')
    actual = base.tree(payload)
    if any('link' in value for value in actual.values()) or 'manifest.json' not in actual:
        raise ValueError('A manifest and regular payload files are required')
    manifest = base.strict_json((payload / 'manifest.json').read_text())
    if set(manifest) != {'schema_version', 'files'} or type(manifest['schema_version']) is not int or manifest['schema_version'] != 1:
        raise ValueError('Unexpected profile manifest schema')
    files = manifest['files']
    if not isinstance(files, dict) or actual.keys() != files.keys() | {'manifest.json'}:
        raise ValueError('Manifest differs from payload')
    assets = set(files) - API - {INDEX}
    if not API | {INDEX} <= files.keys() or len(assets) != 2 or any(not ASSET.fullmatch(name) for name in assets):
        raise ValueError('Only profile API files and the complete profile sidecar are accepted')
    if {Path(name).suffix for name in assets} != {'.js', '.css'}:
        raise ValueError('Exactly one JS and CSS asset required')
    for name, digest in files.items():
        if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest) or actual[name]['sha256'] != digest:
            raise ValueError('Payload digest mismatch')
        if (payload / name).stat().st_size > 1000000:
            raise ValueError('Profile payload file too large')
        if name in assets and ASSET.fullmatch(name)[1] != digest[:16]:
            raise ValueError('Asset fingerprint differs from its content')
    class References(HTMLParser):
        def __init__(self):
            super().__init__()
            self.urls = []
        def handle_starttag(self, tag, attrs):
            self.urls.extend(value for name, value in attrs if name in {'src', 'href'})
    parser = References()
    parser.feed((payload / INDEX).read_text())
    if len(parser.urls) != 3 or set(parser.urls) != {'/'} | {'/' + name.removeprefix('web/') for name in assets}:
        raise ValueError('Unexpected profile page asset references')
    return {'files': files, 'manifest_sha256': base.digest(payload / 'manifest.json')}


def check_api(address, paths):
    result = ORIGINAL_CHECK(address, paths)
    code, _, _ = base.request(address, '/api/admin/xray/clients')
    if code != 401:
        raise RuntimeError('Profile endpoint authentication failed')
    return {**result, 'profile_auth': True}


def configure():
    base.validate_payload = validate_payload
    base.web_asset = lambda name: bool(ASSET.fullmatch(name))
    base.check_api = check_api


if __name__ == '__main__':
    configure()
    try:
        base.main()
    except Exception as error:
        raise SystemExit(str(error) if isinstance(error, (ValueError, RuntimeError)) else type(error).__name__) from None
