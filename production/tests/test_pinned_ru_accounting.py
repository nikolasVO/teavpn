"""Exercise the existing collector with cumulative real-format Xray samples.

In-memory DB isolates dedup/accounting logic; Mongo transaction durability is
covered separately by the repository's opt-in disposable Mongo integration.
"""
from copy import deepcopy
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest
import traffic_collector as collector
from test_pinned_ru_policy import OWNER, node, manifest
from services.pinned_ru.compiler import email
from services.pinned_ru.policy import choose_egress
from services.pinned_ru.recovery import validate_recovery, seed_digest, COMPONENTS


class Collection:
    def __init__(self, rows=None): self.rows = rows or []
    async def find_one(self, query, **kw):
        return deepcopy(next((r for r in self.rows if all(r.get(k) == v for k, v in query.items())), None))
    def find(self, *args, **kwargs): return self
    async def to_list(self, limit): return deepcopy(self.rows[:limit])
    async def update_one(self, query, update, upsert=False, **kw):
        row = next((r for r in self.rows if all(r.get(k) == v for k, v in query.items())), None)
        if row is None:
            if not upsert: return
            row = dict(query); self.rows.append(row)
        row.update(update.get('$set', {}))
        for key, amount in update.get('$inc', {}).items(): row[key] = row.get(key, 0) + amount


def sample(up, down, *, generation='g1', sampled=1, billable=True):
    return {'generation': generation, 'sampled_ns': sampled, 'billable': billable,
        'xray': {'stat': [{'name': 'user>>>'+email(OWNER, 'DE')+'>>>traffic>>>'+direction, 'value': value}
                          for direction, value in [('uplink', up), ('downlink', down)]]}}


@pytest.mark.asyncio
@pytest.mark.parametrize('path', ['local_ru', 'remote_ru', 'foreign'])
async def test_transit_is_not_charged_and_replayed_snapshots_do_not_double_bill(monkeypatch, path):
    db = SimpleNamespace(xray_clients=Collection([{'uuid': OWNER, 'name': 'fixture', 'traffic_used_bytes': 0}]),
        traffic_snapshots=Collection(), xray_traffic_daily=Collection(), node_traffic_daily=Collection(), retail_entitlements=Collection())
    async def transaction(db, operation): return await operation(None)
    monkeypatch.setattr(collector, 'transaction', transaction)
    current = {'entry_a': sample(100, 200)}
    if path != 'local_ru': current['transit'] = sample(100, 200, billable=False)
    monkeypatch.setattr(collector, 'control', lambda action: deepcopy(current))
    await collector.collect_traffic(db)
    await collector.collect_traffic(db)  # repeated event
    assert db.xray_clients.rows[0]['traffic_used_bytes'] == 300
    current['entry_a'] = sample(110, 220, sampled=2)
    await collector.collect_traffic(db)  # collector restart: state only in DB
    assert db.xray_clients.rows[0]['traffic_used_bytes'] == 330
    current['entry_a'] = sample(9, 11, generation='g2', sampled=3)
    await collector.collect_traffic(db)  # core restarted, counters start anew
    current['entry_b'] = sample(4, 6, generation='other', sampled=4)
    await collector.collect_traffic(db)  # entry failover; old snapshot repeats
    assert db.xray_clients.rows[0]['traffic_used_bytes'] == 360
    assert not any(r.get('node') == 'transit' for r in db.xray_traffic_daily.rows)


@pytest.mark.asyncio
async def test_dedicated_process_has_independent_billable_generation_and_transit_is_excluded(monkeypatch):
    db = SimpleNamespace(xray_clients=Collection([{'uuid': OWNER, 'name': 'fixture', 'traffic_used_bytes': 0}]),
        traffic_snapshots=Collection(), xray_traffic_daily=Collection(), node_traffic_daily=Collection(), retail_entitlements=Collection())
    async def transaction(db, operation): return await operation(None)
    monkeypatch.setattr(collector, 'transaction', transaction)
    current = {'entry': sample(10, 20), 'exit': sample(0, 0)}
    current['entry']['pinned_ru'] = sample(100, 200, generation='strict-process-1')
    current['exit']['pinned_ru'] = sample(100, 200, generation='transit-process-1', billable=False)
    monkeypatch.setattr(collector, 'control', lambda action: deepcopy(current))
    await collector.collect_traffic(db)
    await collector.collect_traffic(db)
    assert db.xray_clients.rows[0]['traffic_used_bytes'] == 330
    assert {row['node'] for row in db.traffic_snapshots.rows} == {'entry', 'exit', 'entry-PINNED'}
    # Same config after a core restart has a new process generation.
    current['entry']['pinned_ru'] = sample(1, 2, generation='strict-process-2', sampled=2)
    await collector.collect_traffic(db)
    assert db.xray_clients.rows[0]['traffic_used_bytes'] == 333


