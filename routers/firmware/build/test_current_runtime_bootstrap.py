"""Already-flashed boundary fixtures; every protected byte stays unchanged."""
import contextlib
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import types
import zipfile

import pytest

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
g=importlib.import_module('current_runtime_guard')
b=importlib.import_module('current_runtime_bootstrap')
session=importlib.import_module('current_runtime_session')
DEVICE='aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee'
ROUTER='bbbbbbbb-cccc-4ddd-8eee-ffffffffffff'
TARGET={'format':1,'device_id':DEVICE,'router_id':ROUTER,'serial':'fixture-SERIAL',
 'ssh_fingerprint':'SHA256:'+'A'*43,'hosts':['192.168.32.1'],'board_name':g.BOARD,'openwrt':g.OPENWRT}


def put(root,path,data,mode=0o644):
 p=root/path.lstrip('/');p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);p.chmod(mode);return p


def tree(root):
 return {str(p.relative_to(root)):(p.read_bytes(),stat.S_IMODE(p.stat().st_mode)) for p in root.rglob('*') if p.is_file() and not p.is_symlink()}


@pytest.fixture
def kit(tmp_path,monkeypatch):
 tmp_path=tmp_path.resolve();overlay=tmp_path/'overlay';overlay.mkdir();root=tmp_path/'router';root.mkdir()
 core=b'actual fixture core bytes\n';monkeypatch.setattr(g,'CORE_SHA256',hashlib.sha256(core).hexdigest())
 for name in g.LIB:
  data=b'# fixture runtime\n'
  if name=='pinned_ru.py':data=("VERSION = "+repr(g.VERSION)+"\nCORE_SHA256 = "+repr(g.CORE_SHA256)+'\n').encode()
  elif name.endswith('.json'):data=b'{}\n'
  elif name.endswith('.txt'):data=b'fixture.example\n'
  put(overlay,'/usr/lib/teavpn/'+name,data)
 put(overlay,g.CONSUMED_HOOK,b'#!/bin/sh\n# once\n',0o755)
 key=b'fixture public policy key\n';keypath='etc/teavpn/policy-keys/fixture.pem'
 metadata={'path':'/usr/bin/xray','sha256':g.CORE_SHA256,'size':len(core),'policy_keys':{keypath:hashlib.sha256(key).hexdigest()}}
 put(overlay,'/usr/share/teavpn/strict-core.json',(json.dumps(metadata)+'\n').encode())
 put(overlay,'/usr/bin/xray',core,0o755);put(overlay,'/usr/sbin/teavpnd',b'fixture native daemon\n',0o755)
 put(overlay,'/usr/share/teavpn/native.json',json.dumps({'binary':'teavpnd','binarySha256':hashlib.sha256(b'fixture native daemon\n').hexdigest()}).encode())
 client=tmp_path/'client';b.prepare(client,TARGET,overlay,firmware=tmp_path/'no-package-source')
 _,manifest=g.load_bundle(client)
 for row in manifest['files']:put(root,row['target'],(client/row['file']).read_bytes(),row['mode'])
 for path in g.EXISTING_BINARIES:put(root,path,(overlay/path.lstrip('/')).read_bytes(),0o755)
 put(root,keypath,key);put(root,'/etc/teavpn/device.json',json.dumps({'id':DEVICE,'access_token':'private-test-token'}).encode(),0o600)
 for path in ['/etc/teavpn/settings.json','/etc/teavpn/fakedns-state/test.journal','/etc/teavpn/fakedns-state/test.checkpoint','/etc/shadow']:
  put(root,path,b'private-protected-fixture\n',0o600)
 calls=[];observed={'serial':TARGET['serial'],'firmware_version':g.VERSION};board={'board_name':g.BOARD,'rootfs_type':'squashfs','release':{'version':g.OPENWRT}}
 def runner(argv,**kwargs):
  calls.append(argv)
  if argv[:3]==['ubus','call','system']:return subprocess.CompletedProcess(argv,0,json.dumps(board).encode(),b'')
  assert argv[:3]==['/usr/bin/python3','-B','-c'] and 'strict_preflight' in argv[3]
  return subprocess.CompletedProcess(argv,0,json.dumps(observed).encode(),b'')
 return types.SimpleNamespace(root=root,client=client,overlay=overlay,calls=calls,observed=observed,board=board,runner=runner,manifest=manifest)


