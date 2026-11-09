"""A native-login update cannot replace unrelated API or legacy website files."""
import importlib
import json
from pathlib import Path
import sys
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'deploy/teavpn'))
deploy=importlib.import_module('deploy_native_google_release')


@pytest.fixture
def payload(tmp_path):
    previous=tmp_path/'previous';source=tmp_path/'payload'
    def put(root,name,value):
        path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(value);return path
    for name in deploy.API:
        if name!=deploy.NEW:put(previous,name,'from .google_auth import router as google_auth_router\n' if name.endswith('__init__.py') else '# previous Google implementation\n')
        put(source,name,'# reviewed Google implementation\n')
    put(source,'api/routes/__init__.py',deploy.patch_routes((previous/'api/routes/__init__.py').read_text()))
    put(source,'web/index.html','new app route');put(source,'web/static/main.js',deploy.base.MARKER.decode())
    def manifest():
        inputs=deploy.base.tree_hashes(source);inputs.pop('manifest.json',None)
        put(source,'manifest.json',json.dumps({'schema':1,'payload':inputs,'baseline':{name:None if name==deploy.NEW else deploy.base.sha(previous/name) for name in deploy.API}}))
    manifest();return previous,source,put,manifest


def test_reviewed_release_is_valid_and_stale_api_is_rejected(payload):
    previous,source,put,_=payload
    assert deploy.NEW in deploy.validate(source,previous)
    put(previous,'api/services/google_auth.py','# edited after audit')
    with pytest.raises(ValueError,match='Live code changed'):deploy.validate(source,previous)


@pytest.mark.parametrize('name',['web/legacy/index.html','web/admin/index.html','api/services/mobile_account.py','web/ACCESS.txt'])
def test_unrelated_and_private_files_are_rejected_even_with_matching_manifest(payload,name):
    previous,source,put,manifest=payload
    put(source,name,'outside this deployment');manifest()
    with pytest.raises(ValueError,match='Unexpected public file'):deploy.validate(source,previous)


def test_unrelated_route_registration_is_rejected(payload):
    previous,source,put,manifest=payload
    put(source,'api/routes/__init__.py',(source/'api/routes/__init__.py').read_text()+'# unrelated edit\n');manifest()
    with pytest.raises(ValueError,match='Unrelated route'):deploy.validate(source,previous)
