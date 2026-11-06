#!/usr/bin/env python3
"""Write explicit Wi-Fi Terminal launchers locally; never contacts the router."""
import argparse
import os
from pathlib import Path

from xmir_terminal import COMMIT, DEFAULT_TOOL_ROOT

ENTRIES = {
    "Preflight-RD23-WiFi.command": ("preflight_router.py", "--transport wifi"),
    "Enable-SSH-RD23-WiFi.command": ("xmir_terminal.py", '--tool-root "$TASK_TOOLS_DIR" --connect-ssh --transport wifi'),
    "Backup-RD23-WiFi.command": ("backup_rd23.py", '--tool-root "$TASK_TOOLS_DIR" --backup --transport wifi'),
}


def prepare(root):
    if root.is_symlink() or root.name != "xmir-patcher-" + COMMIT or not root.is_dir():
        raise ValueError("Expected the existing private pinned tool directory")
    if not (root / "venv/bin/python").is_file():
        raise ValueError("Existing private Python environment is required")
    root.chmod(0o700)
    created = []
    for name, (script, arguments) in ENTRIES.items():
        path = root / name
        if path.is_symlink():
            raise ValueError("Refusing a symlink launcher")
        text = '''#!/bin/bash
set -euo pipefail
umask 077
TASK_TOOLS_DIR="$(cd "$(dirname "$0")" && pwd)"
TASK_BUILD_DIR="$(cd "$TASK_TOOLS_DIR/../../../build" && pwd)"
'''
        text += 'exec "$TASK_TOOLS_DIR/venv/bin/python" "$TASK_BUILD_DIR/' + script + '" ' + arguments + "\n"
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o700)
        with os.fdopen(descriptor, "w") as output:
            os.fchmod(output.fileno(), 0o700)
            output.write(text)
        created.append(path)
    return created


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tool-root", type=Path, default=DEFAULT_TOOL_ROOT)
    args = parser.parse_args()
    for path in prepare(args.tool_root):
        print(path)


if __name__ == "__main__":
    main()
