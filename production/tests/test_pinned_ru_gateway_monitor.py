"""The foreground monitor preserves cadence, ownership and node-only imports."""
import ast
from contextlib import contextmanager
import fcntl
import importlib.util
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import ModuleType, SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'deploy/teavpn'))
import pinned_ru_gateway as gateway


@pytest.fixture
def monitor(monkeypatch, tmp_path):
    directory = tmp_path/'owned'
    directory.mkdir()
    clock = SimpleNamespace(now=0.)
    writes, stopped, handlers, sleeps = [], [], {}, []
    def handler(sig, callback):
        old = handlers.get(sig)
        handlers[sig] = callback
        return old
    class Event:
        stopped = False
        def set(self): self.stopped = True
        def is_set(self): return self.stopped
        def wait(self, seconds):
            sleeps.append(seconds)
            clock.now += seconds
            if len(sleeps) == 3:
                handlers[15](15, None)
            return self.stopped
    monkeypatch.setattr(gateway, 'threading', SimpleNamespace(Event=Event))
    monkeypatch.setattr(gateway, 'signal', SimpleNamespace(SIGTERM=15, SIGINT=2, signal=handler))
    monkeypatch.setattr(gateway, 'time', SimpleNamespace(monotonic=lambda: clock.now,
        time=lambda: 1000+clock.now))
    monkeypatch.setattr(gateway, 'private_json', lambda _: {'directory': str(directory)})
    monkeypatch.setattr(gateway, 'private_directory', lambda p: Path(p))
    monkeypatch.setattr(gateway, 'stop', lambda p: stopped.append(p))
    monkeypatch.setattr(gateway, 'atomic_json', lambda p, value: writes.append((p, dict(value))))
    return SimpleNamespace(directory=directory, clock=clock, writes=writes,
        stopped=stopped, handlers=handlers, sleeps=sleeps)


def test_serve_interval_is_from_iteration_start_and_sigterm_stops_only_owned(monitor, monkeypatch):
    starts = []
    def reconcile(clients, settings, *, measure):
        assert clients is None and measure is True
        starts.append(monitor.clock.now)
        monitor.clock.now += 4
        return {'ready': True}
    monkeypatch.setattr(gateway, 'reconcile', reconcile)
    gateway.serve()
    assert starts == [0, 15, 30]
    assert monitor.sleeps == [11, 11, 11]
    assert monitor.stopped == [monitor.directory]
    assert all(callback is None for callback in monitor.handlers.values())
    assert monitor.writes[-1][1]['stopped'] is True
    assert monitor.writes[-1][1]['ready'] is False


def test_overrun_retries_immediately_then_recovers_without_fallback(monitor, monkeypatch):
    starts = []
    def reconcile(clients, settings, *, measure):
        starts.append(monitor.clock.now)
        if len(starts) == 1:
            monitor.clock.now += 21
            raise ValueError('Private manifest invalid')
        return {'ready': True}
    monkeypatch.setattr(gateway, 'reconcile', reconcile)
    gateway.serve()
    assert starts == [0, 21, 36, 51]
    assert monitor.stopped == [monitor.directory, monitor.directory]
    gaps = [value for path, value in monitor.writes if path.name == 'monitor-gap.json']
    assert gaps == [{'ready': False, 'error': 'ValueError', 'checked_at': 1021,
                     'route_closed': True}]


def test_sigterm_during_reconcile_finishes_transaction_before_owned_stop(monitor, monkeypatch):
    completed = []
    def reconcile(*args, **kwargs):
        monitor.handlers[15](15, None)
        assert not monitor.stopped
        completed.append(True)
        return {'ready': True}
    monkeypatch.setattr(gateway, 'reconcile', reconcile)
    gateway.serve()
    assert completed == [True]
    assert monitor.stopped == [monitor.directory]
    assert monitor.sleeps == []


