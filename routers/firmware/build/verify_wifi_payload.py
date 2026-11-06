#!/usr/bin/env python3
"""Inspect private Wi-Fi bootstrap bytes and ownership inside a final image.

Only one regular tar member is copied into an owner-private temporary directory.
The existing ImageBuilder's unsquashfs reads it inside an offline, read-only
container. No filesystem from the image is extracted and no router is contacted.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import tarfile
import tempfile

import build
import wifi_profile


IMAGE = 'teavpn-openwrt-builder:25.12.6'
UNSQUASHFS = '/work/openwrt-imagebuilder-25.12.6-mediatek-filogic.Linux-x86_64/staging_dir/host/bin/unsquashfs4'
KEEP_D = 'lib/upgrade/keep.d/teavpn'
MARKERS = ('etc/teavpn/bootstrap-applied', 'etc/teavpn/bootstrap-root-applied')
KEPT_PATHS = {'/etc/teavpn/settings.json', '/etc/teavpn/device.json',
              '/etc/teavpn/bootstrap.json', *('/' + path for path in MARKERS)}


def _manifest(value):
    if not isinstance(value, list) or len(value) != len(wifi_profile.BOOTSTRAP_FILES):
        raise ValueError('Exactly three verified bootstrap files are required')
    result = {}
    for item in value:
        if not isinstance(item, dict):
            raise ValueError('Invalid bootstrap manifest entry')
        name = item.get('path')
        if name not in wifi_profile.BOOTSTRAP_FILES or name in result:
            raise ValueError('Unexpected or duplicate bootstrap manifest path')
        if (not isinstance(item.get('sha256'), str) or not re.fullmatch(r'[a-f0-9]{64}', item['sha256'])
                or item.get('mode') != format(wifi_profile.BOOTSTRAP_FILES[name], '04o')
                or type(item.get('size')) is not int or not 0 < item['size'] <= 128 * 1024):
            raise ValueError('Invalid bootstrap manifest digest, mode or size')
        result[name] = item
    return result


def _listing(data):
    """Read unsquashfs -lln's numeric, locale-independent metadata only."""
    result = {}
    for line in data.decode('utf-8', errors='strict').splitlines():
        parts = line.split(None, 5)
        if len(parts) != 6 or not re.fullmatch(r'[bcdlps-][rwxStTs-]{9}', parts[0]):
            continue
        if not re.fullmatch(r'[0-9]+/[0-9]+', parts[1]) or not parts[2].isdigit():
            raise ValueError('Unsupported numeric SquashFS ownership metadata')
        name = parts[5].split(' -> ', 1)[0]
        if not name.startswith('squashfs-root/'):
            continue
        name = name[len('squashfs-root/'):]
        if name in result:
            raise ValueError('Duplicate SquashFS metadata path')
        uid, gid = map(int, parts[1].split('/'))
        result[name] = {'permissions': parts[0], 'uid': uid, 'gid': gid, 'size': int(parts[2])}
    return result


def _read_root_member(sysupgrade, destination, lock):
    build.validate_sysupgrade_archive(sysupgrade, lock)
    expected = 'sysupgrade-' + lock['profile'] + '/root'
    with tarfile.open(sysupgrade, 'r:') as archive:
        members = [member for member in archive.getmembers() if member.name == expected]
        if len(members) != 1 or not members[0].isreg() or not 0 < members[0].size < 0x4E00000:
            raise ValueError('Expected exactly one bounded regular root filesystem')
        source = archive.extractfile(members[0])
        if source is None:
            raise ValueError('Root filesystem could not be read')
        descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        total = 0
        with source, os.fdopen(descriptor, 'wb') as output:
            while chunk := source.read(1024 * 1024):
                total += len(chunk)
                if total > members[0].size:
                    raise ValueError('Root filesystem exceeds its declared size')
                output.write(chunk)
        with destination.open('rb') as root:
            is_squashfs = root.read(4) == b'hsqs'
        if total != members[0].size or not is_squashfs:
            raise ValueError('Root filesystem is not the expected SquashFS')
        destination.chmod(0o600)


