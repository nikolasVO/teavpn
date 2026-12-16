#!/usr/bin/env python3
"""Read-only census of legacy history and retention coverage. Never drops data.

The filename is retained for compatibility with the external proposal. Use
privacy_history_purge.py plan for a new exact-ID/content-hash deletion manifest;
the previously approved 50161-record manifest is already applied. Do not replay it.
"""
import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from pymongo import MongoClient

HISTORY = ('client_domains', 'xray_activity', 'dns_logs', 'dns_queries',
           'rkn_blocked_domains', 'domain_stats', 'rkn_cache', 'rkn_import_logs',
           'rkn_import_log', 'domain_monitor_state', 'blocked_attempts')
RETENTION = ('vpn_sessions', 'brew_tap_sessions', 'brew_events', 'xray_traffic_daily', 'node_traffic_daily')


def inventory(db):
    existing = set(db.list_collection_names())
    history = {name: db[name].count_documents({}) if name in existing else 0 for name in HISTORY}
    coverage = {}
    for name in RETENTION:
        if name in existing:
            coverage[name] = {
                'rows': db[name].count_documents({}),
                'date_marked': db[name].count_documents({'retention_at': {'$type': 'date'}}),
                'indexes': db[name].index_information(),
            }
    return {'mode': 'read-only', 'at': datetime.now(timezone.utc).isoformat(),
            'history_counts': history, 'retention_coverage': coverage,
            'complete_erasure_proven': False, 'files_backups_provider_copies_checked': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='read-only census (also the default)')
    parser.add_argument('--env-file', type=Path)
    args = parser.parse_args(argv)  # --apply/--confirm/--backfill-retention are deliberately unsupported.
    if args.env_file:
        from dotenv import dotenv_values
        for key, value in dotenv_values(args.env_file).items():
            if value is not None:
                os.environ.setdefault(key, value)
    client = MongoClient(os.environ['MONGO_URL'], serverSelectionTimeoutMS=5000)
    try:
        print(json.dumps(inventory(client[os.environ['DB_NAME']]), default=str, sort_keys=True))
    finally:
        client.close()


if __name__ == '__main__':
    main()
