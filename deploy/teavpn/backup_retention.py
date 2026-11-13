#!/usr/bin/env python3
"""Bound encrypted backup history by age and size; retain the newest archive."""
import json
import time
from pathlib import Path


def main():
    config = json.loads(Path('/etc/teavpn/backup-receiver.json').read_text())
    destination = Path('/srv/teavpn-backup/incoming')
    archives = sorted(destination.glob('*.age'), key=lambda p: p.stat().st_mtime, reverse=True)
    days = int(config.get('retention_days', 30))
    budget = int(config.get('max_bytes', 4294967296))
    retained_bytes = 0
    removed = 0
    for index, path in enumerate(archives):
        if not path.is_file() or path.is_symlink():
            continue
        size = path.stat().st_size
        if index and (path.stat().st_mtime < time.time() - days * 86400 or retained_bytes + size > budget):
            path.unlink()
            path.with_suffix(path.suffix + '.sha256').unlink(missing_ok=True)
            removed += 1
        else:
            retained_bytes += size
    # A killed transfer can leave a partial object; it is never a verified backup.
    for path in destination.glob('*.partial'):
        if path.is_file() and not path.is_symlink() and path.stat().st_mtime < time.time() - 86400:
            path.unlink()
    print(json.dumps({'retained_bytes': retained_bytes, 'removed_archives': removed}))


if __name__ == '__main__':
    main()
