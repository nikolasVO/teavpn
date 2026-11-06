#!/usr/bin/env python3
"""One failover tick, run by systemd independently of the public API.

All paths/templates/hooks are operator-owned. State is fsynced before any paid
request. A POST with an uncertain result is reconciled, never blindly repeated.
"""
import argparse
from collections import defaultdict
import fcntl
import json
import ipaddress
import os
from pathlib import Path
import subprocess
import tempfile
import time
import uuid

from services.node_registry import apply_registry
from timeweb_provider import TimewebProvider


def atomic_json(path, document, mode=0o600):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name)
    try:
        with os.fdopen(fd, 'w') as stream:
            os.fchmod(stream.fileno(), mode)
            json.dump(document, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text())
    except FileNotFoundError:
        return default


def public_addresses(configuration):
    hosts = configuration.get('dns', {}).get('hosts', {})
    addresses = set()
    for outbound in configuration['outbounds']:
        if outbound['protocol'] != 'vless':
            continue
        name = outbound['settings']['vnext'][0]['address']
        try:
            address = ipaddress.ip_address(hosts.get(name, name))
            if address.version == 4 and address.is_global:
                addresses.add(str(address))
        except ValueError:
            continue
    return addresses


def evidence(samples, node_id, generation, now, policy, healthy=False, since=0, required_tags=None):
    groups = defaultdict(list)
    required_tags = set(required_tags or [])
    for sample in samples:
        received = sample.get('received_at', 0)
        if (sample.get('node_id') == node_id and sample.get('generation') == generation
                and max(since, now - policy['sample_ttl_seconds']) <= received <= now
                and sample.get('network') and sample.get('region')
                and (not required_tags or sample.get('outbound_tag') in required_tags)):
            groups[(sample['probe_id'], sample.get('outbound_tag'))].append(sample)
    good, confirmed_tags = set(), defaultdict(set)
    count = policy['success_samples'] if healthy else policy['failure_samples']
    for history in groups.values():
        history.sort(key=lambda s: s['received_at'], reverse=True)
        recent = history[:count]
        latest = history[0]
        network = latest['network']
        if latest['internet_ok'] and latest['tunnel_ok']:
            good.add(network)
        if len(recent) < count or recent[0]['received_at'] - recent[-1]['received_at'] < policy['minimum_span_seconds']:
            continue
        # Fresh samples must have distinct monotonic sequences and identical trusted identity.
        if len({s['sequence'] for s in recent}) != count:
            continue
        if [s['sequence'] for s in recent] != sorted((s['sequence'] for s in recent), reverse=True):
            continue
        if any(s['network'] != network or s['region'] != latest['region'] for s in recent):
            continue
        if all(s['internet_ok'] and s['tunnel_ok'] == healthy for s in recent):
            confirmed_tags[network].add(latest.get('outbound_tag'))
    bad = {network for network, tags in confirmed_tags.items() if not required_tags or required_tags <= tags}
    if healthy:
        return {'confirmed': len(bad) >= policy['quorum'], 'networks': sorted(bad)}
    # A healthy network suggests a regional restriction. Do not replace globally.
    return {'confirmed': len(bad) >= policy['quorum'] and not good,
            'networks': sorted(bad), 'healthy_networks': sorted(good)}


def validate_policy(policy):
    if policy.get('mode') not in ('observe', 'standby', 'auto'):
        raise ValueError('Invalid failover mode')
    for key, minimum in [('quorum', 2), ('failure_samples', 3), ('success_samples', 3),
                         ('minimum_span_seconds', 60), ('sample_ttl_seconds', 180),
                         ('cooldown_seconds', 300), ('candidate_timeout_seconds', 300)]:
        if type(policy.get(key)) is not int or policy[key] < minimum:
            raise ValueError('Unsafe failover policy: ' + key)
    if policy.get('max_new_servers_per_24h') not in (0, 1, 2):
        raise ValueError('Authorized limit is at most two new servers per rolling 24h')
    for key in ('max_new_commitment_24h_kopeks', 'max_total_commitment_kopeks', 'max_created_servers'):
        if type(policy.get(key)) is not int or policy[key] < 0:
            raise ValueError('Explicit nonnegative limits are required')
    if not isinstance(policy.get('nodes'), dict):
        raise ValueError('Nodes must be explicitly configured')
    assigned = []
    for node in policy['nodes'].values():
        assigned.extend(node.get('outbound_tags', []))
    if len(assigned) != len(set(assigned)):
        raise ValueError('Outbound tags cannot belong to multiple nodes')
    return policy


