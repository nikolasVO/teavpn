"""Mongo CAS assignment shared by ingresses; local cache is the offline fallback."""
import hashlib
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from .policy import PolicyError, canonical_bytes, choose_egress


def resolve(collection, egresses, subscription_id, service_group_id, *, now, local_id=None, cached=None):
    identity = hashlib.sha256(canonical_bytes([subscription_id, service_group_id])).hexdigest()
    key = {'_id': identity}
    # Mongo's single-document CAS serializes allocation across physical inputs.
    # No authorization is inferred from this hash; callers are root operators.
    for _ in range(5):
        previous = collection.find_one(key)
        choice = choose_egress(egresses, subscription_id, service_group_id,
                               previous.get('assignment') if previous else cached, now, local_id)
        if previous is None:
            try:
                inserted = collection.find_one_and_update(key, {'$setOnInsert': {
                    'subscription_id': subscription_id, 'service_group_id': service_group_id,
                    'assignment': choice, 'revision': 1}}, upsert=True, return_document=ReturnDocument.AFTER)
            except DuplicateKeyError:
                continue
            if inserted['assignment'] == choice:
                return choice
            continue
        changed = collection.update_one({**key, 'revision': previous['revision']},
            {'$set': {'assignment': choice}, '$inc': {'revision': 1}})
        if changed.matched_count:
            return choice
    raise PolicyError('concurrent_assignment_changed_retry')
