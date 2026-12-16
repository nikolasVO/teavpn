#!/usr/bin/env bash
# Read-only replacement for the external blanket cleanup proposal.
set -euo pipefail
umask 077
ROLE=""
ENV_FILE="${TEAVPN_ENV_FILE:-/var/www/vpntea/.env}"
TEAVPN_CENSUS_PYTHON="${TEAVPN_PYTHON:-/opt/teavpn/venv-3.1.0/bin/python}"
while [ "$#" -gt 0 ]; do
  case "$1" in
    --role) ROLE="${2:-}"; shift 2 ;;
    --check) shift ;;
    *) echo "Read-only tool: destructive flags are unsupported. See docs/PRIVACY_CLEANUP_RU.md." >&2; exit 2 ;;
  esac
done
case "$ROLE" in primary|node) ;; *) echo 'Use --role primary|node --check' >&2; exit 2 ;; esac
if command -v ufw >/dev/null; then ufw status verbose; fi
if command -v journalctl >/dev/null; then journalctl --disk-usage; fi
for directory in /var/log/xray /var/log/nginx /var/backups/teavpn /srv/teavpn-backup/incoming; do
  if [ -d "$directory" ]; then
    find "$directory" -maxdepth 2 -type f -printf '%s %T@ %p\n'
  fi
done
if [ "$ROLE" = primary ]; then
  TEAVPN_CENSUS_HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  "$TEAVPN_CENSUS_PYTHON" "$TEAVPN_CENSUS_HERE/migrations/drop_history_collections.py" --check --env-file "$ENV_FILE"
fi
