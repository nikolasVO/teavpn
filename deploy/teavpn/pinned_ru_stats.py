"""Optional dedicated-process counters, separate from legacy counter generations."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time

DESCRIPTOR = Path('/etc/teavpn/pinned-ru-runtime.json')


def private_json(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077 or info.st_size > 1000000:
            raise ValueError('Private root runtime state required')
        return json.load(stream)


def sample():
    if not DESCRIPTOR.exists():
        return None
    from pinned_ru_runtime import private_directory, process_identity
    settings = private_json(DESCRIPTOR)
    directory = private_directory(settings['directory'])
    binary = Path(settings['binary'])
    info = binary.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022
            or hashlib.sha256(binary.read_bytes()).hexdigest() != settings['binary_sha256']):
        raise ValueError('Unreviewed strict runtime binary')
    address = settings['stats_address']
    if not isinstance(address, str) or not re.fullmatch(r'127\.0\.0\.1:[0-9]{1,5}', address) or not 1 <= int(address.split(':')[1]) <= 65535:
        raise ValueError('Strict StatsService must be loopback only')
    state = private_json(directory/'process.json')
    before = process_identity(state['pid'])
    expected = [entry.encode() for entry in state['command']]
    if not before or before['started'] != state['started'] or before['command'] != expected or expected[0] != os.fsencode(binary):
        raise ValueError('Strict runtime is not running')
    result = subprocess.run([str(binary), 'api', 'statsquery', '-s', address],
                            check=True, capture_output=True, text=True, timeout=5)
    if process_identity(state['pid']) != before or private_json(directory/'process.json') != state:
        raise ValueError('Strict runtime changed while counters were sampled')
    boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    return {'generation': boot+':'+str(state['pid'])+':'+state['started'],
            'xray': json.loads(result.stdout), 'sampled_ns': time.time_ns(),
            'billable': settings.get('accounting') == 'ingress'}
