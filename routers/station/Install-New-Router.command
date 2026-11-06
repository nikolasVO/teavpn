#!/bin/bash
set -euo pipefail
umask 077
TASK_INSTALLER_DIR="$(cd "$(dirname "$0")" && pwd)"
TASK_INSTALLER_PYTHON=
for TASK_INSTALLER_CANDIDATE in python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v "$TASK_INSTALLER_CANDIDATE" >/dev/null 2>&1 && "$TASK_INSTALLER_CANDIDATE" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
        TASK_INSTALLER_PYTHON="$TASK_INSTALLER_CANDIDATE"
        break
    fi
done
if [ -z "$TASK_INSTALLER_PYTHON" ]; then
    printf 'Нужен Python 3.10 или новее. Установите Python и откройте этот файл снова.\n'
    read -r -p 'Нажмите Enter, чтобы закрыть окно. '
    exit 2
fi
TASK_INSTALLER_ENV="$TASK_INSTALLER_DIR/../firmware/artifacts/tools/quick-installer-venv"
if [ ! -x "$TASK_INSTALLER_ENV/bin/python" ]; then
    printf 'Подготавливаем отдельное окружение установщика…\n'
    "$TASK_INSTALLER_PYTHON" -m venv "$TASK_INSTALLER_ENV"
fi
if ! "$TASK_INSTALLER_ENV/bin/python" -c 'import paramiko' >/dev/null 2>&1; then
    printf 'Устанавливаем библиотеку подключения к вашему роутеру…\n'
    "$TASK_INSTALLER_ENV/bin/python" -m pip --disable-pip-version-check install --only-binary=:all: -r "$TASK_INSTALLER_DIR/requirements-factory.txt"
fi
if [ -d /Applications/Docker.app ]; then
    open -a Docker
fi
cd "$TASK_INSTALLER_DIR"
set +e
"$TASK_INSTALLER_ENV/bin/python" station.py install
TASK_INSTALLER_RESULT=$?
printf '\n'
read -r -p 'Нажмите Enter, чтобы закрыть окно. '
exit "$TASK_INSTALLER_RESULT"
