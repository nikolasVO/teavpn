#!/usr/bin/env python3
"""Build a privacy-only checked-deployer payload from a hash-verified live API.

Input: baseline.json {files: {relative_path: sha256}} alongside api/.
Only named history functions are patched. Access grants, accounts, scope,
commerce and all other functions are preserved from the actual baseline.
This command never connects to or writes a production host.
"""
import argparse
import ast
import difflib
import hashlib
import json
from pathlib import Path

REQUIRED = {'server.py', 'routes/__init__.py', 'core/config.py',
            'core/dependencies.py', 'services/subscriptions.py'}
ADDITIONAL = {'services/tea_brew/league.py'}
IMPORT = 'from services.privacy import dns_history_enabled, require_browsing_history\n'
REQUIRE = 'require_browsing_history()'
GUARDS = {
    'dns_monitor.py': {'process_dns_logs': 'if not dns_history_enabled():\n    return'},
    'services/domain_monitor.py': {
        'collect_domains': 'if not dns_history_enabled():\n    return {"pairs": 0, "nodes": {}, "disabled": True}',
        'recheck_client_domains': 'if not dns_history_enabled():\n    return 0'},
    'services/xray_log_parser.py': {
        'parse_and_store': 'if not dns_history_enabled():\n    return {"parsed": 0, "new_sites": 0, "disabled": True}'},
    'routes/dns.py': {
        'log_dns_query': 'if not dns_history_enabled():\n    return {"success": True, "stored": False, "log_id": None, "is_blocked": False}',
        'log_dns_batch': 'if not dns_history_enabled():\n    return {"success": True, "stored": False, "processed": 0}',
        'update_user_risk_zone': 'if not dns_history_enabled():\n    return',
        **{name: REQUIRE for name in ('calculate_user_risk_zone', 'get_user_dns_stats',
                                      'get_top_blocked_domains', 'check_domain')}},
    'routes/xray_domains.py': {name: REQUIRE for name in
        ('summary', 'violations', 'top', 'clients_overview', 'client_domains', 'collect_now')},
    'routes/xray.py': {name: REQUIRE for name in
        ('parse_xray_logs', 'get_client_activity', 'get_all_rkn_violations', 'get_activity_stats')},
    'routes/admin.py': {name: REQUIRE for name in
        ('admin_get_user_dns_logs', 'admin_get_user_stats', 'admin_get_user_risk_analysis',
         'admin_get_blocked_attempts', 'admin_get_vpn_logs')},
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def add_guards(source, guards):
    tree = ast.parse(source)
    functions = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    if not guards.keys() <= functions.keys():
        raise ValueError('Live source contract changed: missing ' + ','.join(guards.keys() - functions.keys()))
    lines = source.splitlines(keepends=True)
    for name in sorted(guards, key=lambda x: functions[x].lineno, reverse=True):
        node = functions[name]
        first = node.body[0]
        doc = isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str)
        start = first.end_lineno if doc else first.lineno - 1
        indent = ' ' * first.col_offset
        insertion = ''.join(indent + line + '\n' for line in guards[name].splitlines())
        lines[start:start] = [insertion]
    result = ''.join(lines)
    if 'from services.privacy import ' in result:
        raise ValueError('Expected an unpatched live baseline')
    # After the module docstring and any future imports, before normal imports.
    tree = ast.parse(result)
    offset = 0
    for node in tree.body:
        if (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
                or isinstance(node, ast.ImportFrom) and node.module == '__future__'):
            offset = node.end_lineno
        else:
            break
    lines = result.splitlines(keepends=True)
    lines[offset:offset] = [IMPORT]
    return ''.join(lines)


