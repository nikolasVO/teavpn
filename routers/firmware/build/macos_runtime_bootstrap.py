#!/usr/bin/env python3
"""Create a Mac .command kit using stock SSH; Python runs only on the router.

This is an offline builder for maintainers. The distributed Mac kit contains
no local interpreter, developer tools, credentials or enrollment code.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shlex
import tarfile
import tempfile
import zipfile

import windows_runtime_bootstrap as public

PACKAGE_NAME = 'TeaVPN-Update-Mac'
MAX_ARCHIVE = 16 * 1024 * 1024
ALLOWED = r'(?:installer\.py|target\.json|bootstrap_runtime_ota\.py|legacy_runtime_migration\.py|router_bootstrap_session\.py|manifest\.json|bundle-public\.json|payload-[0-9]+)'
REQUIRED = {'installer.py', 'target.json', 'bootstrap_runtime_ota.py', 'legacy_runtime_migration.py',
            'router_bootstrap_session.py', 'manifest.json', 'bundle-public.json'}

IDENTITY_SCRIPT = '''import json,stat,subprocess,sys
from pathlib import Path
try:
    path=Path('/etc/teavpn/device.json')
    if not stat.S_ISREG(path.lstat().st_mode):raise ValueError()
    device=json.loads(path.read_text())
    board=json.loads(subprocess.check_output(['ubus','call','system','board'],timeout=10))
    if device.get('id')!=DEVICE_ID:raise ValueError()
    if board.get('board_name')!='xiaomi,mi-router-ax3000t':raise ValueError()
    if board.get('rootfs_type')!='squashfs' or board.get('release',{}).get('version')!='25.12.6':raise ValueError()
    print('TEAVPN_IDENTITY_OK')
except BaseException:
    sys.exit(44)
'''

STAGE_SCRIPT = '''import base64,hashlib,io,json,os,stat,sys,tarfile,tempfile
from pathlib import Path
def write(path,raw):
    if path.is_symlink():raise ValueError()
    fd,tmp=tempfile.mkstemp(prefix='.stage-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as output:
            os.fchmod(output.fileno(),0o600);output.write(raw);output.flush();os.fsync(output.fileno())
        os.replace(tmp,path)
        fd=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:Path(tmp).unlink(missing_ok=True)
try:
    path=Path('/etc/teavpn/device.json')
    if not stat.S_ISREG(path.lstat().st_mode) or json.loads(path.read_text()).get('id')!=DEVICE_ID:raise ValueError()
    encoded=sys.stdin.buffer.read(MAX_ENCODED+1)
    if len(encoded)>MAX_ENCODED:raise ValueError()
    raw=base64.b64decode(encoded,validate=True)
    if hashlib.sha256(raw).hexdigest()!=ARCHIVE_HASH:raise ValueError()
    destination=Path(JOB)
    if any(path.is_symlink() for path in (destination,*destination.parents)):raise ValueError()
    destination.mkdir(mode=0o700,exist_ok=True);destination.chmod(0o700)
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:') as archive:
        members=archive.getmembers()
        if len(members)!=len(EXPECTED):raise ValueError()
        seen=set()
        # Validate every member before writing any file. No extract/extractall.
        for member in members:
            if member.name in seen or member.name not in EXPECTED or not member.isfile():raise ValueError()
            expected=EXPECTED[member.name]
            if member.size!=expected['size'] or not 0<member.size<=2097152:raise ValueError()
            source=archive.extractfile(member)
            if source is None:raise ValueError()
            value=source.read(member.size+1)
            if len(value)!=member.size or hashlib.sha256(value).hexdigest()!=expected['sha256']:raise ValueError()
            seen.add(member.name)
        for member in members:
            write(destination/member.name,archive.extractfile(member).read())
    print('TEAVPN_STAGE_OK')
except BaseException:
    sys.exit(45)
'''

COMMAND_TEMPLATE = '''#!/bin/bash
# TeaVPN: stock macOS tools only. Password/code are never shell arguments.
set -u
umask 077
HOSTS=(@@HOSTS@@)
EXPECTED_PIN=@@PIN@@
ENCODED_HASH=@@ENCODED_HASH@@
IDENTITY_COMMAND=@@IDENTITY_COMMAND@@
STAGE_COMMAND=@@STAGE_COMMAND@@
SESSION_COMMAND=@@SESSION_COMMAND@@
SCRIPT_DIR="$(cd -- "$(/usr/bin/dirname -- "$0")" && pwd)" || exit 2
PRIVATE_TMP=''
ACTIVE_HOST=''
SSH_COMMON=()

cleanup() {
    if [ -n "$PRIVATE_TMP" ]; then
        if [ -n "$ACTIVE_HOST" ]; then
            /usr/bin/ssh -F /dev/null -S "$PRIVATE_TMP/control" -O exit "root@$ACTIVE_HOST" >/dev/null 2>&1 || true
        fi
        /bin/rm -rf -- "$PRIVATE_TMP"
    fi
}
finish() {
    local result="$1"
    cleanup
    trap - EXIT
    printf '\\nНажмите Enter, чтобы закрыть окно.\\n'
    read -r ignored </dev/tty || true
    exit "$result"
}
fail() {
    printf '\\n%s\\n' "$1"
    finish 2
}
trap cleanup EXIT
trap 'printf "\\nПроверка прервана. Если обновление уже началось, роутер продолжит его самостоятельно.\\n"; exit 2' INT TERM

printf 'TeaVPN — первое обновление приложения для роутера\\n'
printf 'На Mac ничего устанавливать не нужно. Подключитесь к Wi-Fi или LAN этого роутера.\\n'
printf 'Названия Wi-Fi и настройки провайдера сохранятся. Образ OpenWrt не перепрошивается.\\n\\n'
if [ ! -r "$SCRIPT_DIR/payload.tar.b64" ]; then
    fail 'Комплект неполный. Сначала распакуйте ZIP целиком и запустите файл из папки.'
fi
LOCAL_HASH="$(/usr/bin/shasum -a 256 "$SCRIPT_DIR/payload.tar.b64")" || fail 'Не удалось проверить файлы комплекта.'
if [ "${LOCAL_HASH%% *}" != "$ENCODED_HASH" ]; then
    fail 'Файлы комплекта повреждены. Установка остановлена; скачайте полный ZIP заново.'
fi
PRIVATE_TMP="$(/usr/bin/mktemp -d /tmp/teavpn-bootstrap.XXXXXXXX)" || fail 'Не удалось создать личную временную папку.'
/bin/chmod 700 "$PRIVATE_TMP" || fail 'Не удалось защитить временную папку.'

for host in "${HOSTS[@]}"; do
    printf 'Проверяю SSH-ключ роутера %s…\\n' "$host"
    /usr/bin/ssh-keyscan -T 4 -t ed25519,rsa "$host" >"$PRIVATE_TMP/candidates" 2>/dev/null || true
    matched=''
    algorithms=''
    while IFS= read -r keyline; do
        case "$keyline" in ''|'#'*) continue ;; esac
        printf '%s\\n' "$keyline" >"$PRIVATE_TMP/key"
        summary="$(/usr/bin/ssh-keygen -l -E sha256 -f "$PRIVATE_TMP/key" 2>/dev/null)" || continue
        read -r bits fingerprint remainder <<<"$summary"
        if [ "$fingerprint" = "$EXPECTED_PIN" ]; then
            read -r keyhost keytype keydata <<<"$keyline"
            case "$keytype" in
                ssh-ed25519) algorithms='ssh-ed25519' ;;
                ssh-rsa) algorithms='rsa-sha2-512,rsa-sha2-256' ;;
                *) continue ;;
            esac
            matched="$keyline"
            break
        fi
    done <"$PRIVATE_TMP/candidates"
    if [ -z "$matched" ]; then continue; fi
    printf '%s\\n' "$matched" >"$PRIVATE_TMP/known_hosts"
    SSH_COMMON=(-F /dev/null -S "$PRIVATE_TMP/control" -o "UserKnownHostsFile=$PRIVATE_TMP/known_hosts"
        -o GlobalKnownHostsFile=/dev/null -o StrictHostKeyChecking=yes -o "HostKeyAlgorithms=$algorithms"
        -o ConnectTimeout=8 -o ConnectionAttempts=1 -o ControlPersist=600
        -o ServerAliveInterval=10 -o ServerAliveCountMax=2 -o LogLevel=ERROR
        -o ClearAllForwardings=yes -o ForwardAgent=no -o ForwardX11=no
        -o PubkeyAuthentication=no -o PreferredAuthentications=keyboard-interactive,password
        -o NumberOfPasswordPrompts=3)
    printf 'Заводской SSH-ключ совпал. Далее SSH запросит текущий пароль администратора/root.\\n'
    if ! /usr/bin/ssh "${SSH_COMMON[@]}" -o ControlMaster=yes -MNf "root@$host"; then
        fail 'SSH-подключение не выполнено. Проверьте пароль администратора и подключение к роутеру.'
    fi
    ACTIVE_HOST="$host"
    break
done
if [ -z "$ACTIVE_HOST" ]; then
    fail 'Нужный роутер не найден. Подключитесь к его Wi-Fi или LAN. При несовпадении ключа установка не выполняется.'
fi

IDENTITY_RESULT="$(/usr/bin/ssh "${SSH_COMMON[@]}" "root@$ACTIVE_HOST" "$IDENTITY_COMMAND")" || fail 'Идентификатор или система роутера не совпали с комплектом. Ничего не установлено.'
if [ "$IDENTITY_RESULT" != 'TEAVPN_IDENTITY_OK' ]; then
    fail 'Не удалось подтвердить нужный роутер. Ничего не установлено.'
fi
printf 'Устройство подтверждено. Передаю проверенный комплект…\\n'
STAGE_RESULT="$(/usr/bin/ssh "${SSH_COMMON[@]}" "root@$ACTIVE_HOST" "$STAGE_COMMAND" <"$SCRIPT_DIR/payload.tar.b64")" || fail 'Передача не завершена. Обновление не запущено; запустите этот файл снова.'
if [ "$STAGE_RESULT" != 'TEAVPN_STAGE_OK' ]; then
    fail 'Передача не подтверждена. Запустите этот файл снова.'
fi
printf 'Роутер выполнит обновление и проверку. Не отключайте питание.\\n'
/usr/bin/ssh "${SSH_COMMON[@]}" -tt "root@$ACTIVE_HOST" "$SESSION_COMMAND"
SESSION_RESULT=$?
if [ "$SESSION_RESULT" -ne 0 ]; then
    printf '\\nЗавершение не подтверждено. Прочитайте сообщение выше. Если Wi-Fi прервался, подключитесь снова и запустите этот же файл.\\n'
fi
finish "$SESSION_RESULT"
'''

INSTRUCTIONS = '''TeaVPN — первое обновление роутера с Mac

Подходит для Mac с Intel или Apple Silicon. На компьютере не нужны Python,
Docker, Homebrew, Xcode, инструменты разработчика или права администратора.
Python используется только на роутере, где он уже установлен.

1. Скачайте ZIP целиком и распакуйте двойным щелчком.
2. Подключите Mac к Wi-Fi или LAN именно этого TeaVPN-роутера.
   Кабель провайдера оставьте в WAN; настройки PPPoE менять не нужно.
3. В распакованной папке откройте Run-Update.command двойным щелчком.
4. Программа проверит заводской ключ SSH, затем SSH попросит текущий
   пароль администратора/root этого роутера. Символы пароля не отображаются.
5. После установки компонентов программа запросит свежий одноразовый код
   управления TeaVPN, если роутер ещё не зарегистрирован. Получите этот код
   отдельно у оператора перед запуском. В ZIP нет пароля или кода управления.
6. Дождитесь итогового сообщения об установленном приложении и подтверждении
   управления сервером. Автоматическое OTA работает после этого подтверждения.

Названия и схема существующих Wi-Fi-сетей, настройки провайдера и пароль
сохраняются. Этот первый переход не создаёт три новые сети на старом роутере.
Обновляются компоненты TeaVPN; полный образ OpenWrt и ядро не перепрошиваются.

Файлы уже находятся в комплекте: при установке их скачивать не требуется.
Для подключения управления нужен интернет на самом роутере. Во время первого
перехода обеспечьте постоянное питание. При разрыве Wi-Fi обновление продолжает
выполняться на роутере самостоятельно. Снова подключитесь и запустите этот же
Run-Update.command для проверки. Не запускайте старую полную перепрошивку.

Если произошла ошибка, передайте оператору её код. Если регистрация не была
подтверждена, оператор проверит состояние и при необходимости выдаст новый код.
Пароль и код вводятся только в терминале; их нет в файлах этого комплекта.
'''


def load_client(client):
    records = public.load_client(client)
    names = {name for name, _ in records}
    if not REQUIRED <= names or any(not re.fullmatch(ALLOWED, name) for name in names):
        raise ValueError('INCOMPLETE_OR_UNEXPECTED_MAC_CLIENT')
    return records, public.validate_target(dict(records)['target.json'])


def archive_bytes(records):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode='w', format=tarfile.USTAR_FORMAT) as archive:
        for name, value in records:
            member = tarfile.TarInfo(name)
            member.size = len(value)
            member.mode = 0o600
            member.mtime = 0
            member.uid = member.gid = 0
            archive.addfile(member, io.BytesIO(value))
    value = output.getvalue()
    if len(value) > MAX_ARCHIVE:
        raise ValueError('MAC_ARCHIVE_TOO_LARGE')
    return value


def render_command(records, target, session_script="router_bootstrap_session.py"):
    if session_script not in ("router_bootstrap_session.py", "current_runtime_session.py"):
        raise ValueError("UNREVIEWED_ROUTER_SESSION")
    raw = archive_bytes(records)
    encoded = base64.b64encode(raw)
    job = '/etc/teavpn/bootstrap-incoming-' + hashlib.sha256(
        dict(records)['manifest.json'] + target['device_id'].encode()).hexdigest()[:16]
    expected = {name: {'size': len(value), 'sha256': hashlib.sha256(value).hexdigest()} for name, value in records}
    identity = 'DEVICE_ID=' + repr(target['device_id']) + '\n' + IDENTITY_SCRIPT
    stage = ('DEVICE_ID=' + repr(target['device_id']) + '\nJOB=' + repr(job)
        + '\nMAX_ENCODED=' + str(len(encoded)) + '\nARCHIVE_HASH=' + repr(hashlib.sha256(raw).hexdigest())
        + '\nEXPECTED=' + repr(expected) + '\n' + STAGE_SCRIPT)
    replacements = {'HOSTS': ' '.join(shlex.quote(host) for host in target['hosts']),
        'PIN': shlex.quote(target['ssh_fingerprint']), 'ENCODED_HASH': shlex.quote(hashlib.sha256(encoded).hexdigest()),
        'IDENTITY_COMMAND': shlex.quote('/usr/bin/python3 -c ' + shlex.quote(identity)),
        'STAGE_COMMAND': shlex.quote('/usr/bin/python3 -c ' + shlex.quote(stage)),
        'SESSION_COMMAND': shlex.quote('/usr/bin/python3 ' + shlex.quote(job + '/' + session_script)
                                     + ' --bundle ' + shlex.quote(job))}
    command = COMMAND_TEMPLATE
    for key, value in replacements.items():
        command = command.replace('@@' + key + '@@', value)
    if '@@' in command:
        raise ValueError('MAC_TEMPLATE_INCOMPLETE')
    return command.encode('utf-8'), encoded, job


def make_bundle(client, output):
    records, target = load_client(client)
    output = public.no_symlinks(output)
    if output.exists():
        raise ValueError('OUTPUT_ALREADY_EXISTS')
    command, encoded, job = render_command(records, target)
    contents = {'Run-Update.command': (command, 0o755), 'payload.tar.b64': (encoded, 0o644),
                'START-HERE.txt': (INSTRUCTIONS.encode('utf-8'), 0o644)}
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, pending = tempfile.mkstemp(prefix='.mac-bundle-', dir=output.parent)
    os.close(descriptor)
    try:
        with zipfile.ZipFile(pending, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for name, (value, mode) in sorted(contents.items()):
                info = zipfile.ZipInfo(PACKAGE_NAME + '/' + name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = (0o100000 | mode) << 16
                archive.writestr(info, value)
        os.replace(pending, output)
    finally:
        Path(pending).unlink(missing_ok=True)
    raw = output.read_bytes()
    return {'file': str(output), 'size': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
            'platform': 'macos-intel-and-apple-silicon', 'local_python_required': False,
            'router_stage': job, 'contains_credentials': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--client', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    print(json.dumps(make_bundle(args.client, args.output), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
