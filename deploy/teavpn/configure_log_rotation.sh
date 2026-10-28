#!/usr/bin/env bash
set -euo pipefail
umask 077
if ! command -v logrotate >/dev/null; then
 apt-get update -qq >/root/teavpn-logrotate-install.log 2>&1
 DEBIAN_FRONTEND=noninteractive apt-get install -y -qq logrotate >>/root/teavpn-logrotate-install.log 2>&1
fi
install -d -m 700 /var/backups/teavpn/logrotate-config
for name in nginx btmp teavpn-xray; do
 if [ -f "/etc/logrotate.d/$name" ] && [ ! -f "/var/backups/teavpn/logrotate-config/$name" ]; then cp "/etc/logrotate.d/$name" "/var/backups/teavpn/logrotate-config/$name"; fi
done
cat > /etc/logrotate.d/nginx <<'EOF'
/var/log/nginx/*.log {
 daily
 maxsize 25M
 rotate 7
 compress
 delaycompress
 missingok
 notifempty
 sharedscripts
 create 0640 www-data adm
 postrotate
  if [ -s /run/nginx.pid ]; then kill -USR1 "$(cat /run/nginx.pid)"; fi
 endscript
}
EOF
cat > /etc/logrotate.d/teavpn-xray <<'EOF'
/var/log/xray/*.log {
 daily
 maxsize 25M
 rotate 7
 compress
 missingok
 notifempty
 copytruncate
}
EOF
cat > /etc/logrotate.d/btmp <<'EOF'
/var/log/btmp {
 daily
 maxsize 10M
 rotate 7
 compress
 missingok
 notifempty
 create 0660 root utmp
}
EOF
chmod 644 /etc/logrotate.d/nginx /etc/logrotate.d/teavpn-xray /etc/logrotate.d/btmp
install -d -m 755 /etc/systemd/system/logrotate.timer.d
cat > /etc/systemd/system/logrotate.timer.d/teavpn.conf <<'EOF'
[Timer]
OnCalendar=
OnCalendar=hourly
AccuracySec=5m
RandomizedDelaySec=30
EOF
chmod 644 /etc/systemd/system/logrotate.timer.d/teavpn.conf
logrotate -d /etc/logrotate.conf >/root/teavpn-logrotate-check.log 2>&1
systemctl daemon-reload
systemctl enable --now logrotate.timer >/dev/null 2>&1
systemctl start --no-block logrotate.service
printf 'bounded_log_rotation_enabled\n'
