#!/usr/bin/env python3
"""Checked API overlay for observed country failover metadata only."""
import deploy_checked_api_release as base

API = {'api/services/relay_routing.py', 'api/services/country_failover.py',
       'api/services/router_devices.py', 'api/services/mobile_account.py', 'api/node_health.py',
       'api/services/pinned_ru/compiler.py'}
original_validate = base.validate_payload


def validate_payload(payload):
    result = original_validate(payload)
    if set(result['files']) != API:
        raise ValueError('Only the complete reviewed country metadata overlay is accepted')
    return result


if __name__ == '__main__':
    base.REQUIRED = API
    base.validate_payload = validate_payload
    base.main()
