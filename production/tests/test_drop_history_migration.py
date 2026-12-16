"""The external destructive migration name now exposes only a read-only census."""
import importlib.util
from pathlib import Path
from unittest.mock import Mock
import pytest

spec = importlib.util.spec_from_file_location('history_census', Path(__file__).resolve().parents[2] / 'deploy/teavpn/migrations/drop_history_collections.py')
census = importlib.util.module_from_spec(spec);spec.loader.exec_module(census)


@pytest.mark.parametrize('args', [['--apply'], ['--confirm', 'DROP-HISTORY'], ['--backfill-retention']])
def test_legacy_destructive_flags_fail_before_opening_a_database(monkeypatch, args):
    client = Mock();monkeypatch.setattr(census, 'MongoClient', client)
    with pytest.raises(SystemExit) as exc:census.main(args)
    assert exc.value.code == 2
    client.assert_not_called()


def test_census_only_reads_metadata_and_counts():
    class Collection:
        def count_documents(self, query):return 3
        def index_information(self):return {}
        def __getattr__(self, name):raise AssertionError('Mutation is forbidden: ' + name)
    class Database:
        def list_collection_names(self):return ['client_domains', 'vpn_sessions']
        def __getitem__(self, name):return Collection()
    result = census.inventory(Database())
    assert result['history_counts']['client_domains'] == 3
    assert result['mode'] == 'read-only' and result['complete_erasure_proven'] is False
