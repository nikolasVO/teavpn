#!/usr/bin/env python3
"""Link one NEW Telegram customer identity to an existing customer, root only.

Dry-run is the default. Deploy canonical_user_id-aware customer authentication
before --apply. This is deliberately not a general account/resource migration:
an existing unlinked source account is refused. No administrator, VPN resource,
credential, subscription, payment or session is changed. Telegram signatures
and consent remain required by the normal authentication endpoints.

The private BSON before-image and immutable operation record support operator
recovery. There is intentionally no blind rollback command: later activity must
be reviewed before removing the alias or reverting the generation counter.
"""
import argparse
import copy
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import uuid

from bson import BSON, json_util
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

OPERATOR = Path('/etc/teavpn/mongo-operator.json')
BACKUPS = Path('/var/backups/teavpn/customer-links')
LOCK = Path('/run/lock/teavpn-customer-links.lock')
CREATOR = 'root_telegram_customer_link'
MAX_RECORDS = 1000

# Only ownership/authorization/credential fields are fingerprinted. Telemetry
# and byte counters continue updating while the operator prepares this link.
BINDINGS = {
    'orders': ('id', 'user_id', 'status', 'settled_at', 'devices', 'duration_days', 'is_lifetime', 'type', 'amount', 'currency'),
    'certificates': ('id', 'user_id', 'order_id', 'xray_client_id', 'status', 'expires_at', 'auto_renew'),
    'xray_clients': ('id', 'user_id', 'telegram_id', 'uuid', 'sub_token', 'ownership', 'order_id', 'router_test_grant_id', 'operator_grant_id', 'status', 'expires_at', 'traffic_limit_gb', 'is_service'),
    'router_devices': ('id', 'user_id', 'xray_client_id', 'active_client_key', 'token_hash', 'token_expires_at', 'status', 'fleet_agent_id', 'fleet_router_id', 'owner_type'),
    'router_test_grants': ('id', 'user_id', 'xray_client_id', 'active_user_key', 'purpose', 'status', 'created_at', 'expires_at'),
    'router_operator_grants': ('id', 'user_id', 'xray_client_id', 'operation_key', 'purpose', 'issued_by', 'reason', 'subscription', 'status', 'created_at', 'expires_at'),
    'router_fleet_agents': ('id', 'owner_user_id', 'owner_device_id', 'router_id', 'status', 'token_hash', 'token_expires_at'),
    'router_fleet_jobs': ('id', 'owner_user_id', 'owner_device_id', 'router_id', 'assigned_agent_id', 'action', 'status'),
}


def telegram_id_value(value):
    if (isinstance(value, bool) or not isinstance(value, (str, int))
            or not str(value).isascii() or not str(value).isdigit()
            or str(value).startswith('0') or not 0 < int(value) < 2 ** 52):
        raise ValueError('A canonical positive Telegram user ID is required')
    return str(value)


def canonical_uuid(value):
    try:
        if not isinstance(value, str) or str(uuid.UUID(value)) != value:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise ValueError('A canonical customer UUID is required') from None
    return value


