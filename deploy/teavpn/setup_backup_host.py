#!/usr/bin/env python3
"""Install an encrypted-only SFTP backup receiver; never create decryption keys."""
import ipaddress
import json
import os
import pwd
import shutil
import subprocess
from pathlib import Path


def main():
    os.umask(0o077)
    config = json.loads(Path('/etc/teavpn/backup-receiver.json').read_text())
    sources = [str(ipaddress.ip_address(value)) for value in config['source_ips']]
    public = config['upload_key'].strip()
    if not sources or not public.startswith('ssh-ed25519 ') or len(public.split()) not in (2, 3):
        raise ValueError('Invalid receiver configuration')
    try:
        account = pwd.getpwnam('teavpn-backup')
    except KeyError:
        subprocess.run(['useradd', '--system', '--home-dir', '/incoming', '--shell', '/usr/sbin/nologin', 'teavpn-backup'], check=True)
        account = pwd.getpwnam('teavpn-backup')
    jail = Path('/srv/teavpn-backup')
    jail.mkdir(mode=0o755, exist_ok=True)
    jail.chmod(0o755)
    os.chown(jail, 0, 0)
    incoming = jail / 'incoming'
    incoming.mkdir(mode=0o700, exist_ok=True)
    incoming.chmod(0o700)
    os.chown(incoming, account.pw_uid, account.pw_gid)
    keys = Path('/etc/ssh/authorized_keys')
    keys.mkdir(mode=0o755, exist_ok=True)
    keys.chmod(0o755)
    keyfile = keys / 'teavpn-backup'
    keyfile.write_text('restrict,from="' + ','.join(sources) + '" ' + public + '\n')
    keyfile.chmod(0o644)
    snippet = Path('/etc/ssh/sshd_config.d/80-teavpn-backup.conf')
    previous = snippet.read_bytes() if snippet.exists() else None
    snippet.write_text('''Match User teavpn-backup
    ChrootDirectory /srv/teavpn-backup
    ForceCommand internal-sftp
    AllowTcpForwarding no
    X11Forwarding no
    PasswordAuthentication no
    AuthorizedKeysFile /etc/ssh/authorized_keys/%u
Match all
''')
    try:
        subprocess.run(['sshd', '-t'], check=True, capture_output=True)
        subprocess.run(['systemctl', 'reload', 'ssh'], check=True)
    except Exception:
        if previous is None:
            snippet.unlink(missing_ok=True)
        else:
            snippet.write_bytes(previous)
        raise
    library = Path('/usr/local/lib/teavpn')
    library.mkdir(parents=True, exist_ok=True, mode=0o755)
    shutil.copyfile(Path(__file__).with_name('backup_retention.py'), library / 'backup_retention.py')
    (library / 'backup_retention.py').chmod(0o644)
    Path('/etc/systemd/system/teavpn-backup-retention.service').write_text('''[Unit]
Description=Bound encrypted TeaVPN backups by age and disk budget
[Service]
Type=oneshot
UMask=0077
ExecStart=/usr/bin/python3 /usr/local/lib/teavpn/backup_retention.py
''')
    Path('/etc/systemd/system/teavpn-backup-retention.timer').write_text('''[Timer]
OnCalendar=daily
Persistent=true
[Install]
WantedBy=timers.target
''')
    subprocess.run(['systemctl', 'daemon-reload'], check=True)
    subprocess.run(['systemctl', 'enable', '--now', 'teavpn-backup-retention.timer'], check=True, capture_output=True)
    print(json.dumps({'sftp_user': 'teavpn-backup', 'retention_days': config.get('retention_days', 30),
                      'max_bytes': config.get('max_bytes', 4294967296), 'decryption_key_created': False}))


if __name__ == '__main__':
    main()