def verify_final_payload(sysupgrade, bootstrap_manifest, workvolume):
    """Return only hashes, ownership and booleans; never print private bytes."""
    sysupgrade = Path(sysupgrade)
    if (sysupgrade.is_symlink() or not sysupgrade.is_file()
            or stat.S_IMODE(sysupgrade.stat().st_mode) != 0o600):
        raise ValueError('Private sysupgrade must be an owner-only regular file')
    if not isinstance(workvolume, str) or not re.fullmatch(r'teavpn-[a-zA-Z0-9_.-]+', workvolume):
        raise ValueError('Unexpected ImageBuilder volume')
    expected = _manifest(bootstrap_manifest)
    lock = build.validate_lock(build.read_json(build.LOCK_PATH))
    before = build.sha256(sysupgrade)
    size = sysupgrade.stat().st_size
    with tempfile.TemporaryDirectory(prefix='teavpn-private-payload-') as temporary:
        job = Path(temporary).resolve()
        job.chmod(0o700)
        root = job / 'root.squashfs'
        _read_root_member(sysupgrade, root, lock)
        base = ['docker', 'run', '--rm', '--pull=never', '--platform=linux/amd64',
                '--cap-drop=ALL', '--security-opt=no-new-privileges', '--network=none',
                '--read-only', '--user', str(os.getuid()) + ':' + str(os.getgid()),
                '--env', 'LC_ALL=C', '--env', 'TZ=UTC',
                '--mount', 'type=volume,source=' + workvolume + ',target=/work,readonly',
                '--mount', 'type=bind,source=' + str(job) + ',target=/job,readonly',
                IMAGE, UNSQUASHFS]

        def inspect(arguments):
            completed = subprocess.run(base + arguments, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
            if completed.returncode:
                raise ValueError('Offline SquashFS inspection failed; private diagnostics withheld')
            return completed.stdout

        names = list(expected) + [KEEP_D, *MARKERS]
        listing = _listing(inspect(['-lln', '-no-progress', '/job/root.squashfs', *names]))
        files = []
        for name, wanted in expected.items():
            actual = listing.get(name)
            mode = wifi_profile.BOOTSTRAP_FILES[name]
            if (actual is None or actual['permissions'] != stat.filemode(stat.S_IFREG | mode)
                    or actual['uid'] != 0 or actual['gid'] != 0 or actual['size'] != wanted['size']):
                raise ValueError('Packed bootstrap file type, permissions, ownership or size differs')
            data = inspect(['-cat', '-no-progress', '/job/root.squashfs', name])
            digest = hashlib.sha256(data).hexdigest()
            if digest != wanted['sha256'] or len(data) != wanted['size']:
                raise ValueError('Packed bootstrap bytes differ from the initial stage')
            files.append({'path': name, 'sha256': digest, 'size': len(data),
                          'mode': format(mode, '04o'), 'uid': 0, 'gid': 0, 'type': 'regular'})
        keep = listing.get(KEEP_D)
        if (keep is None or keep['permissions'] != '-rw-r--r--'
                or keep['uid'] != 0 or keep['gid'] != 0 or not 0 < keep['size'] < 16384):
            raise ValueError('Bootstrap upgrade keep-list is missing or unsafe')
        kept_data = inspect(['-cat', '-no-progress', '/job/root.squashfs', KEEP_D])
        kept = {line.split('#', 1)[0].strip() for line in kept_data.decode('utf-8').splitlines()}
        if not KEPT_PATHS.issubset(kept):
            raise ValueError('Upgrade keep-list does not retain bootstrap state')
        if any(name in listing for name in MARKERS):
            raise ValueError('Pristine image must not contain applied bootstrap markers')
        if build.sha256(sysupgrade) != before or sysupgrade.stat().st_size != size:
            raise ValueError('Sysupgrade changed during private payload verification')
        return {'version': 1, 'sysupgrade_sha256': before, 'sysupgrade_size': size,
                'root_squashfs_sha256': build.sha256(root), 'files': sorted(files, key=lambda item: item['path']),
                'keep_d_retains_bootstrap': True, 'markers_absent': True,
                'keep_d_sha256': hashlib.sha256(kept_data).hexdigest(),
                'network_used': False, 'hardware_tested': False}