def reason_value(value):
    if (not isinstance(value, str) or value != value.strip() or not 3 <= len(value) <= 256
            or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise ValueError('An audit reason of 3–256 printable characters is required')
    return value


def identity_query(telegram_id):
    return {'$or': [{'telegram_id': telegram_id}, {'telegram_id': int(telegram_id)},
                    {'identity_key': 'telegram:' + telegram_id}]}


def rows(db, collection, query, session=None):
    result = list(db[collection].find(query, session=session).limit(MAX_RECORDS + 1))
    if len(result) > MAX_RECORDS:
        raise ValueError('Bounded operator record limit exceeded: ' + collection)
    return result


def fingerprint(value):
    encoded = json_util.dumps(value, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(encoded.encode()).hexdigest()


def alias_fingerprint(alias):
    # Native authentication maintains the identity's login generation while
    # resource authorization resolves canonical_user_id. These observations
    # may change without changing the reviewed customer binding or privileges.
    observed = {'_id', 'mobile_auth_generation', 'last_login_at', 'last_seen_at'}
    generation = alias.get('mobile_auth_generation', 0)
    if isinstance(generation, bool) or not isinstance(generation, int) or generation < 0:
        raise ValueError('Invalid mobile authentication generation')
    return fingerprint({key: value for key, value in alias.items() if key not in observed})


def ordered(values):
    return sorted(values, key=fingerprint)


def exact_customer(db, telegram_id, session=None):
    found = rows(db, 'users', identity_query(telegram_id), session)
    if len(found) > 1:
        raise ValueError('Ambiguous Telegram customer identity')
    if not found:
        return None
    user = found[0]
    canonical_uuid(user.get('id'))
    if (user.get('telegram_id') != telegram_id or user.get('identity_key') != 'telegram:' + telegram_id
            or user.get('status') != 'active' or user.get('role') not in (None, 'user')):
        raise ValueError('Customer identity is inactive or conflicting')
    return user


def require_indexes(db):
    indexes = list(db.users.list_indexes())
    for field in ('id', 'identity_key'):
        if not any(list(index['key'].items()) == [(field, 1)] and index.get('unique')
                   and index.get('partialFilterExpression') in (None, {field: {'$type': 'string'}})
                   for index in indexes):
            raise ValueError('Required existing unique users index is missing: ' + field)


def inspect(db, telegram_id, canonical_telegram_id, expected_user_id, session=None):
    telegram_id = telegram_id_value(telegram_id)
    canonical_telegram_id = telegram_id_value(canonical_telegram_id)
    canonical_uuid(expected_user_id)
    if telegram_id == canonical_telegram_id:
        raise ValueError('Two distinct Telegram identities are required')
    require_indexes(db)
    target = exact_customer(db, canonical_telegram_id, session)
    if not target or target['id'] != expected_user_id or 'canonical_user_id' in target:
        raise ValueError('Canonical customer must be the expected active non-alias account')
    generation = target.get('account_link_generation', 0)
    if isinstance(generation, bool) or not isinstance(generation, int) or generation < 0:
        raise ValueError('Invalid customer link generation')
    alias = exact_customer(db, telegram_id, session)
    operation_id = 'telegram-customer-link:' + telegram_id + ':' + expected_user_id
    prior = db.account_link_operations.find_one({'_id': operation_id}, session=session)
    if alias:
        if (alias.get('canonical_user_id') != expected_user_id or alias.get('created_by') != CREATOR
                or alias.get('created_by_operation') != operation_id or not prior
                or prior.get('alias_user_id') != alias['id']
                or prior.get('canonical_user_id') != expected_user_id
                or prior.get('alias_fingerprint') != alias_fingerprint(alias)):
            raise ValueError('Existing source account is not this exact unchanged customer link')
    elif prior:
        raise ValueError('Prior operation exists but its alias is missing')
    direct = []
    for name, fields in BINDINGS.items():
        owner = 'owner_user_id' if 'owner_user_id' in fields else 'user_id'
        if alias and db[name].find_one({owner: alias['id']}, session=session):
            direct.append(name)
    # Legacy Telegram-only clients must not be silently orphaned or granted.
    if db.xray_clients.find_one(identity_query(telegram_id), session=session):
        direct.append('legacy_telegram_clients')
    if direct:
        raise ValueError('Source already has direct resources; explicit migration is required')
    resources = {}
    for name, fields in BINDINGS.items():
        owner = 'owner_user_id' if 'owner_user_id' in fields else 'user_id'
        records = rows(db, name, {owner: expected_user_id}, session)
        resources[name] = ordered([{key: row[key] for key in fields if key in row} for row in records])
    admins = ordered(rows(db, 'admins', {'$or': [identity_query(telegram_id), identity_query(canonical_telegram_id)]}, session))
    return {'canonical_user': target, 'alias_user': alias, 'source_absent': alias is None,
            'source_telegram_id': telegram_id, 'canonical_telegram_id': canonical_telegram_id,
            'operation_id': operation_id, 'resources': resources, 'admins': admins,
            'bindings_fingerprint': fingerprint({'resources': resources, 'admins': admins})}


def private_directory(path):
    path = Path(path)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) & 0o077):
        raise ValueError('Backup directory must be private and owned by the current operator')
    return path


def backup(snapshot, directory=BACKUPS):
    directory = private_directory(directory)
    destination = directory / ('customer-link-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex + '.bson')
    value = {'format_version': 1, 'created_at': datetime.now(timezone.utc), 'snapshot': snapshot}
    payload = BSON.encode(value)
    descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'wb') as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    return {'path': str(destination), 'sha256': hashlib.sha256(payload).hexdigest()}


def transaction(db, operation):
    with db.client.start_session() as session:
        return session.with_transaction(operation)


