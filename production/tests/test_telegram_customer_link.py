"""Bounded customer-link operator tests; no live database, keys or messages."""
import copy
import importlib.util
import json
from pathlib import Path
import stat
from types import SimpleNamespace
import uuid

from bson import BSON, ObjectId
from pymongo.errors import DuplicateKeyError
import pytest

SOURCE = Path(__file__).resolve().parents[2] / 'deploy/teavpn/link_telegram_customer.py'
SPEC = importlib.util.spec_from_file_location('telegram_customer_link_operator', SOURCE)
operator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(operator)
ALIAS = '123456789'
CANONICAL = '987654321'
USER_ID = 'b8072cab-601c-464d-bcba-ae00291128cc'
REASON = 'Owner explicitly requested shared customer access'


def matches(document, query):
    for key, value in query.items():
        if key == '$or':
            if not any(matches(document, alternative) for alternative in value):
                return False
        elif isinstance(value, dict) and '$exists' in value:
            if (key in document) != value['$exists']:
                return False
        elif document.get(key) != value:
            return False
    return True


class Cursor(list):
    def limit(self, count):
        return Cursor(self[:count])


class Collection:
    def __init__(self, name):
        self.name = name
        self.documents = []
        self.indexes = [{'key': {field: 1}, 'unique': True,
                         'partialFilterExpression': {field: {'$type': 'string'}}}
                        for field in ('id', 'identity_key')] if name == 'users' else []

    def list_indexes(self):
        return copy.deepcopy(self.indexes)

    def find(self, query, **kwargs):
        return Cursor(copy.deepcopy(row) for row in self.documents if matches(row, query))

    def find_one(self, query, **kwargs):
        return next(iter(self.find(query)), None)

    def insert_one(self, document, **kwargs):
        assert self.name in ('users', 'account_link_operations'), 'Unrelated collection write'
        fields = ['_id'] + [next(iter(index['key'])) for index in self.indexes]
        if any(any(field in document and document[field] == old.get(field) for field in fields)
               for old in self.documents):
            raise DuplicateKeyError('synthetic duplicate')
        row = copy.deepcopy(document)
        row.setdefault('_id', ObjectId())
        self.documents.append(row)

    def update_one(self, query, change, **kwargs):
        assert self.name == 'users'
        assert change == {'$inc': {'account_link_generation': 1}}
        row = next((item for item in self.documents if matches(item, query)), None)
        if row is None:
            return SimpleNamespace(modified_count=0)
        row['account_link_generation'] = row.get('account_link_generation', 0) + 1
        return SimpleNamespace(modified_count=1)


class Database:
    def __init__(self):
        for name in ('users', 'admins', 'account_link_operations', *operator.BINDINGS):
            setattr(self, name, Collection(name))

    def __getitem__(self, name):
        return getattr(self, name)

    def __getattr__(self, name):
        raise AssertionError('Unexpected collection access: ' + name)


def documents(db):
    return {name: copy.deepcopy(value.documents) for name, value in vars(db).items()}


@pytest.fixture
def database(monkeypatch):
    db = Database()
    db.users.documents.append({'_id': ObjectId(), 'id': USER_ID, 'telegram_id': CANONICAL,
        'identity_key': 'telegram:' + CANONICAL, 'status': 'active', 'balance_minor': 1200,
        'balance': 12, 'balance_currency': 'USD',
        'subscription': {'status': 'active', 'plan_name': 'Existing entitlement', 'devices_limit': 1}})
    db.admins.documents.append({'_id': ObjectId(), 'id': str(uuid.uuid4()), 'telegram_id': CANONICAL,
        'role': 'support', 'status': 'active', 'password_hash': 'private-existing-admin-hash'})
    db.xray_clients.documents.append({'_id': ObjectId(), 'id': 'existing-profile', 'user_id': USER_ID,
        'uuid': str(uuid.uuid4()), 'sub_token': 'private-existing-subscription', 'ownership': 'router_operator',
        'operator_grant_id': 'existing-grant', 'status': 'active', 'expires_at': None,
        'traffic_used_bytes': 123456789})
    db.router_operator_grants.documents.append({'_id': ObjectId(), 'id': 'existing-grant',
        'user_id': USER_ID, 'xray_client_id': 'existing-profile', 'status': 'active',
        'subscription': 'max_forever', 'issued_by': 'existing-admin', 'reason': 'Existing grant'})
    db.router_devices.documents.append({'_id': ObjectId(), 'id': 'existing-router', 'user_id': USER_ID,
        'xray_client_id': 'existing-profile', 'token_hash': 'private-existing-router-hash', 'status': 'active'})

    def transaction(db, operation):
        before = documents(db)
        try:
            return operation(None)
        except BaseException:
            for name, values in before.items():
                db[name].documents = values
            raise
    monkeypatch.setattr(operator, 'transaction', transaction)
    return db


def link(db, tmp_path, **kwargs):
    return operator.link(db, ALIAS, CANONICAL, USER_ID, REASON,
                         backup_directory=tmp_path / 'backups', **kwargs)


