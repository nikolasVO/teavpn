#!/usr/bin/env python3
"""Retire only the legacy domains action from the root-owned node helper.

Source-code-only, no VPN restart/config/client change. Plans pin old/new SHA-256;
apply preserves an owned rollback copy and refuses drift or unfamiliar AST shapes.
"""
import argparse
import ast
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile

SOURCE = Path('/usr/local/lib/teavpn/node_control.py')
BACKUPS = Path('/var/backups/teavpn/source-retirement')


def sha(raw):return hashlib.sha256(raw).hexdigest()


def retired_source(raw):
    text = raw.decode('utf-8');tree = ast.parse(text)
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'domains']
    dispatch = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'dispatch']
    if len(dispatch) != 1:raise ValueError('Expected exactly one node dispatch function')
    branches = []
    for node in dispatch[0].body:
        if isinstance(node, ast.If) and ast.dump(node.test) == ast.dump(ast.parse("action == 'domains'", mode='eval').body):
            if (node.orelse or len(node.body) != 1 or not isinstance(node.body[0], ast.Return)
                    or ast.dump(node.body[0].value) != ast.dump(ast.parse('domains()', mode='eval').body)):
                raise ValueError('Unfamiliar domains dispatch branch')
            branches.append(node)
    if not functions and not branches:return raw
    if len(functions) != 1 or len(branches) != 1 or functions[0].decorator_list:
        raise ValueError('Unfamiliar legacy history function shape')
    remove = {i for n in functions + branches for i in range(n.lineno - 1, n.end_lineno)}
    candidate = ''.join(line for i, line in enumerate(text.splitlines(keepends=True)) if i not in remove).encode()
    parsed = ast.parse(candidate)
    if any(isinstance(n, ast.Name) and n.id == 'domains' for n in ast.walk(parsed)):
        raise ValueError('Another live caller still references domains')
    return candidate


def read_source(path):
    for item in (path, *path.parents):
        if item.is_symlink():raise ValueError('Source symlinks are forbidden')
    info = path.stat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022):
        raise ValueError('Owned non-writable-by-others source required')
    return path.read_bytes(), info


def plan():
    raw, _ = read_source(SOURCE);new = retired_source(raw)
    return {'schema_version': 1, 'source': str(SOURCE), 'old_sha256': sha(raw),
            'new_sha256': sha(new), 'already_retired': new == raw}


def apply(expected):
    if expected != plan():raise RuntimeError('Node helper changed after reviewed plan')
    raw, info = read_source(SOURCE);new = retired_source(raw)
    if new == raw:return {'changed': False, 'sha256': sha(raw)}
    BACKUPS.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = BACKUPS.lstat()
    if not stat.S_ISDIR(directory.st_mode) or directory.st_uid != os.geteuid() or directory.st_mode & 0o077:
        raise ValueError('Private owned rollback directory required')
    backup = BACKUPS / ('node_control.py.' + sha(raw))
    if backup.exists():
        if backup.is_symlink() or backup.read_bytes() != raw:raise RuntimeError('Rollback copy mismatch')
    else:
        with backup.open('xb') as stream:
            os.fchmod(stream.fileno(), 0o600);stream.write(raw);stream.flush();os.fsync(stream.fileno())
    descriptor, temporary = tempfile.mkstemp(prefix='.node-control-retirement-', dir=SOURCE.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            os.fchmod(stream.fileno(), stat.S_IMODE(info.st_mode));stream.write(new);stream.flush();os.fsync(stream.fileno())
        if expected != plan():raise RuntimeError('Node helper changed during preparation')
        os.replace(temporary, SOURCE)
        directory_fd = os.open(SOURCE.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:os.fsync(directory_fd)
        finally:os.close(directory_fd)
    finally:Path(temporary).unlink(missing_ok=True)
    return {'changed': True, 'old_sha256': sha(raw), 'sha256': sha(SOURCE.read_bytes()), 'backup': str(backup)}


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan', 'apply'])
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--approval-sha256')
    args = parser.parse_args()
    if os.geteuid() != 0:raise SystemExit('Root operator required')
    lock = SOURCE.with_name('.node-control-retirement.lock')
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        if args.action == 'plan':
            raw = (json.dumps(plan(), sort_keys=True, indent=2) + '\n').encode()
            with args.manifest.open('xb') as output:
                os.fchmod(output.fileno(), 0o600);output.write(raw)
            result = {'manifest_sha256': sha(raw), 'plan': json.loads(raw)}
        else:
            raw = args.manifest.read_bytes()
            if sha(raw) != args.approval_sha256:raise SystemExit('Exact source-retirement plan SHA required')
            result = apply(json.loads(raw))
        print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':main()
