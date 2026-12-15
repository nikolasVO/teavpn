import mongomock
import pytest
from pymongo.errors import DuplicateKeyError

from migrate_provisioning_job_index import migrate


def legacy_queue():
    jobs = mongomock.MongoClient().db.provisioning_jobs
    jobs.create_index('id', unique=True)
    jobs.insert_one({'_id': 'existing-invite', 'status': 'done'})
    return jobs


def test_legacy_index_rejects_second_canonical_job_and_migration_repairs_it():
    jobs = legacy_queue()
    with pytest.raises(DuplicateKeyError):
        jobs.insert_one({'_id': 'paid-order-1', 'status': 'pending'})
    before = list(jobs.find({}))
    assert migrate(jobs, apply=True)['documents_changed'] == 0
    assert list(jobs.find({})) == before
    jobs.insert_one({'_id': 'paid-order-1', 'status': 'pending'})
    jobs.insert_one({'_id': 'paid-order-2', 'status': 'pending'})
    with pytest.raises(DuplicateKeyError):
        jobs.insert_one({'_id': 'paid-order-1'})
    jobs.insert_one({'_id': 'legacy-1', 'id': 'explicit-id'})
    with pytest.raises(DuplicateKeyError):
        jobs.insert_one({'_id': 'legacy-2', 'id': 'explicit-id'})
    assert migrate(jobs, apply=True)['changed'] is False


def test_default_is_read_only():
    jobs = legacy_queue()
    before = jobs.index_information()
    assert migrate(jobs)['changed'] is False
    assert jobs.index_information() == before


def test_unexpected_index_is_not_dropped():
    jobs = mongomock.MongoClient().db.provisioning_jobs
    jobs.create_index('id')
    with pytest.raises(ValueError):
        migrate(jobs, apply=True)
    assert 'id_1' in jobs.index_information()
