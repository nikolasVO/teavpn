#!/usr/bin/env python3
"""Build an offline verification/management kit for an already flashed router.

This kit has no runtime installer, no flash action and no native binary payload.
Installed immutable bytes must match the current source before management entry.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import zipfile

import current_runtime_guard as guard
import macos_runtime_bootstrap as mac

HERE=Path(__file__).resolve().parent
FIRMWARE=HERE.parent
INSTRUCTIONS='''TeaVPN — проверка runtime 0.2.1 и подключение управления с Mac

Только для уже перепрошитого Xiaomi AX3000T RD23: OpenWrt 25.12.6,
TeaVPN 0.2.1 и проверенное ядро persistent-fakedns-v1. Не для заводской
прошивки или прежнего runtime. На Mac Intel/Apple Silicon нужны только
штатные SSH-инструменты. Python уже установлен на подготовленном роутере.

1. Распакуйте ZIP целиком и подключитесь к Wi-Fi/LAN нужного роутера.
2. Откройте Run-Update.command. Проверка сохранённого SSH-ключа идёт перед
   запросом текущего пароля администратора/root. Пароль вводится скрыто.
3. Комплект сверит уже установленные файлы runtime, версию, ядро и его
   metadata, после чего выполнит свежую локальную проверку Strict preflight.
4. Если управление ещё не подключено, программа попросит свежий одноразовый
   management-код. Получите его у оператора непосредственно перед показом.
   В ZIP нет пароля, VPN-ключей или management-кода. Символы кода скрыты.
5. Успех управления показывается только после ответа сервера и запуска
   management-агента. Неизвестный результат регистрации проверяет оператор.

Комплект проверяет runtime и подключает управление. Он не переписывает
runtime или ядро, не перезапускает VPN, не меняет Wi-Fi/WAN, подписку,
ключи, policy floor, journal/checkpoint или FakeDNS allocator.
При несовпадении файлов нужна отдельно проверенная актуальная прошивка;
этот комплект не выполняет автоматическую миграцию или downgrade.
Для уже активного Strict enrollment требуется отдельный штатный процесс.
Сам комплект не подтверждает, что установка или регистрация выполнялась.
'''


def private_write(path,data):
    path=Path(path)
    if any(p.is_symlink() for p in (path,*path.parents)):raise ValueError('SYMLINK_FORBIDDEN')
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.kit-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:os.fchmod(f.fileno(),0o600);f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:Path(name).unlink(missing_ok=True)


def prepare(output,target,overlay,*,firmware=FIRMWARE):
    output=Path(output).absolute();overlay=Path(overlay).resolve(strict=True);firmware=Path(firmware)
    if output.exists() or any(p.is_symlink() for p in (output,*output.parents)):raise ValueError('FRESH_OUTPUT_REQUIRED')
    target=guard.validate_target(target)
    output.mkdir(parents=True,mode=0o700);output.chmod(0o700)
    files=[];existing=[]
    for path in sorted(overlay.rglob('*')):
        if not path.is_file():continue
        target_path='/'+path.relative_to(overlay).as_posix()
        if target_path in guard.EXISTING_BINARIES:
            size,digest=guard.digest_file(path)
            existing.append({'target':target_path,'size':size,'sha256':digest})
            continue
        if not guard.allowed(target_path):continue
        source=firmware/'package/files'/target_path.lstrip('/')
        if not source.is_file():source=path  # Generated contract/core/native metadata.
        source=guard.checked_path(Path('/'),source.absolute())
        raw=guard.regular(source)
        if target_path.endswith('.py'):compile(raw,target_path,'exec')
        name='payload-'+str(len(files));private_write(output/name,raw)
        mode=0o755 if source.stat().st_mode&stat.S_IXUSR else 0o644
        files.append({'target':target_path,'file':name,'size':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'mode':mode})
    native_binary=guard.checked_path(overlay,overlay/'usr/sbin/teavpnd').exists()
    native_metadata=guard.checked_path(overlay,overlay/'usr/share/teavpn/native.json').exists()
    if native_binary!=native_metadata:raise ValueError('CANONICAL_PROBE_VARIANT_INCOMPLETE')
    probe_variant='native_teavpnd' if native_binary else 'python_probe'
    manifest={'format':2,'kind':'teavpn-current-runtime-verification','board':guard.BOARD,'openwrt':guard.OPENWRT,'probe_variant':probe_variant,
        'version':guard.VERSION,'core_sha256':guard.CORE_SHA256,'files':files,'existing_binaries':existing}
    private_write(output/'manifest.json',(json.dumps(manifest,sort_keys=True)+'\n').encode())
    private_write(output/'target.json',(json.dumps(target,sort_keys=True)+'\n').encode())
    for name in ['current_runtime_guard.py','current_runtime_session.py']:
        raw=(HERE/name).read_bytes();compile(raw,name,'exec');private_write(output/name,raw)
    guard.load_bundle(output)
    records=[]
    for p in sorted(output.iterdir()):
        raw=guard.regular(p);records.append({'path':p.name,'size':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
    private_write(output/'bundle-public.json',(json.dumps({'format':2,'files':records},sort_keys=True)+'\n').encode())
    return {'runtime_version':guard.VERSION,'probe_variant':probe_variant,'runtime_payload_files':len(files),'binary_payload_files':0,
        'required_installed_binaries':len(existing),'core_sha256':guard.CORE_SHA256,'contains_credentials':False,'device_modified':False}


def load_client(client):
    client=Path(client).absolute();target,manifest=guard.load_bundle(client)
    index=json.loads(guard.regular(client/'bundle-public.json',65536))
    if set(index)!={'format','files'} or index['format']!=2:raise ValueError('INVALID_PUBLIC_INVENTORY')
    records=[];seen=set()
    for row in index['files']:
        name=row['path']
        if name in seen or name not in {'manifest.json','target.json','current_runtime_guard.py','current_runtime_session.py'}|{r['file'] for r in manifest['files']}:
            raise ValueError('UNEXPECTED_PUBLIC_MEMBER')
        raw=guard.regular(guard.checked_path(client,client/name))
        if len(raw)!=row['size'] or hashlib.sha256(raw).hexdigest()!=row['sha256']:raise ValueError('PUBLIC_INVENTORY_DIGEST')
        records.append((name,raw));seen.add(name)
    required={'manifest.json','target.json','current_runtime_guard.py','current_runtime_session.py'}|{r['file'] for r in manifest['files']}
    if seen!=required:raise ValueError('INCOMPLETE_PUBLIC_INVENTORY')
    return sorted(records),target


def make_bundle(client,output):
    records,target=load_client(client);output=Path(output).absolute()
    if output.exists() or any(p.is_symlink() for p in (output,*output.parents)):raise ValueError('FRESH_OUTPUT_REQUIRED')
    command,encoded,job=mac.render_command(records,target,session_script='current_runtime_session.py')
    command=command.replace('TeaVPN — первое обновление приложения для роутера'.encode(),'TeaVPN — проверка runtime 0.2.1 и подключение управления'.encode())
    command=command.replace('Роутер выполнит обновление и проверку. Не отключайте питание.'.encode(),'Проверяю установленный runtime. Затем можно подключить управление.'.encode())
    contents={'Run-Update.command':(command,0o755),'payload.tar.b64':(encoded,0o644),'START-HERE.txt':(INSTRUCTIONS.encode(),0o644)}
    output.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
    fd,pending=tempfile.mkstemp(prefix='.current-mac-',dir=output.parent);os.close(fd)
    try:
        with zipfile.ZipFile(pending,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
            for name,(raw,mode) in sorted(contents.items()):
                info=zipfile.ZipInfo(mac.PACKAGE_NAME+'/'+name,date_time=(1980,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;info.create_system=3;info.external_attr=(0o100000|mode)<<16;archive.writestr(info,raw)
        os.replace(pending,output)
    finally:Path(pending).unlink(missing_ok=True)
    return {'size':output.stat().st_size,'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'runtime_version':guard.VERSION,
        'verification_only':True,'native_binary_embedded':False,'management_code_embedded':False,'device_modified':False}


def main():
    p=argparse.ArgumentParser();p.add_argument('--client',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--overlay',type=Path);p.add_argument('--target',type=Path);a=p.parse_args()
    if a.overlay:
        if not a.target:p.error('--target is required with --overlay')
        prepare(a.client,json.loads(a.target.read_text()),a.overlay)
    print(json.dumps(make_bundle(a.client,a.output),sort_keys=True))

if __name__=='__main__':main()
