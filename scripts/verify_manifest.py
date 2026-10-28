#!/usr/bin/env python3
"""Verify the delivered source inventory; build caches/new files are not included."""
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parents[1]

def main() -> int:
    manifest = json.loads((ROOT / 'docs/FILE_MANIFEST.json').read_text())
    failed = []
    for item in manifest['files']:
        rel = Path(item['path'])
        if rel.is_absolute() or '..' in rel.parts:
            failed.append(item['path']); continue
        path = ROOT / rel
        if not path.is_file():
            failed.append(item['path']); continue
        data = path.read_bytes()
        if len(data) != item['bytes'] or hashlib.sha256(data).hexdigest() != item['sha256']:
            failed.append(item['path'])
    if failed:
        print('Changed/missing delivered files:', *failed, sep='\n', file=sys.stderr)
        return 1
    print(f"PASS: {len(manifest['files'])} delivered files match SHA-256 inventory.")
    print('This checks integrity, not native compilation or production readiness.')
    return 0

if __name__ == '__main__': raise SystemExit(main())