def test_default_is_read_only_dry_run_without_backup(database, tmp_path):
    before = documents(database)
    result = link(database, tmp_path)
    assert not result['applied'] and not result['already_linked']
    assert result['canonical_user_id'] == USER_ID and result['resources_moved'] == 0
    assert result['binding_counts']['xray_clients'] == 1
    assert documents(database) == before and not (tmp_path / 'backups').exists()


def test_additive_link_preserves_credentials_money_entitlements_and_admins(database, tmp_path):
    before = documents(database)
    result = link(database, tmp_path, apply=True, username='Example_app')
    assert result['applied'] and result['telegram_consent_required']
    assert len(database.users.documents) == 2
    target, alias = database.users.documents
    assert target == {**before['users'][0], 'account_link_generation': 1}
    assert alias['id'] != target['id'] and str(uuid.UUID(alias['id'])) == alias['id']
    assert alias['telegram_id'] == ALIAS and alias['identity_key'] == 'telegram:' + ALIAS
    assert alias['canonical_user_id'] == USER_ID and alias['status'] == 'active'
    assert alias['balance_minor'] == alias['balance'] == 0 and alias['balance_currency'] == 'USD'
    assert alias['subscription'] == {'status': 'inactive', 'devices_limit': 0}
    assert not any(key in alias for key in ('password_hash', 'email', 'role', 'uuid', 'sub_token'))
    assert alias['username'] == 'Example_app'
    for name in ('admins', *operator.BINDINGS):
        assert database[name].documents == before[name]
    assert len(database.account_link_operations.documents) == 1
    operation = database.account_link_operations.documents[0]
    assert operation['alias_user_id'] == alias['id'] and operation['reason'] == REASON
    assert operation['alias_fingerprint'] == operator.fingerprint({k: v for k, v in alias.items() if k != '_id'})
    output = json.dumps(result)
    for secret in ('private-existing-admin-hash', 'private-existing-router-hash', 'private-existing-subscription'):
        assert secret not in output


def test_backup_is_private_bson_with_exact_target_absence_and_bindings(database, tmp_path):
    before = documents(database)
    result = link(database, tmp_path, apply=True)
    filename = Path(result['backup']['path'])
    assert stat.S_IMODE(filename.stat().st_mode) == 0o600
    assert stat.S_IMODE(filename.parent.stat().st_mode) == 0o700
    snapshot = BSON(filename.read_bytes()).decode()['snapshot']
    assert snapshot['source_absent'] and snapshot['alias_user'] is None
    assert snapshot['canonical_user'] == before['users'][0]
    assert snapshot['admins'] == before['admins']
    assert snapshot['resources']['xray_clients'][0]['sub_token'] == 'private-existing-subscription'
    assert snapshot['bindings_fingerprint'] == result['bindings_fingerprint']


def test_repeat_is_exact_idempotent_without_new_generation_backup_or_audit(database, tmp_path):
    first = link(database, tmp_path, apply=True)
    before = documents(database)
    files = list((tmp_path / 'backups').iterdir())
    second = link(database, tmp_path, apply=True)
    assert second['already_linked'] and not second['applied']
    assert second['operation_id'] == first['operation_id']
    assert documents(database) == before and list((tmp_path / 'backups').iterdir()) == files


def test_repeat_after_native_login_preserves_observation_fields(database, tmp_path):
    link(database, tmp_path, apply=True)
    alias = database.users.documents[-1]
    alias.update(mobile_auth_generation=3, last_login_at='2026-11-08T10:00:00+00:00',
                 last_seen_at='2026-11-08T10:05:00+00:00')
    before = documents(database)
    assert link(database, tmp_path, apply=True)['already_linked']
    assert documents(database) == before


@pytest.mark.parametrize('change', [{'canonical_user_id': str(uuid.uuid4())}, {'password_hash': 'new-credential'},
                                   {'role': 'superadmin'}, {'identity_key': 'telegram:111111111'}])
def test_repeat_refuses_link_credential_and_privilege_changes(database, tmp_path, change):
    link(database, tmp_path, apply=True)
    database.users.documents[-1].update(change)
    before = documents(database)
    with pytest.raises(ValueError):
        link(database, tmp_path, apply=True)
    assert documents(database) == before


@pytest.mark.parametrize('value', [True, False, 0, -1, '0', '0123', '12 ', ' 12', '１２３', '١٢٣', '1.0', 1.0, 2 ** 52])
def test_invalid_numeric_id_is_refused_without_writes(database, tmp_path, value):
    before = documents(database)
    with pytest.raises(ValueError, match='Telegram user ID'):
        operator.link(database, value, CANONICAL, USER_ID, REASON, apply=True, backup_directory=tmp_path / 'backups')
    assert documents(database) == before


