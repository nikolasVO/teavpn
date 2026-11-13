#!/usr/bin/env python3
"""Update reviewed published assets without rebuilding the workspace frontend."""
import hashlib
import json
import os
import re
import shutil
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inline_catalog(text, catalog):
    matches = []
    for match in re.finditer(r"JSON\.parse\('((?:\\.|[^'\\])*)'\)", text):
        if 'TeaVPN-Android-0.2.2.apk' not in match[1]:
            continue
        value = json.loads(match[1])
        base_keys = [key for key, item in value.items() if isinstance(item, str) and '/downloads/apps/' in item]
        artifact_keys = [key for key, item in value.items() if isinstance(item, dict) and 'android' in item]
        if len(base_keys) != 1 or len(artifact_keys) != 1:
            raise ValueError('Unexpected bundled catalogue shape')
        artifacts = value[artifact_keys[0]]
        for key in artifacts:
            if key != 'android' and artifacts[key] != catalog['artifacts'][key]:
                raise ValueError('Unrelated platform metadata changed')
        value[base_keys[0]] = catalog['baseUrl']
        value[artifact_keys[0]] = catalog['artifacts']
        # Keep webpack's optimized export names, such as pc/qi, unchanged.
        encoded = json.dumps(value, separators=(',', ':'), ensure_ascii=True)
        matches.append((match.start(), match.end(), 'JSON.parse(' + json.dumps(encoded) + ')'))
    if len(matches) != 1:
        raise ValueError('Expected one embedded Android catalogue')
    start, end, replacement = matches[0]
    return text[:start] + replacement + text[end:]


def active_scripts(root):
    result = set()
    for html in root.rglob('*.html'):
        for reference in re.findall(r'''(?:src|href)=["']([^"']+\.js)["']''', html.read_text()):
            if reference.startswith('/'):
                candidate = root / reference.lstrip('/')
            elif '://' not in reference:
                candidate = html.parent / reference
            else:
                continue
            if candidate.is_file() and root in candidate.resolve().parents:
                result.add(candidate.relative_to(root).as_posix())
    return result


def renamed(name, raw):
    path = Path(name)
    value = hashlib.sha256(raw).hexdigest()
    if re.fullmatch(r'main\.[a-f0-9]{8,64}\.js', path.name):
        return path.with_name('main.' + value[:12] + '.js').as_posix()
    match = re.fullmatch(r'(.+)-[a-f0-9]{8,64}\.js', path.name)
    if not match:
        raise ValueError('Unrecognized immutable JavaScript name')
    return path.with_name(match[1] + '-' + value[:16] + '.js').as_posix()


def plan(root, catalog, tag):
    root = root.resolve()
    changes, aliases = {}, {}
    for name in sorted(active_scripts(root)):
        path = root / name
        before = path.read_text()
        after = before
        if 'TeaVPN-Android-0.2.2.apk' in after:
            after = inline_catalog(after, catalog)
            old_footer = 'Сборки от 08.11.2026'
            new_footer = 'Android обновлён 13.11.2026 · остальные сборки 08.11.2026'
            after = after.replace(old_footer, new_footer)
            after = after.replace(json.dumps(old_footer)[1:-1], json.dumps(new_footer)[1:-1])
        after = after.replace('vpntea.store', 'teavpn.cc')
        if after == before:
            continue
        encoded = after.encode()
        target = renamed(name, encoded)
        aliases[name] = target
        changes[target] = encoded
    if not aliases:
        raise ValueError('No active assets to migrate')
    documents = [p for p in root.rglob('*.html')]
    manifest = root / 'asset-manifest.json'
    if manifest.exists():
        documents.append(manifest)
    for path in documents:
        text = path.read_text()
        updated = text
        for old, new in aliases.items():
            updated = updated.replace(old, new)
        if updated != text:
            if 'integrity=' in text:
                raise ValueError('SRI requires explicit regeneration')
            changes[path.relative_to(root).as_posix()] = updated.encode()
    release_path = root / 'release.json'
    release = json.loads(release_path.read_text())
    release.update(release=tag, domain='teavpn.cc', migrated_from=release['release'])
    files = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file() and p.name != 'release.json'}
    files.update(changes)
    release['files'] = {name: {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)} for name, raw in sorted(files.items())}
    changes['release.json'] = (json.dumps(release, indent=2) + '\n').encode()
    return changes, aliases


def apply(root, catalog, tag, backup):
    root, backup = root.resolve(), backup.resolve()
    if any(p.is_symlink() for p in root.rglob('*')):
        raise ValueError('Published tree contains symlinks')
    changes, aliases = plan(root, catalog, tag)
    original = {name: digest(root / name) for name in aliases}
    backup.mkdir(parents=True, mode=0o700, exist_ok=False)
    mutable = []
    for name, raw in changes.items():
        path = root / name
        if path.exists():
            if name.endswith('.js'):
                if path.read_bytes() != raw:
                    raise ValueError('Immutable asset name collision')
                continue
            saved = backup / name
            saved.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            shutil.copy2(path, saved)
            saved.chmod(0o600)
            mutable.append(name)
    try:
        # New hashed JS exists before any HTML can reference it.
        for name, raw in changes.items():
            if not name.endswith('.js'):
                continue
            path = root / name
            if not path.exists():
                path.write_bytes(raw)
                path.chmod(0o644)
        for name, raw in changes.items():
            if name.endswith('.js'):
                continue
            path = root / name
            temporary = path.with_name('.' + path.name + '.migration')
            temporary.write_bytes(raw)
            temporary.chmod(0o644)
            os.replace(temporary, path)
        assert all(digest(root / name) == expected for name, expected in original.items())
        for name in active_scripts(root):
            if 'vpntea.store' in (root / name).read_text():
                raise ValueError('An active script still points at the retired domain')
    except Exception:
        for name in mutable:
            shutil.copy2(backup / name, root / name)
            (root / name).chmod(0o644)
        raise
    return {'changed': sorted(changes), 'asset_aliases': aliases, 'old_immutable_assets_preserved': True,
            'root': str(root), 'backup': str(backup)}
