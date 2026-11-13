#!/usr/bin/env python3
"""Historical LuCI payload checker; installation uses update_network_split.py.

The current API and VPN controller must be updated together. The old panel-only
installation is disabled because it cannot safely reload the network runtime.
"""
import argparse
import base64
import getpass
import hashlib
from http.cookiejar import CookieJar
import io
import json
import os
from pathlib import Path
import re
import shlex
import socket
import sys
import tempfile
from urllib.request import Request, build_opener, ProxyHandler, HTTPCookieProcessor

from backup_rd23 import ReadOnlySSH, parse_mtd, private_json
from install_rd23_initial import remote, upload, open_private
from install_rd23_final import direct_wifi_ready
from xmir_terminal import DEFAULT_TOOL_ROOT

ROOT = Path(__file__).resolve().parents[1]
ADDRESS = '192.168.32.1'
FACTORY_SHA = 'c4d02062701e9133598adad079c14ac0cbc73b18cb8f4f0cee252270a159c5c5'


def payload():
    files = [('/usr/lib/teavpn/luci_bridge.py', ROOT / 'package/files/usr/lib/teavpn/luci_bridge.py'),
             ('/usr/lib/teavpn/api.py', ROOT / 'package/files/usr/lib/teavpn/api.py')]
    for path in sorted((ROOT / 'ui/dist/assets').iterdir()):
        if not re.fullmatch(r'index-[A-Za-z0-9_-]+\.(?:js|css)', path.name) or path.is_symlink():
            raise RuntimeError('Unexpected built asset')
        files.append(('/www/teavpn/assets/' + path.name, path))
    files.append(('/www/teavpn/index.html', ROOT / 'ui/dist/index.html'))
    result = []
    for target, source in files:
        data = source.read_bytes()
        if source.suffix == '.py':
            compile(data, str(source), 'exec')
        result.append({'target': target, 'data': data, 'sha256': hashlib.sha256(data).hexdigest()})
    return result


def python(session, code, limit=2 * 1024 * 1024):
    return remote(session, '/usr/bin/python3 -c ' + shlex.quote(code), limit)


def protected_hashes(session):
    code = """import hashlib,json
from pathlib import Path
paths=['/etc/config/network','/etc/config/wireless','/etc/config/dhcp','/etc/config/firewall','/etc/config/system','/etc/teavpn/settings.json','/etc/teavpn/device.json']
print(json.dumps({p:hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).exists() else None for p in paths}))
"""
    return json.loads(python(session, code))


def health(password):
    jar = CookieJar()
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor(jar))
    base = 'http://' + ADDRESS
    def request(path, body=None):
        req = Request(base + path, data=None if body is None else json.dumps(body).encode(), headers={
            'Accept': 'application/json', 'Content-Type': 'application/json', 'Origin': base})
        with client.open(req, timeout=15) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read(2 * 1024 * 1024)
    _, _, raw = request('/cgi-bin/teavpn/bootstrap')
    state = json.loads(raw)
    _, _, raw = request('/cgi-bin/teavpn/login', {'password': password, '_csrf': state['csrfToken']})
    state = json.loads(raw)
    if not state.get('authenticated'):
        raise RuntimeError('Login failed')
    try:
        status, _, raw = request('/cgi-bin/teavpn/luci-session', {'_csrf': state['csrfToken']})
        bridge = json.loads(raw)
        if status != 200 or bridge != {'url': '/cgi-bin/luci/admin/status/overview', 'authenticated': True}:
            raise RuntimeError('Bridge rejected')
        status, headers, html = request(bridge['url'])
        if status != 200 or headers.get('x-luci-login-required') or b'name="luci_password"' in html:
            raise RuntimeError('Native LuCI did not accept the session')
        if headers.get('x-frame-options', '').upper() not in ('', 'SAMEORIGIN'):
            raise RuntimeError('Native LuCI forbids embedding')
        ancestors = re.search(r'(?:^|;)\s*frame-ancestors\s+([^;]+)', headers.get('content-security-policy', ''), re.I)
        if ancestors and not set(ancestors.group(1).split()).intersection({"'self'", base, '*'}):
            raise RuntimeError('Native LuCI content policy forbids embedding')
        _, _, menu_raw = request('/cgi-bin/luci/admin/menu')
        menu = json.loads(menu_raw)
        categories = sorted(menu.get('children', {}).get('admin', {}).get('children', {}))
        if not {'network', 'system', 'status'}.issubset(categories):
            raise RuntimeError('Native menus missing')
        return {'same_session_luci_http_200': True, 'second_login_required': False,
                'native_menu_categories': categories}
    finally:
        request('/cgi-bin/teavpn/logout', {'_csrf': state['csrfToken']})


