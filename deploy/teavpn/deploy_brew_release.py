#!/usr/bin/env python3
"""Add the public TEA BREW API to the actual live tree; preserve existing services.

Uses the reviewed checked-release staging, immutable receipts and rollback.
The payload's server/router wiring must be patched from the live files.
Administration console, web assets, pool and public contest are not enabled here.
"""
import deploy_checked_api_release as base
from check_brew_api import check as functional_check

original_validate=base.validate_payload
original_check=base.check_api
original_restore=base.restore
GAME_FILES={'api/routes/tea_brew.py','api/services/private_api.py','api/services/mobile_account.py',
    'api/services/tea_brew/__init__.py','api/services/tea_brew/models.py','api/services/tea_brew/auth.py',
    'api/services/tea_brew/email_delivery.py',
    'api/services/tea_brew/service.py','api/services/tea_brew/vpn.py','api/services/tea_brew/league.py',
    'api/services/tea_brew/worker.py'}

def validate_payload(payload):
    receipt=original_validate(payload)
    files=set(receipt['files'])
    if files != base.REQUIRED | GAME_FILES:
        raise ValueError('Only the public TEA BREW overlay and required live baseline files are allowed')
    return receipt

def check_api(address,paths):
    result=original_check(address,paths)
    status,raw,headers=base.request(address,'/api/tea-brew/v1/auth/providers')
    if status!=200 or set(base.strict_json(raw))!={'apple','email_otp','telegram'} or headers.get('Cache-Control','').lower()!='no-store':
        raise RuntimeError('TEA BREW provider/cache check failed')
    for suffix in ['state','calendar','league','notifications','prizes']:
        status,_,headers=base.request(address,'/api/tea-brew/v1/'+suffix)
        if status!=401 or headers.get('Cache-Control','').lower()!='no-store':
            raise RuntimeError('TEA BREW access protection failed')
    return {**result,'brew_auth_checks':5,'brew_providers':True,'brew_guest':functional_check(address)}

def restore(metadata):
    # The previous release intentionally has no BREW endpoints.
    base.check_api=original_check
    try:
        return original_restore(metadata)
    finally:
        base.check_api=check_api

def main():
    base.validate_payload=validate_payload
    base.check_api=check_api
    base.restore=restore
    base.main()

if __name__=='__main__':main()
