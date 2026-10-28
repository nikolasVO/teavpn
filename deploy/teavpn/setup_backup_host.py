#!/usr/bin/env python3
"""Prepare the separate Germany host for encrypted, restricted SFTP backups."""
import json,os,pwd,subprocess
from pathlib import Path


def main():
    os.umask(0o077)
    payload=json.loads(Path('/root/teavpn-backup-public.json').read_text())
    subprocess.run(['apt-get','update','-qq'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=180)
    subprocess.run(['apt-get','install','-y','-qq','age'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=180)
    root=Path('/etc/teavpn');root.mkdir(mode=0o700,exist_ok=True)
    key=root/'backup-age.key'
    if not key.exists():
        with key.open('w') as handle:subprocess.run(['age-keygen'],stdout=handle,stderr=subprocess.DEVNULL,check=True)
        key.chmod(0o600)
    public=subprocess.run(['age-keygen','-y',str(key)],capture_output=True,text=True,check=True).stdout.strip()
    try:account=pwd.getpwnam('teavpn-backup')
    except KeyError:
        subprocess.run(['useradd','--system','--home-dir','/incoming','--shell','/usr/sbin/nologin','teavpn-backup'],check=True)
        account=pwd.getpwnam('teavpn-backup')
    jail=Path('/srv/teavpn-backup');jail.mkdir(mode=0o755,exist_ok=True);jail.chmod(0o755)
    incoming=jail/'incoming';incoming.mkdir(mode=0o700,exist_ok=True);os.chown(incoming,account.pw_uid,account.pw_gid)
    keys=Path('/etc/ssh/authorized_keys');keys.mkdir(mode=0o755,exist_ok=True);keys.chmod(0o755)
    file=keys/'teavpn-backup';file.write_text('restrict,from="31.130.128.100" '+payload['upload_key']+'\n');file.chmod(0o644)
    snippet=Path('/etc/ssh/sshd_config.d/80-teavpn-backup.conf')
    snippet.write_text('''Match User teavpn-backup
    ChrootDirectory /srv/teavpn-backup
    ForceCommand internal-sftp
    AllowTcpForwarding no
    X11Forwarding no
    PasswordAuthentication no
    AuthorizedKeysFile /etc/ssh/authorized_keys/%u
Match all
''')
    subprocess.run(['sshd','-t'],check=True,capture_output=True)
    subprocess.run(['systemctl','reload','ssh'],check=True)
    # The writer has no shell; retention is an independent root-owned local timer.
    Path('/etc/systemd/system/teavpn-backup-retention.service').write_text('''[Unit]
Description=Retain 30 days of encrypted TEA VPN backups
[Service]
Type=oneshot
ExecStart=/usr/bin/find /srv/teavpn-backup/incoming -type f -name *.age* -mtime +30 -delete
''')
    Path('/etc/systemd/system/teavpn-backup-retention.timer').write_text('''[Timer]
OnCalendar=daily
Persistent=true
[Install]
WantedBy=timers.target
''')
    subprocess.run(['systemctl','daemon-reload'],check=True)
    subprocess.run(['systemctl','enable','--now','teavpn-backup-retention.timer'],check=True,capture_output=True)
    print(json.dumps({'encrypted_backup_recipient':public,'sftp_user':'teavpn-backup','retention_days':30}))

if __name__=='__main__':main()