class Controller:
    def __init__(self, policy, state_path, registry_path, template, provider=None, hook=None, clock=time.time):
        self.policy = validate_policy(policy)
        self.state_path, self.registry_path = Path(state_path), Path(registry_path)
        self.template, self.provider, self.hook, self.clock = template, provider, hook, clock
        self.state = read_json(self.state_path, {'operations': []})

    def save(self):
        atomic_json(self.state_path, self.state)

    def registry(self):
        registry = read_json(self.registry_path, {'version': 1, 'overrides': {}})
        apply_registry(self.template, registry)
        return registry

    def budget_ok(self, price, now):
        paid = [o for o in self.state['operations'] if o.get('price', 0) > 0]
        recent = [o for o in paid if o['created_at'] >= now - 86400]
        return (price > 0 and len(recent) < self.policy['max_new_servers_per_24h']
                and len(paid) < self.policy['max_created_servers']
                and sum(o['price'] for o in recent) + price <= self.policy['max_new_commitment_24h_kopeks']
                and sum(o['price'] for o in paid) + price <= self.policy['max_total_commitment_kopeks'])

    def tick(self, samples):
        now = self.clock()
        result = {'mode': self.policy['mode'], 'checked_at': now, 'nodes': {}}
        for node_id, node in self.policy['nodes'].items():
            if node.get('role') not in ('ingress', 'exit') or node.get('protected', True):
                result['nodes'][node_id] = {'reason': 'protected'}
                continue
            try:
                result['nodes'][node_id] = self.step(node_id, node, samples, now)
            except Exception as error:
                # Hook/HTTP exceptions can include secrets: publish only their class.
                result['nodes'][node_id] = {'reason': 'controller_error', 'error': type(error).__name__}
        self.state['status'] = result
        self.save()
        return result

    def step(self, node_id, node, samples, now):
        registry = self.registry()
        tags = node['outbound_tags']
        known = {o['tag'] for o in self.template['outbounds'] if o['protocol'] == 'vless'}
        if not tags or not set(tags) <= known:
            raise ValueError('Node needs its exact public outbound tags')
        generations = {registry['overrides'].get(tag, {}).get('operation_id', 'initial') for tag in tags}
        if len(generations) != 1:
            raise ValueError('Inconsistent node generation')
        generation = generations.pop()
        records = [o for o in self.state['operations'] if o['node_id'] == node_id]
        job = next((o for o in reversed(records) if o['phase'] not in ('completed', 'failed', 'rolled_back')), None)
        if job and job['phase'] == 'publishing' and generation == job['id']:
            # Crash after atomic publication, before recording completion.
            job.update(phase='completed', completed_at=now)
            self.save()
            return {'reason': 'completed', 'operation_id': job['id'], 'generation': job['id']}
        if job and generation != job['previous_generation']:
            raise ValueError('Topology changed outside this operation; reconcile before continuing')
        if job and job['phase'] == 'publishing':
            # Publication did not happen before the crash. Revalidate fresh
            # network evidence and services rather than replaying a stale switch.
            job['phase'] = 'verifying'
            self.save()
        if job is None:
            signal = evidence(samples, node_id, generation, now, self.policy, required_tags=tags)
            if not signal['confirmed']:
                return {'reason': 'unconfirmed_or_regional', 'evidence': signal, 'generation': generation}
            if records and now - records[-1].get('completed_at', records[-1]['created_at']) < self.policy['cooldown_seconds']:
                return {'reason': 'cooldown'}
            if self.policy['mode'] == 'observe':
                return {'reason': 'replacement_recommended', 'evidence': signal}
            if not self.hook:
                return {'reason': 'deployment_hook_required'}
            used = {o.get('standby_id') for o in self.state['operations']}
            standby = next((s for s in node.get('standbys', []) if s['id'] not in used), None)
            price = 0
            if standby is None:
                if self.policy['mode'] != 'auto' or self.provider is None:
                    return {'reason': 'no_standby_or_cloud_access'}
                # Missing monetary approval blocks even read-only pricing requests.
                if not self.budget_ok(1, now):
                    return {'reason': 'budget_not_approved_or_exhausted'}
                price = self.provider.quote(node['create_template'], node['extra_monthly_rub'])
                if not self.budget_ok(price, now):
                    return {'reason': 'budget_exhausted'}
            job = {'id': uuid.uuid4().hex, 'node_id': node_id, 'created_at': now,
                   'phase': 'preparing' if standby else 'creating', 'price': price,
                   'failed_networks': signal['networks'], 'previous_generation': generation,
                   'previous_overrides': {t: registry['overrides'].get(t) for t in tags}}
            if standby:
                job.update(standby_id=standby['id'], server=dict(standby['server']))
            self.state['operations'].append(job)
            self.save()  # Durable reservation BEFORE POST. Caller holds the controller lock.
            if standby is None:
                try:
                    job['server'] = self.provider.create(node['create_template'], job['id'])
                    job['phase'] = 'preparing'
                except Exception:
                    job['phase'] = 'creation_unknown'
                self.save()
        if job['phase'] in ('creating', 'creation_unknown'):
            if self.provider is None:
                return {'reason': 'cloud_access_required', 'operation_id': job['id']}
            server = self.provider.find(job['id'])
            if server is None:
                # Never send a second POST after a timeout or process crash.
                job['phase'] = 'creation_unknown'
                self.save()
                return {'reason': 'creation_unknown_operator_reconciliation', 'operation_id': job['id']}
            job.update(server=server, phase='preparing')
            self.save()
        # A stopped/observe controller must not resume an old mutation accidentally.
        if self.policy['mode'] == 'observe':
            return {'reason': 'paused_in_observe_mode', 'operation_id': job['id']}
        if now - job['created_at'] > self.policy['candidate_timeout_seconds']:
            job['phase'] = 'failed'
            job['failure'] = 'candidate_timeout_resource_retained'
            job['completed_at'] = now
            self.save()
            return {'reason': job['failure'], 'operation_id': job['id']}
        if job['phase'] == 'preparing':
            if not self.hook:
                return {'reason': 'deployment_hook_required', 'operation_id': job['id']}
            if job.get('price'):
                if self.provider is None:
                    return {'reason': 'cloud_access_required'}
                job['server'] = self.provider.get(job['server']['id'])
            ready = self.hook(job, node)
            if not ready.get('service_ready'):
                return {'reason': 'preparing', 'operation_id': job['id']}
            if set(ready['overrides']) != set(tags):
                raise ValueError('A candidate must cover every outbound for its node')
            overrides = {t: dict(e, operation_id=job['id']) for t, e in ready['overrides'].items()}
            candidate = {'version': 1, 'overrides': registry['overrides'] | overrides}
            apply_registry(self.template, candidate)
            # Require a different IP; reattaching the banned floating IP is not recovery.
            current_config = apply_registry(self.template, registry)
            old_addresses = {o['settings']['vnext'][0]['address'] for o in current_config['outbounds'] if o['tag'] in tags}
            if any(e['address'] in old_addresses for e in overrides.values()):
                raise ValueError('Replacement reused the old address')
            old_hosts = set()
            for outbound in current_config['outbounds']:
                if outbound['tag'] not in tags:
                    continue
                name = outbound['settings']['vnext'][0]['address']
                old_hosts.add(current_config.get('dns', {}).get('hosts', {}).get(name, name))
            if any(e['address'] in old_hosts for e in overrides.values()):
                raise ValueError('Replacement reused the old physical address')
            job.update(phase='verifying', overrides=overrides, prepared_at=now,
                       old_hosts=sorted(old_hosts))
            self.save()
        if job['phase'] == 'verifying':
            proof = evidence(samples, node_id, job['id'], now, self.policy, healthy=True,
                             since=job['prepared_at'], required_tags=tags)
            if not proof['confirmed'] or not set(job['failed_networks']) <= set(proof['networks']):
                return {'reason': 'awaiting_independent_tunnel_checks', 'operation_id': job['id']}
            # Recheck the fixed deployment hook immediately before publication.
            ready = self.hook(job, node) if self.hook else {}
            if not ready.get('service_ready'):
                return {'reason': 'candidate_not_ready', 'operation_id': job['id']}
            if {t: dict(e, operation_id=job['id']) for t, e in ready['overrides'].items()} != job['overrides']:
                raise ValueError('Candidate parameters changed during verification')
            job['phase'] = 'publishing'
            self.save()
        if job['phase'] == 'publishing':
            registry['overrides'].update(job['overrides'])
            active_addresses = public_addresses(apply_registry(self.template, registry))
            # Keep shared physical servers if any other published channel still needs them.
            retired = set(registry.get('retired_hosts', [])) | set(job['old_hosts'])
            registry['retired_hosts'] = sorted(retired - active_addresses)
            apply_registry(self.template, registry)
            # Root-owned parent, API-readable public connection parameters only.
            atomic_json(self.registry_path, registry, mode=0o644)
            job.update(phase='completed', completed_at=now)
            self.save()
        return {'reason': job['phase'], 'operation_id': job['id'], 'generation': job['id']}

    def rollback(self, operation_id):
        job = next(o for o in self.state['operations'] if o['id'] == operation_id)
        if job['phase'] != 'completed':
            raise ValueError('Only a completed publication can be rolled back')
        registry = self.registry()
        for tag in job['overrides']:
            if registry['overrides'].get(tag, {}).get('operation_id') != operation_id:
                raise ValueError('A newer topology must not be overwritten by rollback')
        for tag, previous in job['previous_overrides'].items():
            if previous is None:
                registry['overrides'].pop(tag, None)
            else:
                registry['overrides'][tag] = previous
        active_addresses = public_addresses(apply_registry(self.template, registry))
        candidate_hosts = {e['address'] for e in job['overrides'].values()}
        retired = set(registry.get('retired_hosts', [])) | candidate_hosts
        registry['retired_hosts'] = sorted(retired - active_addresses)
        apply_registry(self.template, registry)
        atomic_json(self.registry_path, registry, mode=0o644)
        job.update(phase='rolled_back', completed_at=self.clock())
        self.save()
        return {'reason': 'rolled_back', 'operation_id': operation_id}


