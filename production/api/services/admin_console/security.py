"""Keep legacy administration routes from bypassing console roles."""
from .access import require


def check_legacy(actor, request):
    if request is None or actor.get('role') == 'superadmin':
        return
    path = request.url.path.removeprefix('/api')
    if path.startswith('/admin/console/'):
        return
    write = request.method not in ('GET', 'HEAD', 'OPTIONS')
    if path.startswith('/admin/xray/clients'):
        permission = ('subscriptions.create' if actor['role'] == 'sales' and
                      (request.method == 'DELETE' or (request.method == 'POST' and path.rstrip('/') == '/admin/xray/clients'))
                      else 'subscriptions.write') if write else 'subscriptions.read'
    elif path.startswith('/admin/users'):
        permission = 'customers.write' if write else 'customers.read'
    elif path.startswith(('/admin/plans', '/admin/promo-codes')):
        permission = 'catalog.write' if write else 'catalog.read'
    elif path.startswith(('/admin/stats', '/admin/orders', '/admin/metrics/daily-stats')):
        permission = 'finance.write' if write else 'finance.read'
    elif path.startswith('/admin/routers'):
        # Fleet service adds its own diagnostics/capability checks on writes.
        permission = 'routers.diagnostics' if write else 'routers.read'
    elif path.startswith('/admin/certificates'):
        permission = 'subscriptions.write' if write else 'subscriptions.read'
    elif path.startswith(('/admin/monitoring', '/admin/vpn/health', '/admin/vpn/realtime-status',
                          '/admin/pinned-ru-monitor', '/admin/vpn-infrastructure')) and not write:
        permission = 'routers.read'
    else:
        permission = 'legacy.owner'
    require(actor, permission)
