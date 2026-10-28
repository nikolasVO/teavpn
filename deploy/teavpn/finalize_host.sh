#!/usr/bin/env bash
# Run only after the owner's key was verified from a separate SSH connection.
set -euo pipefail
umask 077
cat > /etc/ssh/sshd_config.d/00-teavpn-keys-only.conf <<'EOF'
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
PermitEmptyPasswords no
EOF
chmod 644 /etc/ssh/sshd_config.d/00-teavpn-keys-only.conf
sshd -t
python3 - <<'PY'
import subprocess,json
settings=dict(line.split(None,1) for line in subprocess.run(['sshd','-T','-C','user=root,host=operator,addr=127.0.0.1'],check=True,capture_output=True,text=True).stdout.splitlines() if ' ' in line)
if settings.get('passwordauthentication')!='no' or settings.get('pubkeyauthentication')!='yes':raise RuntimeError('Effective SSH settings differ from the key-only policy')
print(json.dumps({'ssh_password_authentication':settings['passwordauthentication'],'ssh_public_key_authentication':settings['pubkeyauthentication']}))
PY
systemctl reload ssh
if ! command -v ufw >/dev/null; then
 apt-get update -qq >/root/teavpn-firewall-install.log 2>&1
 DEBIAN_FRONTEND=noninteractive apt-get install -y -qq ufw >>/root/teavpn-firewall-install.log 2>&1
fi
ufw allow 22/tcp >/dev/null
if [ "${TEAVPN_BACKUP_HOST:-false}" != "true" ]; then
 ufw allow 80/tcp >/dev/null
 ufw allow 443/tcp >/dev/null
 ufw allow 443/udp >/dev/null
fi
if [ "${TEAVPN_MAIN_HOST:-false}" = "true" ]; then ufw allow 8443/tcp >/dev/null; fi
ufw default deny incoming >/dev/null
ufw default allow outgoing >/dev/null
ufw --force enable >/dev/null
if [ -f /root/xray-keys.txt ]; then chmod 600 /root/xray-keys.txt; fi
if [ -f /usr/local/etc/xray/config.json ]; then chmod 600 /usr/local/etc/xray/config.json; fi
ufw status
