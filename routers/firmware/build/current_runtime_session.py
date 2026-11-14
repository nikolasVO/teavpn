#!/usr/bin/python3
"""Verify existing current firmware; optionally enroll management only."""
from __future__ import annotations
import argparse
import getpass
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import warnings
import uuid

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import current_runtime_guard as guard

class SessionError(Exception):
    pass


def hidden_code():
    try:
        if not sys.stdin.isatty():raise ValueError()
        import termios
        termios.tcgetattr(sys.stdin.fileno())
        with warnings.catch_warnings():
            warnings.simplefilter('error',getpass.GetPassWarning)
            code=getpass.getpass('Код подключения управления (ввод скрыт): ').strip()
        if not re.fullmatch(r'tven_[A-Za-z0-9_-]{43}',code):raise SessionError('INVALID_ENROLLMENT_CODE')
        return code
    except SessionError:raise
    except Exception:raise SessionError('HIDDEN_INPUT_UNAVAILABLE') from None


def store_registration(path,registration):
    """Only the management credential file is written, after server enrollment."""
    guard.checked_path(Path('/'),path)
    info=path.parent.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o022:raise SessionError('UNSAFE_MANAGEMENT_DIRECTORY')
    fd,name=tempfile.mkstemp(prefix='.management-',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f:
            os.fchmod(f.fileno(),0o600);json.dump(registration,f);f.flush();os.fsync(f.fileno())
        if path.exists() or path.is_symlink():raise SessionError('MANAGEMENT_ALREADY_EXISTS')
        # Hard-link provides atomic create-only publication: no competing
        # registration file is overwritten, even between exists() and publish.
        os.link(name,path,follow_symlinks=False)
        fd=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:Path(name).unlink(missing_ok=True)


def enroll_management(bundle):
    target,_=guard.load_bundle(bundle)
    # Only import the installed, hash-verified runtime. No migration module.
    sys.path.insert(0,'/usr/lib/teavpn')
    import core
    import fleet_agent as fleet
    with core.lock('fleet-enrollment'):
        registration=fleet.credentials()
        if registration:
            if registration.get('router_id')!=target['router_id'] or registration.get('disabled'):
                raise SessionError('MANAGEMENT_ID_MISMATCH')
        else:
            path=core.CONFIG/'fleet.json'
            if path.exists() or path.is_symlink():raise SessionError('MANAGEMENT_CREDENTIALS_COLLISION')
            code=hidden_code()
            guard.verify(bundle)  # Fresh validation after potentially long input.
            identity=fleet.identity()
            if target['format']==1:
                if not identity.get('serial') or identity['serial']!=target['serial']:raise SessionError('DEVICE_SERIAL_MISMATCH')
            elif not identity.get('mac') or identity['mac']!=target['mac']:
                raise SessionError('DEVICE_MAC_MISMATCH')
            try:reply=fleet.cloud('/enroll',{'enrollment_code':code,'kind':'router','identity':identity})
            except BaseException:raise SessionError('ENROLLMENT_OUTCOME_UNKNOWN') from None
            try:
                if (reply.get('router_id')!=target['router_id'] or reply.get('kind')!='router'
                    or not re.fullmatch(r'tvfm_r_[A-Za-z0-9_-]{43}',reply.get('agent_token',''))
                    or str(uuid.UUID(reply.get('agent_id','')))!=reply['agent_id']):raise ValueError()
                registration={'version':1,**{k:reply[k] for k in ('agent_id','agent_token','router_id')}}
                store_registration(core.CONFIG/'fleet.json',registration)
            except BaseException:raise SessionError('ENROLLMENT_OUTCOME_UNKNOWN') from None
        try:
            fleet.cloud('/heartbeat',{'boot_id':fleet.boot_id(),'identity':fleet.identity(),'capabilities':fleet.capabilities()},registration['agent_token'])
            for action in ('enable','start'):
                subprocess.run(['/etc/init.d/teavpn-fleet',action],stdin=subprocess.DEVNULL,capture_output=True,check=True,timeout=15)
        except BaseException:raise SessionError('MANAGEMENT_CONFIRMATION_PENDING') from None
    return {'management_enrolled':True,'management_confirmed':True,'runtime_files_written':0,'native_binaries_written':0,'firmware_flashed':False}


def run(bundle,*,check=False):
    if os.geteuid()!=0:raise SessionError('ROOT_REQUIRED')
    report=guard.verify(bundle)
    if check:return report
    print('Текущий runtime и ядро проверены. Подключаю управление TeaVPN.',flush=True)
    return {**report,**enroll_management(bundle)}


def main():
    p=argparse.ArgumentParser();p.add_argument('--bundle',type=Path,required=True);p.add_argument('--check',action='store_true');a=p.parse_args()
    try:
        result=run(a.bundle,check=a.check)
        if a.check:print(json.dumps(result,sort_keys=True))
        else:print('ГОТОВО. Сервер подтвердил управление. Runtime и настройки сохранены.')
        return 0
    except (guard.VerificationError,SessionError) as error:
        code=str(error)
        if not re.fullmatch(r'[A-Z][A-Z0-9_]{1,95}',code):code='CURRENT_RUNTIME_NOT_CONFIRMED'
    except BaseException:code='CURRENT_RUNTIME_NOT_CONFIRMED'
    print('Проверка не подтверждена. Код для оператора: '+code)
    return 2

if __name__=='__main__':raise SystemExit(main())