def verify(k):return g.verify(k.client,root=k.root,runner=k.runner)


def test_current_verification_reads_actual_runtime_and_preserves_every_byte(kit):
 before=tree(kit.root);result=verify(kit)
 assert result['verified'] and result['serial_verified'] and result['existing_binaries_verified']==2
 assert result['runtime_files_written']==result['native_binaries_written']==0
 assert tree(kit.root)==before
 assert not any('sysupgrade' in x or 'restart' in x or 'enroll' in x for c in kit.calls for x in c)


@pytest.mark.parametrize('mutation',['core','native','runtime','version_old','version_new','metadata','key','serial_wrong','serial_missing','board','device','enrolled','corrupt_floor'])
def test_fail_closed_before_management_and_no_repair_or_downgrade(kit,mutation):
 if mutation=='core':put(kit.root,'/usr/bin/xray',b'other core',0o755)
 elif mutation=='native':put(kit.root,'/usr/sbin/teavpnd',b'other daemon',0o755)
 elif mutation=='runtime':put(kit.root,'/usr/lib/teavpn/engine.py',b'# old engine\n')
 elif mutation.startswith('version_'):
  p=kit.root/'usr/lib/teavpn/pinned_ru.py';p.write_text(p.read_text().replace(g.VERSION,'0.1.0' if mutation=='version_old' else '0.3.0'))
 elif mutation=='metadata':put(kit.root,'/usr/share/teavpn/strict-core.json',b'{}')
 elif mutation=='key':put(kit.root,'/etc/teavpn/policy-keys/fixture.pem',b'other key')
 elif mutation=='serial_wrong':kit.observed['serial']='wrong'
 elif mutation=='serial_missing':kit.observed.clear()
 elif mutation=='board':kit.board['board_name']='other'
 elif mutation=='device':put(kit.root,'/etc/teavpn/device.json',b'{"id":"other","access_token":"private"}',0o600)
 elif mutation=='enrolled':put(kit.root,'/etc/teavpn/pinned-ru-state.json',b'{"enrolled":true,"verified_version":42}',0o600)
 elif mutation=='corrupt_floor':put(kit.root,'/etc/teavpn/pinned-ru-state.json',b'corrupt persistent state',0o600)
 before=tree(kit.root)
 with pytest.raises((g.VerificationError,FileNotFoundError)):verify(kit)
 assert tree(kit.root)==before


def test_only_canonical_consumed_hook_can_use_readonly_rom(kit):
 path=kit.root/g.CONSUMED_HOOK.lstrip('/');raw=path.read_bytes();path.unlink()
 put(kit.root,'/rom'+g.CONSUMED_HOOK,raw,0o755)
 assert verify(kit)['consumed_hook_verified_in_rom']==1
 other=kit.root/'usr/lib/teavpn/engine.py';raw=other.read_bytes();other.unlink();put(kit.root,'/rom/usr/lib/teavpn/engine.py',raw)
 with pytest.raises(FileNotFoundError):verify(kit)


def test_runtime_symlink_and_missing_native_manifest_are_not_accepted(kit):
 target=kit.root/'usr/lib/teavpn/engine.py';target.unlink();target.symlink_to('/etc/passwd')
 with pytest.raises(g.VerificationError):verify(kit)
 manifest=kit.manifest;manifest['existing_binaries']=[r for r in manifest['existing_binaries'] if r['target']!='/usr/sbin/teavpnd'];(kit.client/'manifest.json').write_text(json.dumps(manifest))
 with pytest.raises(g.VerificationError):g.load_bundle(kit.client)


