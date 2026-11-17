#!/usr/bin/env python3
"""Checked overlay for replacing the published VPN country catalog."""
import deploy_checked_api_release as base

API = {'api/services/relay_routing.py', 'api/services/mobile_profiles.py',
       'api/services/router_fleet.py', 'api/server.py', 'api/services/client_template.json'}
original_validate = base.validate_payload


def validate_payload(payload):
    result = original_validate(payload)
    if set(result['files']) != API:
        raise ValueError('Complete reviewed country overlay required')
    return result


if __name__ == '__main__':
    base.REQUIRED = API
    base.validate_payload = validate_payload
    base.main()
