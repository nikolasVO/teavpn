#!/usr/bin/env python3
"""Repair the legacy unique-null queue index without changing job documents."""
import argparse
import json

from dotenv import dotenv_values
from pymongo import MongoClient

TARGET = 'teavpn_unique_id'
PARTIAL = {'id': {'$type': 'string'}}


def migrate(collection, *, apply=False):
    indexes = collection.index_information()
    legacy = indexes.get('id_1')
    if legacy is None or legacy.get('sparse') or legacy.get('partialFilterExpression'):
        return {'changed': False, 'reason': 'no_legacy_unique_null_index'}
    if legacy.get('key') != [('id', 1)] or legacy.get('unique') is not True:
        raise ValueError('Unexpected id_1 index; refusing to alter it')
    target = indexes.get(TARGET)
    if target and (target.get('key') != [('id', 1)] or target.get('unique') is not True
                   or target.get('partialFilterExpression') != PARTIAL):
        raise ValueError('Unexpected replacement index; refusing to alter it')
    if '_id_' not in indexes or indexes['_id_'].get('key') != [('_id', 1)]:
        raise ValueError('Canonical queue identity index is missing')
    report = {'changed': apply, 'legacy': 'id_1', 'replacement': TARGET,
              'partialFilterExpression': PARTIAL, 'documents_changed': 0}
    if apply:
        # Preserve uniqueness of real string IDs before relaxing missing values.
        collection.create_index('id', unique=True, name=TARGET,
                                partialFilterExpression=PARTIAL)
        collection.drop_index('id_1')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--environment', default='/var/www/vpntea/.env')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    settings = dotenv_values(args.environment)
    client = MongoClient(settings['MONGO_URL'], serverSelectionTimeoutMS=10000)
    try:
        db = client[settings['DB_NAME']]
        print(json.dumps(migrate(db.provisioning_jobs, apply=args.apply)))
    finally:
        client.close()


if __name__ == '__main__':
    main()