def test_reproducible_zip_has_current_session_and_no_binary_or_secret_payload(kit,tmp_path):
 a=tmp_path/'a.zip';z=tmp_path/'b.zip';b.make_bundle(kit.client,a);b.make_bundle(kit.client,z);assert a.read_bytes()==z.read_bytes()
 records,target=b.load_client(kit.client);names={name for name,data in records}
 assert 'current_runtime_session.py' in names and not any('migration' in name or name=='installer.py' for name in names)
 assert all(data!=(kit.root/'usr/bin/xray').read_bytes() and data!=(kit.root/'usr/sbin/teavpnd').read_bytes() for name,data in records)
 with zipfile.ZipFile(a) as archive:
  command=archive.read('TeaVPN-Update-Mac/Run-Update.command');readme=archive.read('TeaVPN-Update-Mac/START-HERE.txt').decode()
  assert b'private-test-token' not in b''.join(data for name,data in records)
  assert '0.2.1' in readme and 'уже перепрошитого' in readme
  assert b'current_runtime_session.py' in command and b'legacy_runtime_migration.py' not in command
  assert subprocess.run(['/bin/bash','-n'],input=command,capture_output=True).returncode==0


def test_check_mode_never_loads_management_or_prompts(monkeypatch,kit):
 monkeypatch.setattr(session.os,'geteuid',lambda:0)
 monkeypatch.setattr(session.guard,'verify',lambda _: {'verified':True})
 monkeypatch.setattr(session,'enroll_management',lambda _:pytest.fail('management called in check mode'))
 assert session.run(kit.client,check=True)=={'verified':True}


def test_dangling_management_file_is_rejected_before_prompt_and_cloud(monkeypatch,kit):
 cfg=kit.root/'etc/teavpn';(cfg/'fleet.json').symlink_to('/missing-registration-target')
 cloud=lambda *a,**k:pytest.fail('credential consumed before collision check')
 core=types.SimpleNamespace(CONFIG=cfg,lock=lambda _:contextlib.nullcontext())
 fleet=types.SimpleNamespace(credentials=lambda:None,cloud=cloud)
 monkeypatch.setitem(sys.modules,'core',core);monkeypatch.setitem(sys.modules,'fleet_agent',fleet)
 monkeypatch.setattr(session,'hidden_code',lambda:pytest.fail('prompted before collision check'))
 with pytest.raises(session.SessionError,match='MANAGEMENT_CREDENTIALS_COLLISION'):session.enroll_management(kit.client)


def test_existing_management_confirms_without_prompt_registration_or_replacement(monkeypatch,kit):
 cfg=kit.root/'etc/teavpn';private={'version':1,'router_id':ROUTER,'agent_id':DEVICE,'agent_token':'existing-private-fixture'}
 path=put(kit.root,'/etc/teavpn/fleet.json',json.dumps(private).encode(),0o600);before=path.read_bytes();calls=[]
 def cloud(endpoint,body,token):
  calls.append(endpoint);assert endpoint=='/heartbeat' and token==private['agent_token'];return {'ok':True}
 core=types.SimpleNamespace(CONFIG=cfg,lock=lambda _:contextlib.nullcontext())
 fleet=types.SimpleNamespace(credentials=lambda:dict(private),cloud=cloud,identity=lambda:{'serial':TARGET['serial']},boot_id=lambda:DEVICE,capabilities=lambda:[])
 monkeypatch.setitem(sys.modules,'core',core);monkeypatch.setitem(sys.modules,'fleet_agent',fleet)
 monkeypatch.setattr(session,'hidden_code',lambda:pytest.fail('existing registration prompted'))
 monkeypatch.setattr(session.subprocess,'run',lambda argv,**kwargs:subprocess.CompletedProcess(argv,0,b'',b''))
 assert session.enroll_management(kit.client)['management_confirmed']
 assert calls==['/heartbeat'] and path.read_bytes()==before


