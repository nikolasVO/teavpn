"""Check every Mach-O object in an Apple archive before packaging it."""
import re
import subprocess

MINIMUM_IOS = '17.0'


def verify_archive(path, target):
    platform = '7' if target.startswith('ios-simulator-') else '2'
    if target != 'ios-arm64' and not target.startswith('ios-simulator-'):
        raise ValueError('Expected an iOS device or simulator target')
    architecture = target.rsplit('-', 1)[-1]
    actual = subprocess.check_output(['xcrun', 'lipo', '-archs', str(path)], text=True).split()
    if actual != [architecture]:
        raise ValueError(f'Unexpected architecture in {path.name}: {actual}')
    output = subprocess.check_output(['xcrun', 'otool', '-l', str(path)], text=True)
    objects = len(re.findall(r'^Load command 0$', output, re.MULTILINE))
    commands = re.findall(r'^\s*cmd LC_BUILD_VERSION\n(.*?)(?=^Load command |\Z)',
                          output, re.MULTILINE | re.DOTALL)
    if not objects or len(commands) != objects:
        raise ValueError(f'Missing deployment metadata in {path.name}')
    for command in commands:
        minimum = re.search(r'^\s*minos\s+(\S+)', command, re.MULTILINE)
        system = re.search(r'^\s*platform\s+(\S+)', command, re.MULTILINE)
        if not minimum or minimum[1] != MINIMUM_IOS or not system or system[1] != platform:
            raise ValueError(f'Every object in {path.name} must target {target}, iOS {MINIMUM_IOS}')
    return {'object_count': objects, 'minimum_ios': MINIMUM_IOS, 'platform': int(platform)}