def root_file(path, executable=False):
    path = Path(path)
    st = path.stat()
    if st.st_uid != 0 or st.st_mode & 0o022 or not path.is_absolute() or path.is_symlink():
        raise ValueError('An absolute root-owned, non-writable file is required')
    if executable and not os.access(path, os.X_OK):
        raise ValueError('Deployment hook must be executable')
    return path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', default='/etc/teavpn/failover.json')
    parser.add_argument('--reports', help='Read synthetic/local reports instead of MongoDB')
    parser.add_argument('--rollback', help='Restore only this completed operation, without deleting resources')
    args = parser.parse_args()
    os.umask(0o077)
    policy = validate_policy(json.loads(root_file(args.config).read_text()))
    state_path = Path(policy['state_path'])
    state_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(str(state_path) + '.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        template = json.loads(Path(policy['template_path']).read_text())
        if args.rollback:
            controller = Controller(policy, state_path, policy['registry_path'], template)
            print(json.dumps(controller.rollback(args.rollback)))
            return
        database = None
        if args.reports:
            samples = json.loads(Path(args.reports).read_text())
        else:
            from pymongo import MongoClient
            credentials = json.loads(root_file('/etc/teavpn/mongo-operator.json').read_text())
            database = MongoClient(credentials['uri'], serverSelectionTimeoutMS=10000)[credentials['database']]
            samples = list(database.failover_samples.find({'received_at': {'$gte': time.time() - policy['sample_ttl_seconds']}}).limit(20000))
        hook = None
        if policy.get('deployment_hook'):
            path = root_file(policy['deployment_hook'], executable=True)
            def hook(job, node):
                response = subprocess.run([str(path)], input=json.dumps({'operation': job, 'node': node}),
                                          capture_output=True, text=True, timeout=120, check=True)
                return json.loads(response.stdout)
        token = os.environ.get('TIMEWEB_CLOUD_TOKEN', '')
        provider = TimewebProvider(token) if token else None
        controller = Controller(policy, state_path, policy['registry_path'], template, provider, hook)
        status = controller.tick(samples)
        if database is not None:
            database.settings.update_one({'key': 'failover_status'}, {'$set': {'value': status}}, upsert=True)
        print(json.dumps(status))


if __name__ == '__main__':
    main()