def remove_reverse_lookup(source):
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == 'reverse_dns')
    lines = source.splitlines(keepends=True)
    lines[node.lineno - 1:node.end_lineno] = [
        'def reverse_dns(ip):\n',
        '    """Never disclose a customer destination to an external enrichment service."""\n',
        '    return ip\n']
    result = ''.join(lines)
    # Loading historical DNS mappings at import time is also prohibited.
    result = result.replace('\n_load_dns_mappings()\n', '\n')
    if 'ip-api.com' in result or 'socket.gethostbyaddr(' in result:
        raise ValueError('External reverse lookup remains')
    return result


def protect_diagnostics(source):
    """Keep traffic/quota/route diagnostics, omit historical domains without reading them."""
    start = source.index('    # The collector uses only the first eight UUID characters.')
    end = source.index('    events = ', start)
    block = source[start:end]
    if not all(token in block for token in ('db.client_domains', 'db.domain_monitor_state', 'domain_total', 'ambiguous')):
        raise ValueError('Unexpected diagnostics contract')
    replacement = ('    domains, domain_total, ambiguous, monitor = [], 0, False, None\n'
                   '    if dns_history_enabled():\n' +
                   ''.join('    ' + line if line.strip() else line for line in block.splitlines(keepends=True)))
    return source[:start] + replacement + source[end:]


def build(baseline, output, privacy_source):
    if output.exists():
        raise ValueError('Use a new empty output directory')
    metadata = json.loads((baseline / 'baseline.json').read_text())
    root = baseline / 'api'
    for name, digest in metadata['files'].items():
        if Path(name).is_absolute() or '..' in Path(name).parts:
            raise ValueError('Unsafe baseline path')
        path = root / name
        if path.is_symlink() or not path.is_file() or sha(path.read_bytes()) != digest:
            raise ValueError('Baseline hash mismatch: ' + name)
    output.mkdir(parents=True, mode=0o700)
    changes = []
    files = {}
    for name in sorted(REQUIRED | GUARDS.keys() | ADDITIONAL):
        before = (root / name).read_bytes()
        source = before.decode()
        if name in GUARDS:
            source = add_guards(source, GUARDS[name])
        if name == 'services/xray_log_parser.py':
            source = remove_reverse_lookup(source)
        if name == 'routes/xray.py':
            source = protect_diagnostics(source)
        if name == 'services/tea_brew/league.py':
            marker = '    from .auth import cipher\n    encrypted = cipher().encrypt(body.contact.encode()).decode()'
            if source.count(marker) != 1:
                raise ValueError('Prize claim contract changed')
            source = source.replace(marker,
                '    config, _ = await game.settings(db)\n'
                '    if not (config["league_enabled"] and config["rules_approved"]):\n'
                '        fail(409, "Выдача призов не запущена")\n' + marker)
        compile(source, name, 'exec')
        after = source.encode()
        path = output / 'api' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(after)
        files['api/' + name] = sha(after)
        if before != after:
            changes.append({'file': name, 'before': sha(before), 'after': sha(after)})
            diff = ''.join(difflib.unified_diff(before.decode().splitlines(True), source.splitlines(True),
                                              fromfile='live/' + name, tofile='privacy/' + name))
            (output.parent / (output.name + '-' + name.replace('/', '_') + '.patch')).write_text(diff)
    path = output / 'api/services/privacy.py'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(privacy_source.read_bytes())
    files['api/services/privacy.py'] = sha(path.read_bytes())
    manifest = {'schema_version': 1, 'files': files}
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    receipt = {'baseline': metadata.get('release'), 'manifest_sha256': sha((output/'manifest.json').read_bytes()),
               'changes': changes, 'new_files': ['services/privacy.py'],
               'unchanged_required_files': sorted(REQUIRED),
               'scope_account_subscription_commerce_changes': False}
    (output.parent / (output.name + '-receipt.json')).write_text(json.dumps(receipt, indent=2) + '\n')
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--privacy-source', type=Path, default=Path(__file__).resolve().parents[2] / 'production/api/services/privacy.py')
    args = parser.parse_args()
    print(json.dumps(build(args.baseline, args.output, args.privacy_source), indent=2))