def test_descriptor_loss_closes_remembered_runtime_and_retries(monitor, monkeypatch):
    reads = []
    def read(path):
        reads.append(path)
        if len(reads) == 2:
            raise FileNotFoundError('Descriptor removed')
        return {'directory': str(monitor.directory)}
    monkeypatch.setattr(gateway, 'private_json', read)
    monkeypatch.setattr(gateway, 'reconcile', lambda *args, **kw: {'ready': True})
    gateway.serve()
    assert reads == [gateway.DESCRIPTOR]*3
    assert monitor.stopped == [monitor.directory, monitor.directory]
    assert any(value.get('error') == 'FileNotFoundError' and value['route_closed']
               for _, value in monitor.writes)


def test_clients_are_reloaded_under_the_real_gateway_lock_each_measurement(tmp_path, monkeypatch):
    settings = {'directory': str(tmp_path), 'manifest': str(tmp_path/'manifest.json'),
        'base_config': str(tmp_path/'base.json'), 'binary': '/reviewed/xray', 'binary_sha256': 'a'*64}
    active_clients = [{'uuid': 'original-entitlement'}]
    compiled = []
    def read(path):
        if str(path) == '/etc/teavpn/clients.json':
            with (tmp_path/'gateway.lock').open('r') as contender:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(contender, fcntl.LOCK_EX|fcntl.LOCK_NB)
            return list(active_clients)
        if str(path) == settings['manifest']:
            return {'assignments': {}}
        if str(path) == settings['base_config']:
            return {}
        raise AssertionError(path)
    compiler = ModuleType('pinned_ru.compiler')
    def compile_gateway(source, manifest, uuids):
        compiled.append(uuids)
        return {'routing': {'rules': []}}, {}
    compiler.compile_gateway = compile_gateway
    policy = ModuleType('pinned_ru.policy')
    policy.service_groups = lambda *args: []
    node = ModuleType('node_control')
    node.active = lambda clients: clients
    health = ModuleType('pinned_ru_monitor')
    health.sample = lambda role, probe: role
    for module in (compiler, policy, node, health):
        monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(gateway, 'private_json', read)
    monkeypatch.setattr(gateway, 'private_directory', lambda path: Path(path))
    monkeypatch.setattr(gateway, 'atomic_json', lambda *args: None)
    monkeypatch.setattr(gateway, 'apply', lambda *args: {})
    monkeypatch.setattr(gateway, 'Path', lambda path: tmp_path/'no-mongo-credentials'
        if str(path) == '/etc/teavpn/mongo-operator.json' else Path(path))
    gateway.reconcile(None, settings, measure=True)
    active_clients.clear()
    gateway.reconcile(None, settings, measure=True)
    assert compiled == [{'original-entitlement'}, set()]


def test_standalone_probe_keeps_the_reviewed_tls_target_and_auth_contract():
    original = ast.parse((ROOT/'deploy/teavpn/infra_verify.py').read_text())
    standalone = ast.parse((ROOT/'deploy/teavpn/pinned_ru_probe.py').read_text())
    for before_name, after_name in (('approved_target', 'approved_target'), ('probe_xray', '_probe_direct')):
        before = next(node for node in original.body if isinstance(node, ast.FunctionDef) and node.name == before_name)
        after = next(node for node in standalone.body if isinstance(node, ast.FunctionDef) and node.name == after_name)
        after.name = before.name
        if after_name == '_probe_direct':
            after.args.kwonlyargs.pop(0)
            after.args.kw_defaults.pop(0)
            for call in ast.walk(after):
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == 'TemporaryDirectory':
                    call.keywords = [keyword for keyword in call.keywords if keyword.arg != 'dir']
                    next(keyword for keyword in call.keywords if keyword.arg == 'prefix').value.value = 'teavpn-infra-probe-'
        assert ast.dump(before, include_attributes=False) == ast.dump(after, include_attributes=False)
    # -I/-S removes site packages and the repository/API namespace.
    code = ('import sys; sys.path.insert(0,sys.argv[1]); '
        'import pinned_ru_gateway,pinned_ru_probe; '
        'assert not any(x in sys.modules for x in ("services","yaml","pymongo","fastapi"))')
    subprocess.run([sys.executable, '-I', '-S', '-c', code, str(ROOT/'deploy/teavpn')],
                   check=True, capture_output=True, timeout=10)


