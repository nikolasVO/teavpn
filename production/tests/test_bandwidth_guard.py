import importlib.util
from pathlib import Path
import pytest

spec = importlib.util.spec_from_file_location('bandwidth_guard', Path(__file__).resolve().parents[2]/'deploy/teavpn/bandwidth_guard.py')
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def test_reboot_and_counter_reset_preserve_consumed_allowance():
    state = guard.advance(None, {'eth0:rx': 100, 'eth0:tx': 200}, 'boot1', 3600, 1000)
    state = guard.advance(state, {'eth0:rx': 150, 'eth0:tx': 250}, 'boot1', 3700, 1000)
    assert state['used_bytes'] == 400
    state = guard.advance(state, {'eth0:rx': 20, 'eth0:tx': 30}, 'boot2', 3800, 1000)
    assert state['used_bytes'] == 450
    state = guard.advance(state, {'eth0:rx': 10, 'eth0:tx': 20}, 'boot2', 3900, 1000)
    assert state['used_bytes'] == 480


def test_no_month_boundary_reset_and_conservative_window_expiry():
    state = guard.advance(None, {'eth0:rx': 950}, 'b', 3600, 1000)
    assert state['blocked']
    state = guard.advance(state, {'eth0:rx': 950}, 'b', 3600+guard.WINDOW+3599, 1000)
    assert state['blocked']
    state = guard.advance(state, {'eth0:rx': 950}, 'b', 7200+guard.WINDOW, 1000)
    assert not state['blocked'] and state['used_bytes'] == 0


def test_monitoring_gap_does_not_expire_unobserved_bytes():
    state = guard.advance(None, {'eth0:rx': 100}, 'b', 3600, 1000)
    state = guard.advance(state, {'eth0:rx': 1000}, 'b', guard.WINDOW+7200, 1000)
    assert state['used_bytes'] == 900 and state['blocked']


def test_regressing_clock_and_disappearing_interface_fail_closed():
    state = guard.advance(None, {'eth0:rx': 100, 'eth1:rx': 100}, 'b', 3600, 1000)
    with pytest.raises(ValueError):
        guard.advance(state, {'eth0:rx': 200, 'eth1:rx': 100}, 'b', 3599, 1000)
    with pytest.raises(ValueError):
        guard.advance(state, {'eth0:rx': 200}, 'b', 3700, 1000)
