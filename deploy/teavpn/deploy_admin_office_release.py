#!/usr/bin/env python3
"""Checked API release with the complete business console and rollback support."""
from pathlib import Path

import deploy_checked_api_release as base

ORIGINAL_VALIDATE = base.validate_payload
ORIGINAL_CHECK = base.check_api
REQUIRED = {'api/routes/admin_console.py', 'api/services/admin_console/__init__.py',
    'api/services/admin_console/access.py', 'api/services/admin_console/common.py',
    'api/services/admin_console/finance.py', 'api/services/admin_console/models.py',
    'api/services/admin_console/operations.py', 'api/services/admin_console/security.py',
    'api/services/admin_console/subscriptions.py', 'api/services/admin_console/worker.py',
    'api/routes/auth.py', 'api/routes/commerce.py', 'api/routes/public.py',
    'api/services/commerce.py', 'api/services/manual_profiles.py', 'api/services/provisioning.py',
    'api/services/router_devices.py', 'api/services/mobile_account.py',
    'api/services/retail_fulfillment.py', 'api/services/xhub_payments.py', 'web/admin/office/index.html'}


def validate_payload(payload):
    result = ORIGINAL_VALIDATE(payload)
    if not REQUIRED <= result['files'].keys():
        raise ValueError('The complete administration API and office page are required')
    return result


def check_api(address, original_paths):
    result = ORIGINAL_CHECK(address, original_paths)
    for suffix in ('me', 'finance', 'customers', 'subscriptions', 'routers', 'staff'):
        status, _, headers = base.request(address, '/api/admin/console/' + suffix)
        if status != 401 or headers.get('Cache-Control', '').lower() != 'no-store':
            raise RuntimeError('Administration authentication/cache protection failed: ' + suffix)
    return {**result, 'office_auth_checks': 6}


def configure():
    base.validate_payload = validate_payload
    base.check_api = check_api


if __name__ == '__main__':
    configure()
    base.main()
