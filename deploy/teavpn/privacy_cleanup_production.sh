#!/usr/bin/env bash
# Inspect or apply the TeaVPN log policy. Data removal is a separate migration.
set -euo pipefail

case "${1:---check}" in
  --check) mode=check ;;
  --apply-config) mode=apply ;;
  *) printf 'Usage: %s [--check | --apply-config]\n' "$0" >&2; exit 2 ;;
esac
if [ "$#" -gt 1 ]; then
  printf 'Expected a single mode.\n' >&2
  exit 2
fi

if [ "$mode" = apply ]; then
  if [ "$(id -u)" -ne 0 ]; then
    printf 'Run --apply-config as root on a verified TeaVPN host.\n' >&2
    exit 2
  fi
  if [ ! -d /etc/teavpn ] && [ ! -L /opt/teavpn/current ]; then
    printf 'TeaVPN installation not found.\n' >&2
    exit 2
  fi

  here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  install -d -m 755 /etc/systemd/journald.conf.d
  destination=/etc/systemd/journald.conf.d/teavpn-retention.conf
  if ! cmp -s "$here/privacy/journald-retention.conf" "$destination"; then
    install -m 644 "$here/privacy/journald-retention.conf" "$destination"
    systemctl restart systemd-journald
  fi
  if command -v ufw >/dev/null; then
    ufw logging off
  fi
fi

if command -v ufw >/dev/null; then
  ufw status verbose | awk '/^Status:|^Logging:/ {print}'
fi
systemd-analyze cat-config systemd/journald.conf |
  awk '/^[[:space:]]*MaxRetentionSec[[:space:]]*=/ {setting=$0} END {if (setting) print setting; else print "MaxRetentionSec: unset"}'