@pytest.mark.asyncio
async def test_drained_final_sample_replays_once_without_a_live_legacy_core(monkeypatch):
    db = SimpleNamespace(xray_clients=Collection([{'uuid': OWNER, 'name': 'fixture', 'traffic_used_bytes': 0}]),
        traffic_snapshots=Collection(), xray_traffic_daily=Collection(), node_traffic_daily=Collection(), retail_entitlements=Collection())
    async def transaction(db, operation): return await operation(None)
    monkeypatch.setattr(collector, 'transaction', transaction)
    current = {'entry': sample(10, 20)}
    current['entry']['pinned_ru'] = sample(100, 200, generation='strict-1', sampled=1)
    monkeypatch.setattr(collector, 'control', lambda action: deepcopy(current))
    await collector.collect_traffic(db)
    drained = sample(110, 220, generation='strict-1', sampled=2)
    current = {'entry': {'pinned_ru': {**sample(9, 11, generation='strict-2', sampled=3), 'drained': [drained]}}}
    await collector.collect_traffic(db)
    await collector.collect_traffic(db)
    assert db.xray_clients.rows[0]['traffic_used_bytes'] == 380
    current['entry']['pinned_ru'] = {'drained': [drained]}
    await collector.collect_traffic(db)
    assert db.xray_clients.rows[0]['traffic_used_bytes'] == 380


def test_drained_snapshot_ack_requires_committed_mongo_watermark(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]/'deploy/teavpn'))
    import xray_control as controller
    import pinned_ru_stats
    committed = False
    persisted_bytes = 299
    acknowledgments = []
    class Snapshots:
        def find_one(self, query):
            assert query == {'_id': 'entry-PINNED:strict-1', 'sampled_ns': {'$gte': 7}}
            return {'sampled_ns': 7, 'counters': {OWNER[:8]: {'up': 100, 'down': persisted_bytes-100}}} if committed else None
    class Connection:
        def __getitem__(self, name): return SimpleNamespace(traffic_snapshots=Snapshots())
        def close(self): pass
    monkeypatch.setattr(controller, 'MongoClient', lambda *args, **kw: Connection())
    monkeypatch.setattr(pinned_ru_stats, 'private_json', lambda path: {'uri': 'mongodb://fixture', 'database': 'test'})
    monkeypatch.setattr(controller, 'remote', lambda node, request, **kw: acknowledgments.append(request))
    drained = {**sample(100, 200, generation='strict-1', sampled=7), 'spool_id': 'a'*64}
    result = {'entry': {'pinned_ru': {'drained': [drained]}}}
    controller.acknowledge_strict_snapshots(result, [('entry', {'name': 'entry'})])
    assert not acknowledgments
    committed = True
    controller.acknowledge_strict_snapshots(result, [('entry', {'name': 'entry'})])
    assert not acknowledgments  # timestamp alone cannot ACK missing bytes
    persisted_bytes = 300
    controller.acknowledge_strict_snapshots(result, [('entry', {'name': 'entry'})])
    assert acknowledgments == [{'action': 'strict_stats_ack', 'spool_ids': ['a'*64]}]


def test_recovery_must_preserve_all_components_and_seed():
    safe = {c: {'policy_schema': 1, 'mandatory_seed_sha256': seed_digest(),
                'preserves_ru_or_block': True, 'tested': True} for c in COMPONENTS}
    assert validate_recovery(safe)
    unsafe = deepcopy(safe); unsafe['android']['policy_schema'] = 0
    with pytest.raises(ValueError): validate_recovery(unsafe)
    unsafe = deepcopy(safe); unsafe['database']['mandatory_seed_sha256'] = '0'*64
    with pytest.raises(ValueError): validate_recovery(unsafe)


def test_monitor_checks_exact_egress_and_never_disables_another_service():
    path = Path(__file__).resolve().parents[2]/'deploy/teavpn/pinned_ru_monitor.py'
    spec = importlib.util.spec_from_file_location('strict_monitor_fixture', path)
    monitor = importlib.util.module_from_spec(spec); spec.loader.exec_module(monitor)
    role = {'pinned_ru': manifest()}; attempts = []
    def probe(outbound, target, **kwargs):
        attempts.append((outbound['protocol'], target, kwargs))
        if outbound['protocol'] == 'freedom': raise OSError('simulated node failure')
        return {'measured_exit_ip': '8.8.4.4'}
    for n in role['pinned_ru']['egresses']: n['probe_url'] = 'https://controlled.example/ip'
    for observed in [101, 116, 131]: role = monitor.sample(role, probe, now=observed)
    assert len(attempts) == 6 and all(a[2]['timeout_seconds'] == 3 for a in attempts)
    result = choose_egress(role['pinned_ru']['egresses'], 'subscription1', 'ozon-ru', now=132)
    assert result['egress_id'] == 'b'
    assert role['pinned_ru']['egresses'][0]['health']['consecutive_failures'] == 3
