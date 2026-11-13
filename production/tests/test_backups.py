"""Preserve authentication for full dumps and bound retention without losing the latest copy."""
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'deploy/teavpn'))
import backup


@pytest.mark.parametrize('source,auth_source', [
    ('mongodb://reader:test%40password@db-a:27017,db-b:27017/admin?replicaSet=test-rs&w=majority', 'admin'),
    ('mongodb://reader:example@db-a/production?authSource=admin&replicaSet=test-rs', 'admin'),
    ('mongodb://reader:example@db-a/production', 'production'),
    ('mongodb://reader:example@db-a/', 'admin'),
])
def test_full_dump_removes_database_scope_but_preserves_authentication(source, auth_source):
    before, after = urlsplit(source), urlsplit(backup.dump_uri(source))
    assert after.path == '/'
    assert before.netloc == after.netloc
    params = parse_qs(after.query)
    assert params.pop('authSource') == [auth_source]
    original = parse_qs(before.query)
    original.pop('authSource', None)
    assert params == original


def archive(root, name, size, mtime):
    path = root / ('teavpn-' + name + '.tar.age')
    path.write_bytes(b'x' * size)
    path.with_suffix(path.suffix + '.sha256').write_text('placeholder')
    os.utime(path, (mtime, mtime))
    return path


def test_local_retention_preserves_newest_even_when_oversized(tmp_path, monkeypatch):
    monkeypatch.setattr(backup.time, 'time', lambda: 1000)
    latest = archive(tmp_path, 'latest', 20, 999)
    old = archive(tmp_path, 'old', 5, 998)
    backup.retain_local(tmp_path, days=7, max_bytes=10)
    assert latest.exists()
    assert not old.exists()
    assert not old.with_suffix(old.suffix + '.sha256').exists()


def test_local_retention_uses_actual_retained_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(backup.time, 'time', lambda: 1000)
    latest = archive(tmp_path, 'latest', 4, 999)
    oversized = archive(tmp_path, 'oversized', 8, 998)
    earlier_small = archive(tmp_path, 'earlier-small', 3, 997)
    backup.retain_local(tmp_path, days=7, max_bytes=8)
    assert latest.exists() and earlier_small.exists()
    assert not oversized.exists()