def test_one_mongo_deadline_bounds_all_profiles_and_expiry_uses_trusted_cache(tmp_path, monkeypatch):
    settings = {'directory': str(tmp_path), 'manifest': str(tmp_path/'manifest.json'),
        'base_config': str(tmp_path/'base.json'), 'binary': '/reviewed/xray', 'binary_sha256': 'a'*64}
    credentials = tmp_path/'operator.json'
    credentials.write_text('{}')
    state = {'inside': False, 'budgets': [], 'resolved': 0, 'closed': False, 'compiled': False}
    class Deadline(Exception): pass
    @contextmanager
    def timeout(seconds):
        state['budgets'].append(seconds)
        state['inside'] = True
        try: yield
        finally: state['inside'] = False
    class Connection:
        def __getitem__(self, name): return SimpleNamespace(pinned_ru_assignments=object())
        def close(self): state['closed'] = True
    pymongo = ModuleType('pymongo')
    pymongo.MongoClient = lambda *args, **kw: Connection()
    pymongo.timeout = timeout
    errors = ModuleType('pymongo.errors')
    errors.PyMongoError = Deadline
    assignments = ModuleType('pinned_ru.assignments')
    def resolve(*args, **kwargs):
        assert state['inside']
        state['resolved'] += 1
        if state['resolved'] == 3: raise Deadline()
        return {'reviewed': True}
    assignments.resolve = resolve
    compiler = ModuleType('pinned_ru.compiler')
    def compile_gateway(source, manifest, uuids):
        assert not state['inside'] and manifest['assignments']['cached'] == 'trusted'
        state['compiled'] = True
        return {}, manifest['assignments']
    compiler.compile_gateway = compile_gateway
    policy = ModuleType('pinned_ru.policy')
    policy.service_groups = lambda *args: [{'id': 'a'}, {'id': 'b'}]
    node = ModuleType('node_control')
    node.active = lambda clients: clients
    for module in (pymongo, errors, assignments, compiler, policy, node):
        monkeypatch.setitem(sys.modules, module.__name__, module)
    def read(path):
        if Path(path) == credentials: return {'uri': 'mongodb://fixture', 'database': 'fixture'}
        if str(path) == settings['manifest']:
            return {'policy': {}, 'egresses': [], 'assignments': {'cached': 'trusted'},
                'profiles': [{'subscription_id': 's1'}, {'subscription_id': 's2'}]}
        if str(path) == settings['base_config']: return {}
        raise AssertionError(path)
    monkeypatch.setattr(gateway, 'private_json', read)
    monkeypatch.setattr(gateway, 'private_directory', lambda path: Path(path))
    monkeypatch.setattr(gateway, 'atomic_json', lambda *args: None)
    monkeypatch.setattr(gateway, 'apply', lambda *args: {})
    monkeypatch.setattr(gateway, 'Path', lambda path: credentials
        if str(path) == '/etc/teavpn/mongo-operator.json' else Path(path))
    receipt = gateway.reconcile([], settings)
    assert receipt['coordination'] == 'mongo_unavailable_trusted_local_cache'
    assert state == {'inside': False, 'budgets': [3], 'resolved': 3, 'closed': True, 'compiled': True}


