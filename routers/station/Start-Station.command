#!/bin/bash
set -euo pipefail
umask 077
TASK_STATION_DIR="$(cd "$(dirname "$0")" && pwd)"
for TASK_STATION_PYTHON in python3.14 python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v "$TASK_STATION_PYTHON" >/dev/null 2>&1 && "$TASK_STATION_PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
        exec "$TASK_STATION_PYTHON" "$TASK_STATION_DIR/station.py" start
    fi
done
printf 'Нужен Python 3.10 или новее. Установите Python и запустите станцию снова.\n' >&2
exit 2