@pytest.mark.parametrize('change', [
    {'status': 'banned'}, {'canonical_user_id': str(uuid.uuid4())}, {'canonical_user_id': None},
    {'role': 'superadmin'}, {'identity_key': 'telegram:111111111'}, {'telegram_id': int(CANONICAL)},
    {'account_link_generation': True}, {'id': 'not-a-uuid'},
])
def test_unavailable_or_conflicting_target_cannot_be_linked(database, tmp_path, change):
    database.users.documents[0].update(change)
    before = documents(database)
    with pytest.raises(ValueError):
        link(database, tmp_path, apply=True)
    assert documents(database) == before and not (tmp_path / 'backups').exists()


def test_numeric_string_duplicate_identity_is_ambiguous(database, tmp_path):
    database.users.documents.append({'_id': ObjectId(), 'id': str(uuid.uuid4()), 'telegram_id': int(CANONICAL)})
    with pytest.raises(ValueError, match='Ambiguous'):
        link(database, tmp_path, apply=True)
    assert not database.account_link_operations.documents


def test_existing_source_customer_is_never_implicitly_merged(database, tmp_path):
    database.users.documents.append({'_id': ObjectId(), 'id': str(uuid.uuid4()), 'telegram_id': ALIAS,
        'identity_key': 'telegram:' + ALIAS, 'status': 'active'})
    before = documents(database)
    with pytest.raises(ValueError, match='Existing source account'):
        link(database, tmp_path, apply=True)
    assert documents(database) == before


def test_legacy_source_profile_is_not_orphaned(database, tmp_path):
    database.xray_clients.documents.append({'id': 'legacy', 'telegram_id': ALIAS})
    with pytest.raises(ValueError, match='direct resources'):
        link(database, tmp_path, apply=True)
    assert len(database.users.documents) == 1


def test_modified_alias_is_not_assumed_idempotent(database, tmp_path):
    link(database, tmp_path, apply=True)
    database.users.documents[-1]['balance_minor'] = 100
    with pytest.raises(ValueError, match='unchanged'):
        link(database, tmp_path, apply=True)


def test_alias_with_direct_resource_requires_explicit_migration(database, tmp_path):
    link(database, tmp_path, apply=True)
    database.router_devices.documents.append({'id': 'unreviewed-device', 'user_id': database.users.documents[-1]['id']})
    with pytest.raises(ValueError, match='direct resources'):
        link(database, tmp_path, apply=True)


def test_missing_unique_index_fails_without_creating_indexes(database, tmp_path):
    database.users.indexes.pop()
    before = documents(database)
    with pytest.raises(ValueError, match='unique users index'):
        link(database, tmp_path, apply=True)
    assert documents(database) == before and len(database.users.indexes) == 1


def test_changed_authorization_after_backup_aborts_transaction(database, tmp_path, monkeypatch):
    original = operator.transaction
    def concurrent_revocation(db, operation):
        db.router_operator_grants.documents[0]['status'] = 'revoked'
        return original(db, operation)
    monkeypatch.setattr(operator, 'transaction', concurrent_revocation)
    with pytest.raises(ValueError, match='changed after backup'):
        link(database, tmp_path, apply=True)
    assert len(database.users.documents) == 1
    assert 'account_link_generation' not in database.users.documents[0]
    assert not database.account_link_operations.documents


def test_cas_failure_does_not_create_alias(database, tmp_path, monkeypatch):
    monkeypatch.setattr(database.users, 'update_one', lambda *a, **kw: SimpleNamespace(modified_count=0))
    with pytest.raises(ValueError, match='changed before linking'):
        link(database, tmp_path, apply=True)
    assert len(database.users.documents) == 1 and not database.account_link_operations.documents


def test_audit_collision_rolls_back_alias_and_generation(database, tmp_path, monkeypatch):
    def collision(*args, **kwargs):
        raise DuplicateKeyError('synthetic concurrent operation')
    monkeypatch.setattr(database.account_link_operations, 'insert_one', collision)
    before = documents(database)
    with pytest.raises(ValueError, match='collided'):
        link(database, tmp_path, apply=True)
    assert documents(database) == before


def test_insecure_backup_directory_prevents_all_database_writes(database, tmp_path):
    directory = tmp_path / 'backups'
    directory.mkdir(mode=0o755)
    directory.chmod(0o755)
    before = documents(database)
    with pytest.raises(ValueError, match='private'):
        link(database, tmp_path, apply=True)
    assert documents(database) == before


def test_symlink_backup_directory_is_refused(database, tmp_path):
    other = tmp_path / 'other'
    other.mkdir(mode=0o700)
    (tmp_path / 'backups').symlink_to(other)
    with pytest.raises(ValueError, match='private'):
        link(database, tmp_path, apply=True)
    assert len(database.users.documents) == 1


def test_cli_requires_root_before_reading_operator_credentials(monkeypatch):
    monkeypatch.setattr(operator.os, 'geteuid', lambda: 501)
    with pytest.raises(SystemExit) as error:
        operator.main(['--telegram-id', ALIAS, '--canonical-telegram-id', CANONICAL,
                       '--expected-user-id', USER_ID, '--reason', REASON])
    assert error.value.code == 2
