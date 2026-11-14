"""Offline candidates preserve live-only source and never bundle private configuration."""
import importlib.util
import json
from pathlib import Path
import sys
import pytest

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('prepare_infrastructure_release',ROOT/'deploy/teavpn/prepare_infrastructure_release.py')
release=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=release;spec.loader.exec_module(release)


def write(root,name,content):
    path=root/name;path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(content);return path

@pytest.fixture
def current(tmp_path):
    root=tmp_path/'current';root.mkdir()
    for relative in release.API_PATCHES:
        source=(ROOT/'production'/relative).read_text()
        for patch in reversed([p for p in release.PATCHES if p.path==relative]):
            assert source.count(patch.after)==1,(relative,patch.function)
            source=source.replace(patch.after,patch.before,1)
        source+='\n\ndef live_only_function():\n    return "preserve synthetic current-specific implementation"\n'
        write(root,relative,source)
    write(root,'api/services/client_template.json','{"legacy_template":"untouched"}\n')
    write(root,'web/index.html','<html>existing legacy admin<body>KEEP-ME</body></html>')
    write(root,'web/static/live-only.js','/* existing app bundle must stay unchanged */')
    write(root,'.env','JWT_SECRET=synthetic-current-private-key\nREALITY_PRIVATE_KEY=synthetic-do-not-publish\n')
    write(root,'private/ACCESS.txt','synthetic-private-access-never-payload')
    return root


def prepare(current,output,**kwargs):
    return release.prepare(current,output,ROOT,**kwargs)


def test_candidate_adds_only_reviewed_hooks_and_sidecar_preserving_private_current(current,tmp_path):
    output=tmp_path/'prepared'
    before={name:path.read_bytes() for name,path in release.safe_tree(current).items()}
    result=prepare(current,output)
    assert result['prepared'] and result['activation_performed'] is False
    assert result['required_routing_flag']=='false'
    for relative,original in before.items():
        assert (current/relative).read_bytes()==original
        target=(output/'candidate'/relative).read_bytes()
        if relative not in release.API_PATCHES:
            assert target==original
        else:
            assert b'live_only_function' in target and b'preserve synthetic current-specific implementation' in target
    payload=release.safe_tree(output/'payload')
    assert 'web/index.html' not in payload and not set(release.API_PATCHES)&set(payload)
    assert any(name.startswith(release.SIDECAR_PREFIX) for name in payload)
    assert not any(release.private_path(name) for name in payload)
    public_artifacts=b''.join(path.read_bytes() for path in payload.values())+(output/'manifest.json').read_bytes()+(output/'patches.json').read_bytes()
    assert b'synthetic-current-private-key' not in public_artifacts
    assert b'synthetic-do-not-publish' not in public_artifacts
    assert b'synthetic-private-access-never-payload' not in public_artifacts
    manifest=json.loads((output/'manifest.json').read_text())
    assert manifest['required_environment']['TEAVPN_ROUTING_POLICIES']=='false'
    assert manifest['payload']=={name:release.sha(path.read_bytes()) for name,path in payload.items()}
    assert (output/'candidate-test.env').read_text()=='TEAVPN_ROUTING_POLICIES=false\nTEAVPN_BACKGROUND_JOBS=false\n'


def test_reviewed_hooks_are_idempotent_and_unknown_function_anchor_rejected(current,tmp_path):
    first=tmp_path/'first';prepare(current,first)
    second=tmp_path/'second';prepare(first/'candidate',second)
    for relative in release.API_PATCHES:
        assert (first/'candidate'/relative).read_bytes()==(second/'candidate'/relative).read_bytes()
    path=current/'api/services/router_devices.py'
    path.write_text(path.read_text().replace('    if country not in countries:\n','    if country not in allowed_countries:\n',1))
    with pytest.raises(ValueError,match='Unknown'):
        prepare(current,tmp_path/'unknown')
    assert not (tmp_path/'unknown').exists()


def test_existing_output_or_divergent_new_namespace_is_never_overwritten(current,tmp_path):
    existing=tmp_path/'existing';existing.mkdir();write(existing,'keep.txt','existing-output')
    with pytest.raises(ValueError,match='must not already exist'):
        prepare(current,existing)
    assert (existing/'keep.txt').read_text()=='existing-output'
    write(current,'api/services/vpn_infrastructure/resolver.py','# divergent live implementation\n')
    with pytest.raises(ValueError,match='collides'):
        prepare(current,tmp_path/'collision')