def test_malformed_existing_management_rejects_before_prompt_or_cloud(monkeypatch,kit):
 def malformed():raise ValueError('management_credentials_not_private')
 core=types.SimpleNamespace(CONFIG=kit.root/'etc/teavpn',lock=lambda _:contextlib.nullcontext())
 fleet=types.SimpleNamespace(credentials=malformed,cloud=lambda *a,**k:pytest.fail('malformed registration sent'))
 monkeypatch.setitem(sys.modules,'core',core);monkeypatch.setitem(sys.modules,'fleet_agent',fleet)
 monkeypatch.setattr(session,'hidden_code',lambda:pytest.fail('malformed registration prompted'))
 with pytest.raises(ValueError,match='management_credentials_not_private'):session.enroll_management(kit.client)


def test_registration_publication_never_overwrites_existing_file_or_symlink(tmp_path):
 path=tmp_path/'fleet.json';session.store_registration(path,{'agent_token':'private-fixture'})
 before=path.read_bytes()
 with pytest.raises(session.SessionError):session.store_registration(path,{'agent_token':'replacement'})
 assert path.read_bytes()==before and stat.S_IMODE(path.stat().st_mode)==0o600
 path.unlink();other=tmp_path/'other';other.write_bytes(b'protected');path.symlink_to(other)
 with pytest.raises(g.VerificationError):session.store_registration(path,{'agent_token':'replacement'})
 assert other.read_bytes()==b'protected'


def test_explicit_new_identity_scheme_uses_real_mac_without_inventing_serial(kit):
    target=dict(TARGET);target.pop('serial');target.update(format=2,identity_scheme='paired_device_and_pinned_ssh',mac='12:34:56:78:9a:bc')
    (kit.client/'target.json').write_text(json.dumps(target));kit.observed.pop('serial');kit.observed['mac']=target['mac']
    report=verify(kit)
    assert report['mac_verified'] and not report['serial_verified']
    kit.observed['mac']='12:34:56:78:9a:bd'
    with pytest.raises(g.VerificationError,match='DEVICE_MAC_MISMATCH'):verify(kit)
    kit.observed.pop('mac')
    with pytest.raises(g.VerificationError,match='DEVICE_MAC_MISMATCH'):verify(kit)


def python_kit(kit):
 for path in ('usr/sbin/teavpnd','usr/share/teavpn/native.json'):
  (kit.overlay/path).unlink();(kit.root/path).unlink()
 client=kit.client.parent/'python-client'
 b.prepare(client,TARGET,kit.overlay,firmware=kit.client.parent/'no-package-source');kit.client=client
 return kit


def test_canonical_python_probe_verifies_core_and_explicit_absence(kit):
 python_kit(kit);before=tree(kit.root);result=verify(kit)
 assert result['probe_variant']=='python_probe' and result['existing_binaries_verified']==1
 assert tree(kit.root)==before


@pytest.mark.parametrize('path',['usr/sbin/teavpnd','usr/share/teavpn/native.json'])
@pytest.mark.parametrize('kind',['file','symlink'])
def test_python_probe_rejects_unexpected_native_file_or_symlink(kit,path,kind):
 python_kit(kit)
 if kind=='file':put(kit.root,path,b'unexpected native probe',0o755)
 else:(kit.root/path).symlink_to('/missing-native-probe')
 before=tree(kit.root)
 with pytest.raises(g.VerificationError):verify(kit)
 assert tree(kit.root)==before


@pytest.mark.parametrize('path',['usr/sbin/teavpnd','usr/share/teavpn/native.json'])
def test_native_probe_missing_binary_or_included_metadata_rejects(kit,path):
 (kit.root/path).unlink();before=tree(kit.root)
 with pytest.raises(FileNotFoundError):verify(kit)
 assert tree(kit.root)==before


def test_wrong_canonical_variant_or_incomplete_native_input_rejects(kit):
 value=kit.manifest;value['probe_variant']='python_probe';(kit.client/'manifest.json').write_text(json.dumps(value))
 with pytest.raises(g.VerificationError):g.load_bundle(kit.client)
 (kit.overlay/'usr/share/teavpn/native.json').unlink()
 with pytest.raises(ValueError,match='CANONICAL_PROBE_VARIANT_INCOMPLETE'):
  b.prepare(kit.client.parent/'invalid-canonical-input',TARGET,kit.overlay,firmware=kit.client.parent/'no-package-source')
