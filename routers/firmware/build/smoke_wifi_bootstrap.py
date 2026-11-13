#!/usr/bin/env python3
"""Native OpenWrt ARM64 bootstrap check, disposable container ONLY.

docker run --rm --platform linux/arm64 --network=none \
  -e TEAVPN_BOOTSTRAP_SMOKE=1 \
  -v "$PWD/routers/firmware/build/bootstrap.sh:/bootstrap.sh:ro" \
  -v "$PWD/routers/firmware/build/smoke_wifi_bootstrap.py:/smoke.py:ro" \
  teavpn-rd23-runtime-smoke:25.12.6 /usr/bin/python3 /smoke.py

Real UCI and /etc/shadow are changed only inside the disposable container.
No host network, physical radio, account, device or production API is used.
All credentials below are public synthetic test fixtures, never device secrets.
Checks cover WPA2 passphrases down to 8 characters and explicitly open Wi-Fi;
administrator authentication remains mandatory in both modes.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


SYNTHETIC_PASSWORD = 'Synthetic-Bootstrap-Fixture-Only!'
SYNTHETIC_HASH = '$6$rounds=100000$TestFixtureSalt$IsQbUOKbzdg.UzMWzIzmR2nCwm1G3LNaBb55tcCakZJWNH8u0GJ/.hJmH3Ym3FRy403uLTMOSjIW50VQ3S8uJ1'
PROFILE = {'version': 1, 'profile_id': '0123456789abcdef', 'ssid': 'TeaVPN-Setup-01234567',
           'psk': 'SyntheticWifiFixtureKey012345678', 'root_password_hash': SYNTHETIC_HASH,
           'lan_ip': '192.168.32.1', 'country': 'RU'}
PROFILE_PATH = Path('/etc/teavpn/bootstrap.json')
MARKER = Path('/etc/teavpn/bootstrap-applied')
ROOT_MARKER = Path('/etc/teavpn/bootstrap-root-applied')
TRACKED = ['/etc/shadow', '/etc/config/network', '/etc/config/dhcp', '/etc/config/wireless', '/etc/config/firewall']
TRACE = Path('/tmp/bootstrap-smoke-order')


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def command(args, **kwargs):
    result = subprocess.run(args, capture_output=True, text=True, timeout=25, **kwargs)
    if result.returncode:
        raise RuntimeError('Native command failed: ' + Path(args[0]).name)
    return result.stdout.strip()


def root_hash():
    return next(line.split(':')[1] for line in Path('/etc/shadow').read_text().splitlines() if line.startswith('root:'))


def update_root(value):
    lines = Path('/etc/shadow').read_text().splitlines()
    for index, line in enumerate(lines):
        fields = line.split(':')
        if fields[0] == 'root':
            fields[1] = value
            lines[index] = ':'.join(fields)
    Path('/etc/shadow').write_text('\n'.join(lines) + '\n')


def fixture(both_bands=True, open_legacy=False, profile=True, stale_protected=False):
    Path('/etc/teavpn').mkdir(mode=0o700, parents=True, exist_ok=True)
    for marker in (MARKER, ROOT_MARKER):
        marker.unlink(missing_ok=True)
    PROFILE_PATH.unlink(missing_ok=True)
    for path in Path('/tmp/.uci').glob('*'):
        if path.is_file():
            path.unlink()
    Path('/etc/shadow').write_text('root::20000:1:99999:7:::\nfixture-user:*:12345:2:88888:6:::\n')
    Path('/etc/shadow').chmod(0o600)
    Path('/etc/config/network').write_text("config interface 'lan'\n option proto 'static'\n option device 'br-lan'\n option ipaddr '192.168.1.1'\n option netmask '255.255.255.0'\n")
    Path('/etc/config/dhcp').write_text("config dhcp 'lan'\n option interface 'lan'\n option ignore '0'\n")
    Path('/etc/config/firewall').write_text("config zone 'lan'\n option name 'lan'\n list network 'lan'\n option input 'ACCEPT'\n option output 'ACCEPT'\n option forward 'ACCEPT'\n")
    wireless = "config wifi-device 'radio0'\n option type 'mac80211'\n option band '2g'\n option disabled '" + ('0' if open_legacy else '1') + "'\n"
    if both_bands:
        wireless += "config wifi-device 'radio1'\n option type 'mac80211'\n option band '5g'\n option disabled '" + ('0' if open_legacy else '1') + "'\n"
    wireless += "config wifi-iface 'legacy_ap'\n option device 'radio0'\n option mode 'ap'\n option network 'lan'\n option encryption 'none'\n option ssid 'Synthetic-Legacy-AP'\n option disabled '" + ('0' if open_legacy else '1') + "'\n"
    if stale_protected:
        for name, radio in [('teavpn_setup_2g', 'radio0'), ('teavpn_setup_5g', 'radio1'), ('teavpn_direct_5g', 'radio1')]:
            wireless += ("config wifi-iface '" + name + "'\n option device '" + radio + "'\n option mode 'ap'\n"
                         " option network 'lan'\n option encryption 'psk2+ccmp'\n option key 'Synthetic-Stale-Key'\n"
                         " option ieee80211w '2'\n option disabled '1'\n")
    Path('/etc/config/wireless').write_text(wireless)
    if profile:
        PROFILE_PATH.write_text(json.dumps(PROFILE))
        PROFILE_PATH.chmod(0o600)
    TRACE.unlink(missing_ok=True)


def hook(fail_uci=''):
    result = subprocess.run(['/bin/sh', '/bootstrap.sh'], capture_output=True, text=True,
                            env={**os.environ, 'SMOKE_FAIL_UCI': fail_uci}, timeout=25)
    for secret in (PROFILE['psk'], SYNTHETIC_PASSWORD, SYNTHETIC_HASH):
        if secret:
            require(secret not in result.stdout + result.stderr, 'Hook exposed a synthetic credential')
    require(not TRACE.exists() or 'blank-root' not in TRACE.read_text(), 'Radio enabled before administrator password')
    return result.returncode


def uci_get(key):
    return command([REAL_UCI, '-q', 'get', key])


def assert_disabled():
    data = command([REAL_UCI, '-q', 'show', 'wireless'])
    sections = [line.split('=')[0] for line in data.splitlines() if line.endswith('=wifi-device') or line.endswith('=wifi-iface')]
    for section in sections:
        require(uci_get(section + '.disabled') == '1', 'Failure left an enabled radio or AP')
    require(not MARKER.exists(), 'Failure wrote the final applied marker')


def first_boot(stale_protected=False):
    fixture(open_legacy=True, stale_protected=stale_protected)
    require(hook() == 0, 'Valid first boot failed')
    require(root_hash() == SYNTHETIC_HASH, 'Bootstrap did not set the administrator hash')
    shadow = Path('/etc/shadow').read_text()
    require('fixture-user:*:12345:2:88888:6:::\n' in shadow, 'Bootstrap changed another shadow entry')
    require(':20000:1:99999:7:::' in shadow, 'Bootstrap changed root aging fields')
    require(uci_get('network.lan.ipaddr') == '192.168.32.1', 'Dedicated LAN was not configured')
    require(uci_get('network.lan.netmask') == '255.255.255.0', 'LAN netmask is incorrect')
    require(uci_get('dhcp.lan.ignore') == '0', 'LAN DHCP is disabled')
    for radio in ('radio0', 'radio1'):
        require(uci_get('wireless.' + radio + '.disabled') == '0', 'Expected radio stayed disabled')
    for name, ssid, network, radio in (('teavpn_setup_2g', 'tea_2.4', 'lan', 'radio0'),
                                       ('teavpn_setup_5g', PROFILE['ssid'], 'teavpn', 'radio1'),
                                       ('teavpn_direct_5g', 'tea_5', 'lan', 'radio1')):
        prefix = 'wireless.' + name + '.'
        require(uci_get(prefix + 'ssid') == ssid, 'SSID differs from its VPN/direct role')
        require(uci_get(prefix + 'device') == radio, 'AP is attached to the wrong band')
        if PROFILE['psk']:
            require(uci_get(prefix + 'key') == PROFILE['psk'], 'PSK mismatch between bands')
            require(uci_get(prefix + 'encryption') == 'psk2+ccmp', 'AP does not require WPA2 CCMP')
        else:
            require(uci_get(prefix + 'encryption') == 'none', 'Explicit open network did not select encryption=none')
            for option in ('key', 'ieee80211w'):
                absent = subprocess.run([REAL_UCI, '-q', 'get', prefix + option], capture_output=True, timeout=5)
                require(absent.returncode != 0 and not absent.stdout, 'Open AP retained a WPA key or PMF option')
        require(uci_get(prefix + 'network') == network, 'AP is not attached to its VPN/direct network')
        require(uci_get(prefix + 'disabled') == '0', 'Protected AP stayed disabled')
    require(uci_get('network.teavpn.device') == 'br-teavpn', 'VPN bridge missing')
    require(uci_get('network.teavpn.ipaddr') == '192.168.33.1', 'VPN subnet missing')
    require(uci_get('network.teavpn_bridge.ipv6') == '0', 'VPN bridge permits unguarded IPv6')
    require(uci_get('dhcp.teavpn.interface') == 'teavpn', 'VPN DHCP interface missing')
    require(uci_get('dhcp.teavpn.dhcp_option') == '6,192.168.33.1', 'VPN clients have the wrong DNS gateway')
    require(uci_get('firewall.teavpn_zone.network') == 'teavpn', 'VPN firewall zone missing')
    require(uci_get('firewall.teavpn_zone.forward') == 'REJECT', 'Initial VPN AP must remain local-only')
    forwarding = subprocess.run([REAL_UCI, '-q', 'get', 'firewall.teavpn_wan'], capture_output=True, timeout=5)
    require(forwarding.returncode != 0, 'Initial installer exposes unguarded VPN forwarding')
    require(uci_get('wireless.legacy_ap.disabled') == '1', 'Legacy open AP survived bootstrap')
    for path in (PROFILE_PATH, ROOT_MARKER, MARKER):
        require(path.stat().st_mode & 0o777 == 0o600, 'Private bootstrap file permission is not 0600')
    require(MARKER.read_text().strip() == PROFILE['profile_id'], 'Applied marker profile mismatch')


def valid_rpcd_login():
    first_boot()
    socket = '/tmp/bootstrap-smoke-ubus.sock'
    daemons = []
    try:
        daemons.append(subprocess.Popen(['/sbin/ubusd', '-s', socket], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        time.sleep(0.3)
        daemons.append(subprocess.Popen(['/sbin/rpcd', '-s', socket], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        time.sleep(0.5)
        value = json.loads(command(['/bin/ubus', '-s', socket, 'call', 'session', 'login', json.dumps({'username': 'root', 'password': SYNTHETIC_PASSWORD, 'timeout': 30})]))
        require(isinstance(value.get('ubus_rpc_session'), str) and len(value['ubus_rpc_session']) == 32, 'Native rpcd rejected generated root hash')
    finally:
        for daemon in reversed(daemons):
            daemon.terminate()
            daemon.wait(timeout=5)


def full_marker_preserves_user_changes():
    first_boot()
    update_root(SYNTHETIC_HASH.replace('TestFixtureSalt', 'UserChangedSalt'))
    command([REAL_UCI, 'set', 'wireless.teavpn_setup_2g.ssid=UserChangedSSID'])
    command([REAL_UCI, 'set', 'wireless.teavpn_setup_5g.ssid=UserChangedSSID'])
    command([REAL_UCI, 'set', 'wireless.teavpn_direct_5g.ssid=UserChangedDirectSSID'])
    command([REAL_UCI, 'set', 'wireless.teavpn_setup_2g.key=UserChangedKey-NotDeviceSecret'])
    command([REAL_UCI, 'commit', 'wireless'])
    before = {path: Path(path).read_bytes() for path in TRACKED}
    require(hook() == 0, 'Applied profile failed its repeat invocation')
    require(before == {path: Path(path).read_bytes() for path in TRACKED}, 'Applied marker did not preserve user settings')


def retry_preserves_changed_admin():
    fixture(both_bands=False)
    require(hook() != 0, 'Missing second band unexpectedly succeeded')
    assert_disabled()
    require(ROOT_MARKER.exists(), 'Root provisioning marker was not retained for retry')
    changed = SYNTHETIC_HASH.replace('TestFixtureSalt', 'UserChangedSalt')
    update_root(changed)
    with Path('/etc/config/wireless').open('a') as stream:
        stream.write("\nconfig wifi-device 'radio1'\n option type 'mac80211'\n option band '5g'\n option disabled '1'\n")
    require(hook() == 0, 'Retry after radio discovery failed')
    require(root_hash() == changed, 'Retry overwrote an administrator password changed after provisioning')


def invalid_profile_fails_closed():
    fixture(open_legacy=True)
    profile = dict(PROFILE, version=2)
    PROFILE_PATH.write_text(json.dumps(profile))
    require(hook() != 0, 'Unsupported on-device profile version accepted')
    assert_disabled()
    require(root_hash() == '', 'Rejected profile still changed root password')


def malformed_profile_fails_closed():
    fixture(open_legacy=True)
    PROFILE_PATH.write_text('{"version":1')
    require(hook() != 0, 'Malformed profile unexpectedly succeeded')
    assert_disabled()


def missing_profile_fails_closed():
    fixture(open_legacy=True, profile=False)
    require(hook() != 0, 'Missing profile unexpectedly succeeded')
    assert_disabled()


def commit_error_fails_closed():
    fixture(open_legacy=True)
    require(hook(fail_uci='commit-dhcp') != 0, 'Injected DHCP commit error unexpectedly succeeded')
    assert_disabled()
    require(ROOT_MARKER.exists(), 'Root marker lost after a later configuration failure')


def mismatched_marker_fails_closed():
    fixture(open_legacy=True)
    MARKER.write_text('fedcba9876543210\n')
    require(hook() != 0, 'Different profile marker unexpectedly succeeded')
    require(uci_get('wireless.radio0.disabled') == '1' and uci_get('wireless.legacy_ap.disabled') == '1', 'Marker mismatch did not disable legacy AP')


def protected_eight_character_passphrase():
    previous = PROFILE['psk']
    try:
        PROFILE['psk'] = '12345678'
        first_boot()
    finally:
        PROFILE['psk'] = previous


def open_network_removes_stale_wpa_and_keeps_admin_authentication():
    previous = PROFILE['psk']
    try:
        PROFILE['psk'] = ''
        first_boot(stale_protected=True)
        valid_rpcd_login()
    finally:
        PROFILE['psk'] = previous


def short_wpa_or_missing_admin_hash_never_enable_radios():
    for changes in ({'psk': '1234567'}, {'psk': '', 'root_password_hash': ''}):
        fixture(open_legacy=True)
        PROFILE_PATH.write_text(json.dumps(dict(PROFILE, **changes)))
        require(hook() != 0, 'Invalid Wi-Fi or administrator credentials unexpectedly succeeded')
        assert_disabled()
        require(root_hash() == '', 'Invalid credentials still changed root password')


def open_network_refuses_a_remaining_key_before_radio_enable():
    previous = PROFILE['psk']
    try:
        PROFILE['psk'] = ''
        fixture(open_legacy=True)
        require(hook(fail_uci='phantom-open-key') != 0, 'Open bootstrap ignored a remaining WPA key')
        assert_disabled()
    finally:
        PROFILE['psk'] = previous


def main():
    global REAL_UCI
    if sys.platform != 'linux' or os.environ.get('TEAVPN_BOOTSTRAP_SMOKE') != '1' or not Path('/.dockerenv').exists() or not Path('/bootstrap.sh').is_file():
        raise SystemExit('This check must run only in the documented disposable Docker container')
    REAL_UCI = shutil.which('uci')
    require(bool(REAL_UCI), 'Native UCI is missing')
    Path('/tmp/.uci').mkdir(mode=0o700, parents=True, exist_ok=True)
    Path('/var/run').mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='bootstrap-smoke-') as temporary:
        wrapper = Path(temporary) / 'uci'
        wrapper.write_text('''#!/bin/sh
for argument in "$@"; do
 case "$argument" in wireless.*.disabled=0)
  current=$(awk -F: '$1 == "root" { print $2 }' /etc/shadow)
  case "$current" in ''|'!'*|'*'*) echo blank-root >> /tmp/bootstrap-smoke-order; exit 72 ;; esac
  echo credential-before-enable >> /tmp/bootstrap-smoke-order
 ;; esac
done
if [ "${SMOKE_FAIL_UCI:-}" = commit-dhcp ] && [ "$*" = '-q commit dhcp' ]; then exit 73; fi
if [ "${SMOKE_FAIL_UCI:-}" = phantom-open-key ] && [ "$*" = '-q get wireless.teavpn_setup_2g.key' ]; then
 printf 'Synthetic-Phantom-Key\\n'; exit 0
fi
exec "$SMOKE_REAL_UCI" "$@"
''')
        wrapper.chmod(0o755)
        os.environ['SMOKE_REAL_UCI'] = REAL_UCI
        os.environ['PATH'] = temporary + ':' + os.environ.get('PATH', '/usr/sbin:/usr/bin:/sbin:/bin')
        checks = []
        for test in (first_boot, valid_rpcd_login, full_marker_preserves_user_changes, retry_preserves_changed_admin,
                     invalid_profile_fails_closed, malformed_profile_fails_closed, missing_profile_fails_closed,
                     commit_error_fails_closed, mismatched_marker_fails_closed,
                     protected_eight_character_passphrase, open_network_removes_stale_wpa_and_keeps_admin_authentication,
                     short_wpa_or_missing_admin_hash_never_enable_radios, open_network_refuses_a_remaining_key_before_radio_enable):
            try:
                test()
                checks.append({'check': test.__name__, 'passed': True})
            except Exception as error:
                checks.append({'check': test.__name__, 'passed': False,
                               'error': str(error) if isinstance(error, AssertionError) else type(error).__name__})
        report = {'native_openwrt_arm64': True, 'real_uci_and_shadow': True, 'physical_radio_tested': False,
                  'credentials_printed': False, 'checks': checks, 'passed': all(check['passed'] for check in checks)}
        print(json.dumps(report))
        return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