def apply(files, credentials_file):
    from ssh2.session import Session
    direct_wifi_ready()
    pin = json.loads((DEFAULT_TOOL_ROOT / 'ssh-final-openwrt-hostkey-pin.json').read_text())
    if not pin.get('physical_factory_bytes_match_verified_backup') or pin.get('factory_sha256') != FACTORY_SHA:
        raise RuntimeError('Verified final identity pin required')
    connection = socket.create_connection((ADDRESS, 22), timeout=8)
    session = Session(); session.set_timeout(60000); session.handshake(connection)
    key, _ = session.hostkey()
    fingerprint = 'SHA256:' + base64.b64encode(hashlib.sha256(key).digest()).decode().rstrip('=')
    if fingerprint != pin['fingerprint']:
        raise RuntimeError('Final SSH host key changed')
    if credentials_file:
        with open_private(credentials_file) as source:
            lines = source.read(16384).decode().splitlines()
        prefix = 'Пароль панели / SSH: '
        password = next(line[len(prefix):] for line in lines if line.startswith(prefix))
    else:
        password = getpass.getpass('Current root password (not saved): ')
    folder = None
    backups = None
    activated = False
    local_backup = None
    cleanup_allowed = True
    try:
        session.userauth_password('root', password)
        board = json.loads(remote(session, 'ubus call system board'))
        if board.get('board_name') != 'xiaomi,mi-router-ax3000t' or board.get('rootfs_type') != 'squashfs':
            raise RuntimeError('Final RD23 is required')
        reader = ReadOnlySSH(session)
        part = next(p for p in parse_mtd(reader.read('cat /proc/mtd')) if p['name'] == 'Factory')
        if part['size'] != 2097152 or hashlib.sha256(reader.read('dd if=/dev/' + part['device'] + ' bs=65536', 2097152)).hexdigest() != FACTORY_SHA:
            raise RuntimeError('Physical unit differs from backup')
        before = protected_hashes(session)
        parent = ROOT / 'artifacts/luci-integration-20261106'
        parent.mkdir(parents=True, mode=0o700, exist_ok=True); parent.chmod(0o700)
        local_backup = Path(tempfile.mkdtemp(prefix='update-', dir=parent))
        targets = [f['target'] for f in files]
        backups = json.loads(python(session, 'import base64,json\nfrom pathlib import Path\npaths=' + repr(targets) + '\nprint(json.dumps({p:base64.b64encode(Path(p).read_bytes()).decode() if Path(p).exists() else None for p in paths}))'))
        private_json(local_backup / 'previous-files.json', backups)
        candidate = remote(session, 'umask 077; mktemp -d /tmp/teavpn-luci-update.XXXXXX', 256).decode().strip()
        if not re.fullmatch(r'/tmp/teavpn-luci-update\.[A-Za-z0-9]{6}', candidate):
            raise RuntimeError('Unexpected staging directory')
        folder = candidate
        for index, item in enumerate(files):
            stage = folder + '/file' + str(index)
            if upload(session, stage, io.BytesIO(item['data'])) != item['sha256']:
                raise RuntimeError('Upload mismatch')
        records = [{'source': folder + '/file' + str(i), 'target': f['target'], 'sha256': f['sha256']} for i, f in enumerate(files)]
        install_code = """import hashlib,os
from pathlib import Path
records=RECORDS
for r in records:
 p=Path(r['source']); data=p.read_bytes()
 assert hashlib.sha256(data).hexdigest()==r['sha256']
 if r['target'].endswith('.py'):compile(data,r['target'],'exec')
for r in records:
 p=Path(r['target']); assert not p.is_symlink()
 p.parent.mkdir(parents=True,exist_ok=True)
 temp=p.with_name('.teavpn-update-'+p.name)
 with temp.open('wb') as out:out.write(Path(r['source']).read_bytes());out.flush();os.fsync(out.fileno())
 temp.chmod(0o644);os.replace(temp,p)
""".replace('RECORDS', repr(records))
        activated = True
        python(session, install_code)
        result = health(password)
        after = protected_hashes(session)
        if before != after:
            raise RuntimeError('Protected settings changed during update')
        proof = {**result, 'files': [{'target': f['target'], 'sha256': f['sha256']} for f in files],
                 'settings_unchanged': True, 'firmware_flashed': False, 'services_restarted': False,
                 'protected_config_hashes': before,
                 'backup_directory': str(local_backup), 'ssh_fingerprint': fingerprint}
        private_json(local_backup / 'proof.json', proof)
        print(json.dumps(proof, ensure_ascii=False, indent=2))
    except BaseException as error:
        failure = {'activated': activated, 'error_type': type(error).__name__,
                   'rollback_attempted': False, 'rollback_verified': False}
        if backups is not None and activated and folder:
            failure['rollback_attempted'] = True
            cleanup_allowed = False
            try:
                rollback_bytes = json.dumps(backups).encode()
                rollback_path = folder + '/rollback.json'
                if upload(session, rollback_path, io.BytesIO(rollback_bytes)) != hashlib.sha256(rollback_bytes).hexdigest():
                    raise RuntimeError('Rollback transfer failed')
                restore = """import base64,os,json,hashlib
from pathlib import Path
raw=Path(ROLLBACK_PATH).read_bytes()
assert hashlib.sha256(raw).hexdigest()==ROLLBACK_SHA
backups=json.loads(raw)
for filename,data in backups.items():
 p=Path(filename)
 if data is None:
  if p.exists():p.unlink()
 else:
  temp=p.with_name('.teavpn-rollback-'+p.name)
  with temp.open('wb') as out:out.write(base64.b64decode(data));out.flush();os.fsync(out.fileno())
  temp.chmod(0o644);os.replace(temp,p)
""".replace('ROLLBACK_PATH', repr(rollback_path)).replace('ROLLBACK_SHA', repr(hashlib.sha256(rollback_bytes).hexdigest()))
                python(session, restore)
                current = json.loads(python(session, 'import hashlib,json\nfrom pathlib import Path\npaths=' + repr(list(backups)) + '\nprint(json.dumps({p:hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).exists() else None for p in paths}))'))
                expected = {p: hashlib.sha256(base64.b64decode(data)).hexdigest() if data is not None else None for p, data in backups.items()}
                if current != expected:
                    raise RuntimeError('Rollback readback failed')
                failure['rollback_verified'] = True
                cleanup_allowed = True
            except Exception as rollback_error:
                failure['rollback_error_type'] = type(rollback_error).__name__
                failure['remote_staging_retained'] = folder
        if local_backup:
            private_json(local_backup / 'failure.json', failure)
        raise
    finally:
        password = None
        if folder and cleanup_allowed:
            try:
                python(session, 'import shutil\nshutil.rmtree(' + repr(folder) + ')')
            except Exception:
                pass
        try:
            session.disconnect()
        finally:
            connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--credentials-file', type=Path)
    args = parser.parse_args(); os.umask(0o077)
    if args.apply:
        parser.error('Установка панели перенесена в update_network_split.py: сначала подготовьте полный пакет, затем используйте его Update-Router.command')
    files = payload()
    if not args.apply:
        print(json.dumps({'local_payload_valid': True, 'file_count': len(files), 'router_contacted': False,
                          'apply_supported': False, 'replacement': 'update_network_split.py'}))
        return
    apply(files, args.credentials_file)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('Panel update stopped (' + type(error).__name__ + '). Review the saved backup before retrying.', file=sys.stderr)
        sys.exit(2)