def test_symlink_sources_and_nested_output_are_rejected(current,tmp_path):
    (current/'unsafe-link').symlink_to(tmp_path)
    with pytest.raises(ValueError,match='Symlinks'):
        prepare(current,tmp_path/'symlink-output')
    (current/'unsafe-link').unlink()
    with pytest.raises(ValueError,match='separate'):
        prepare(current,current/'nested-output')


def test_sidecar_tampering_rejected_even_when_legacy_bundle_exists(current,tmp_path):
    sidecar=tmp_path/'sidecar'
    write(sidecar,'web/index.html','unreviewed existing app replacement')
    manifest=write(tmp_path,'sidecar-manifest.json',json.dumps({'deployment':'isolated-sidecar','route':'/admin/infrastructure/',
        'files':{'payload/web/index.html':{'sha256':release.sha(b'unreviewed existing app replacement')}}}))
    with pytest.raises(ValueError,match='unsafe'):
        prepare(current,tmp_path/'bad-sidecar',sidecar=sidecar,sidecar_manifest=manifest)


def test_operator_patch_preserves_unrelated_live_functions_and_missing_manifest_noop(current,tmp_path):
    source=(ROOT/'deploy/teavpn/node_control.py').read_text()
    for patch in reversed(release.NODE_PATCHES):
        forms=[(before,after) for before,after in release.patch_forms(patch) if source.count(after)==1]
        assert len(forms)==1
        before,after=forms[0]
        source=source.replace(after,before,1)
    source+='\n\ndef live_operator_extension():\n    return "keep exact live helper extension"\n'
    node=write(tmp_path,'node_control.py',source)
    output=tmp_path/'operator-release'
    result=prepare(current,output,current_node_control=node)
    assert result['prepared']
    changed=(output/'operator-candidate/node_control.py').read_text()
    assert 'live_operator_extension' in changed and 'if infrastructure_present:' in changed
    assert node.read_text()==source
    assert 'def candidate(current, clients, bindings=None):' in changed
    assert "infrastructure_restart.unlink(missing_ok=True)" in changed
    assert "except Exception as error:" in changed and "'awg_error': type(error).__name__" in changed
    expected=(ROOT/'deploy/teavpn/node_control.py').read_text()+'\n\ndef live_operator_extension():\n    return \"keep exact live helper extension\"\n'
    assert changed==expected
    assert json.loads((output/'manifest.json').read_text())['operator_candidate_prepared'] is True


def test_partial_modified_hook_does_not_duplicate_trusted_logic(current,tmp_path):
    path=current/'api/services/router_devices.py'
    text=path.read_text()
    patch=release.PATCHES[0]
    altered=patch.after.replace('client_type="openwrt"','client_type="unexpected-live-version"')
    path.write_text(text.replace(patch.before,altered,1))
    with pytest.raises(ValueError,match='partially installed'):
        prepare(current,tmp_path/'partial-hook')
    assert not (tmp_path/'partial-hook').exists()


def test_strict_operator_postimages_are_exact_idempotent_and_reject_modified_awg_hook():
    source=(ROOT/'deploy/teavpn/node_control.py').read_text()
    changed,states=release.patch_file(source,release.NODE_PATCHES)
    assert changed==source and set(states)=={'already_present'}
    altered=source.replace("**awg_status,**strict_status}",
        "**awg_status,**unexpected_status}",1)
    with pytest.raises(ValueError,match='partially installed'):
        release.patch_file(altered,release.NODE_PATCHES)
    altered=source.replace("legacy = [row for row in clients if row.get('pinned_ru_enrolled') is not True]",
        "legacy = list(clients)",1)
    with pytest.raises(ValueError,match='partially installed'):
        release.patch_file(altered,release.NODE_PATCHES)


def test_aliased_output_parent_cannot_hide_current_subtree(current,tmp_path):
    nested=current/'nested';nested.mkdir()
    alias=tmp_path/'alias';alias.symlink_to(current,target_is_directory=True)
    with pytest.raises(ValueError,match='separate'):
        prepare(current,alias/'nested'/'output')
    assert not (nested/'output').exists()