@pytest.mark.parametrize('blocked', ['dns', 'core', 'normal-orphan'])
def test_real_probe_worker_deadline_kills_only_own_group_and_removes_private_scratch(
        blocked, tmp_path, monkeypatch):
    pid_path = tmp_path/'own-descendant.pid'
    core = tmp_path/'fake-core'
    core.write_text('#!'+sys.executable+'\nimport os,time\nfrom pathlib import Path\n'
        +'Path('+repr(str(pid_path))+').write_text(str(os.getpid()))\ntime.sleep(120)\n')
    core.chmod(0o700)
    source = (ROOT/'deploy/teavpn/pinned_ru_probe.py').read_text()
    resolve = "    socket.getaddrinfo = lambda *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('8.8.8.8', 443))]\n"
    if blocked == 'dns':
        resolve = ("    def block_dns(*args, **kwargs):\n"
            "        Path("+repr(str(pid_path))+").write_text(str(os.getpid()))\n"
            "        time.sleep(120)\n"
            "    socket.getaddrinfo = block_dns\n")
    elif blocked == 'normal-orphan':
        resolve += ("    def orphan(*args, **kwargs):\n"
            "        subprocess.Popen(["+repr(str(core))+"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
            "        while not Path("+repr(str(pid_path))+").exists(): time.sleep(.01)\n"
            "        return {'vpn_handshake':True,'transit':True,'measured_exit_ip':'8.8.8.8','route_probe_duration_ms':1}\n"
            "    _probe_direct = orphan\n")
    fixture = tmp_path/'probe_fixture.py'
    fixture.write_text(source.replace('    _child()\n', resolve+'    _child()\n'))
    spec = importlib.util.spec_from_file_location('owned_probe_fixture', fixture)
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    scratch_paths = []
    def scratch(**kwargs):
        result = tempfile.TemporaryDirectory(dir=tmp_path, **kwargs)
        scratch_paths.append(Path(result.name))
        return result
    monkeypatch.setattr(probe, 'tempfile', SimpleNamespace(TemporaryDirectory=scratch))
    unrelated = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])
    started = time.monotonic()
    try:
        call = lambda: probe.probe_xray({'protocol': 'freedom'},
            {'url': 'https://controlled.example/ip', 'expected_egress_ips': ['8.8.8.8']},
            # Include cold Python/child startup on busy macOS build hosts.
            # The fixture blocks for 120s; a 3s deadline still proves cleanup.
            binary=str(core), timeout_seconds=3)
        if blocked == 'normal-orphan':
            assert call()['measured_exit_ip'] == '8.8.8.8'
        else:
            with pytest.raises(subprocess.TimeoutExpired): call()
        assert time.monotonic()-started < 5
        assert unrelated.poll() is None
        assert pid_path.exists()
        pid = int(pid_path.read_text())
        deadline = time.monotonic()+2
        while time.monotonic() < deadline:
            state = subprocess.run(['ps', '-p', str(pid), '-o', 'stat='],
                capture_output=True, text=True, timeout=2).stdout.strip()
            if not state or state.startswith('Z'):
                break
            time.sleep(.02)
        else:
            pytest.fail('Own probe descendant is still running')
        assert scratch_paths and all(not path.exists() for path in scratch_paths)
    finally:
        unrelated.terminate()
        unrelated.wait(timeout=5)


@pytest.mark.skipif(not os.environ.get('TEAVPN_TEST_PUBLIC_PROBE') or not os.environ.get('XRAY_TEST_BINARY'),
    reason='Explicit public HTTPS probe and actual native binary required')
def test_actual_authenticated_probe_ignores_no_proxy_and_user_curlrc(tmp_path, monkeypatch):
    import pinned_ru_probe as probe
    target_url = 'https://api.ipify.org/'
    direct = subprocess.run(['/usr/bin/curl', '--disable', '--noproxy', '*', '--fail',
        '--silent', '--show-error', '--max-time', '5', target_url],
        capture_output=True, text=True, timeout=6, check=True)
    expected = str(ipaddress.ip_address(direct.stdout.strip()))
    # An invalid user option would make even the healthy proxy fail unless
    # --disable is the first curl option. NO_PROXY=* would bypass blackhole.
    (tmp_path/'.curlrc').write_text('teavpn-test-invalid-curl-option\n')
    monkeypatch.setenv('CURL_HOME', str(tmp_path))
    monkeypatch.setenv('NO_PROXY', '*')
    monkeypatch.setenv('no_proxy', '*')
    target = {'url': target_url, 'expected_egress_ips': [expected]}
    binary = os.environ['XRAY_TEST_BINARY']
    receipt = probe.probe_xray({'protocol': 'freedom', 'settings': {}}, target,
                               binary=binary, timeout_seconds=3)
    assert receipt['measured_exit_ip'] == expected
    with pytest.raises(ValueError):
        probe.probe_xray({'protocol': 'blackhole', 'settings': {}}, target,
                         binary=binary, timeout_seconds=3)
