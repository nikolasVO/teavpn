"""The dedicated core may expose only its exact private StatsService socket."""
from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[2] / 'deploy/teavpn/pinned_ru_runtime.py'
SPEC = importlib.util.spec_from_file_location('strict_runtime_validation', PATH)
runtime = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runtime)


def config():
    return {'inbounds': [{'tag': 'strict', 'protocol': 'vless'},
        {'tag': 'stats', 'protocol': 'dokodemo-door', 'listen': '127.0.0.1',
         'settings': {'address': '127.0.0.1'}, 'port': 19085}],
        'api': {'tag': 'api', 'services': ['StatsService']},
        'routing': {'rules': [{'type': 'field', 'inboundTag': ['stats'], 'outboundTag': 'api'}]}}


def test_exact_loopback_stats_and_vless_are_accepted():
    runtime.validate_inbounds(config())


@pytest.mark.parametrize('address', ['0.0.0.0', '::', '::1', '127.0.0.2', '193.106.175.39'])
def test_stats_cannot_expand_its_listening_address(address):
    candidate = config()
    candidate['inbounds'][1]['listen'] = address
    with pytest.raises(ValueError):
        runtime.validate_inbounds(candidate)


def test_stats_cannot_gain_handler_service_or_a_proxy_destination():
    candidate = config()
    candidate['api']['services'].append('HandlerService')
    with pytest.raises(ValueError):
        runtime.validate_inbounds(candidate)
    candidate = config()
    candidate['inbounds'][1]['settings']['address'] = '8.8.8.8'
    with pytest.raises(ValueError):
        runtime.validate_inbounds(candidate)
    candidate = config()
    candidate['inbounds'].append(deepcopy(candidate['inbounds'][1]))
    with pytest.raises(ValueError):
        runtime.validate_inbounds(candidate)


def test_stats_without_its_exact_route_is_rejected():
    candidate = config()
    candidate['routing']['rules'][0]['outboundTag'] = 'direct'
    with pytest.raises(ValueError):
        runtime.validate_inbounds(candidate)