def link(db, telegram_id, canonical_telegram_id, expected_user_id, reason, *, username=None,
         apply=False, backup_directory=BACKUPS):
    reason = reason_value(reason)
    if username is not None and (not isinstance(username, str) or not re.fullmatch(r'[A-Za-z0-9_]{5,32}', username)):
        raise ValueError('A Telegram username without @ is required')
    if type(apply) is not bool:
        raise ValueError('Apply must be explicit')
    before = inspect(db, telegram_id, canonical_telegram_id, expected_user_id)
    receipt = {'applied': False, 'already_linked': not before['source_absent'],
               'telegram_id': before['source_telegram_id'], 'canonical_telegram_id': before['canonical_telegram_id'],
               'canonical_user_id': expected_user_id, 'operation_id': before['operation_id'],
               'binding_counts': {name: len(values) for name, values in before['resources'].items()},
               'bindings_fingerprint': before['bindings_fingerprint'], 'admin_records_preserved': len(before['admins']),
               'telegram_consent_required': True, 'resources_moved': 0}
    if not apply or not before['source_absent']:
        return receipt
    saved = backup(before, backup_directory)
    alias = {'id': str(uuid.uuid4()), 'telegram_id': before['source_telegram_id'],
             'identity_key': 'telegram:' + before['source_telegram_id'], 'canonical_user_id': expected_user_id,
             'status': 'active', 'auth_methods': ['telegram'], 'trust_level': 'newcomer',
             'balance': 0, 'balance_minor': 0, 'balance_currency': 'USD',
             'subscription': {'status': 'inactive', 'devices_limit': 0},
             'created_by': CREATOR, 'created_by_operation': before['operation_id'],
             'created_at': datetime.now(timezone.utc).isoformat()}
    if username:
        alias['username'] = username

    def commit(session):
        current = inspect(db, telegram_id, canonical_telegram_id, expected_user_id, session)
        if fingerprint(current) != fingerprint(before):
            raise ValueError('Customer or protected bindings changed after backup; run a fresh inspection')
        original = before['canonical_user']
        selector = {'_id': original['_id'], 'id': expected_user_id, 'status': 'active',
                    'canonical_user_id': {'$exists': False},
                    'account_link_generation': original.get('account_link_generation', {'$exists': False})}
        result = db.users.update_one(selector, {'$inc': {'account_link_generation': 1}}, session=session)
        if result.modified_count != 1:
            raise ValueError('Canonical customer changed before linking')
        db.users.insert_one(copy.deepcopy(alias), session=session)
        db.account_link_operations.insert_one({'_id': before['operation_id'], 'actor': CREATOR,
            'action': 'customer.telegram_identity_linked', 'at': alias['created_at'], 'reason': reason,
            'alias_user_id': alias['id'], 'telegram_id': alias['telegram_id'],
            'canonical_user_id': expected_user_id, 'canonical_telegram_id': before['canonical_telegram_id'],
            'alias_fingerprint': alias_fingerprint(alias), 'bindings_fingerprint': before['bindings_fingerprint'],
            'backup': saved}, session=session)

    try:
        transaction(db, commit)
    except DuplicateKeyError:
        raise ValueError('Customer identity or link operation collided; inspect before retrying') from None
    after = inspect(db, telegram_id, canonical_telegram_id, expected_user_id)
    if after['source_absent'] or after['bindings_fingerprint'] != before['bindings_fingerprint']:
        raise RuntimeError('Link committed; protected bindings require operator review using the backup')
    return {**receipt, 'applied': True, 'alias_user_id': alias['id'], 'backup': saved}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--telegram-id', required=True, help='New Telegram customer alias')
    parser.add_argument('--canonical-telegram-id', required=True)
    parser.add_argument('--expected-user-id', required=True)
    parser.add_argument('--reason', required=True)
    parser.add_argument('--username')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--operator', type=Path, default=OPERATOR)
    args = parser.parse_args(argv)
    if os.geteuid() != 0:
        parser.error('Run this operator utility as root on the API host')
    os.umask(0o077)
    info = args.operator.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError('Operator credentials must be a root-owned private regular file')
    credentials = json.loads(args.operator.read_text())
    descriptor = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with MongoClient(credentials['uri'], serverSelectionTimeoutMS=10000) as client:
            result = link(client[credentials['database']], args.telegram_id, args.canonical_telegram_id,
                          args.expected_user_id, args.reason, username=args.username, apply=args.apply)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # Driver and filesystem exceptions can contain credentials or private
        # values; only deliberate bounded diagnostics are printed.
        print(str(error) if type(error) in (ValueError, RuntimeError) else type(error).__name__, file=sys.stderr)
        sys.exit(1)
