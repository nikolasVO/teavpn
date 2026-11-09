"""Measured telemetry only. Missing instruments remain null, never zero."""
from datetime import datetime, timezone
import math

from .diagnostics import probe_server

METRICS = {'rtt_ms','packet_loss_percent','cpu_percent','ram_used_bytes','ram_total_bytes',
           'rx_bytes','tx_bytes','rx_bytes_per_second','tx_bytes_per_second','active_connections',
           'connection_errors','route_probe_duration_ms'}


def validate_metrics(metrics):
    if not isinstance(metrics, dict) or set(metrics) - METRICS:
        raise ValueError('Unsupported infrastructure metric')
    for key, value in metrics.items():
        if value is not None and (type(value) not in (int,float) or not math.isfinite(value) or value < 0):
            raise ValueError('Invalid infrastructure measurement')
        if value is not None and key in ('cpu_percent','packet_loss_percent') and value > 100:
            raise ValueError('Invalid percentage measurement')
    return {key: metrics.get(key) for key in sorted(METRICS)}


async def probe_and_store(db, server, protocol):
    observation = await probe_server(server, protocol)
    await db.vpn_infra_diagnostics.insert_one(dict(observation))
    # First hop probes stay in diagnostics. They cannot overwrite route health.
    return observation


async def record_operator_health(db, *, scope, target_id, status, metrics, observed_at,
                                 vpn_handshake=None, transit=None, error_stage=None):
    if scope not in ('server','route') or status not in ('healthy','unhealthy','unknown'):
        raise ValueError('Invalid health observation scope or status')
    moment = datetime.fromisoformat(observed_at.replace('Z', '+00:00'))
    if moment.tzinfo is None or abs((datetime.now(timezone.utc) - moment).total_seconds()) > 300:
        raise ValueError('Health observation is stale or has no timezone')
    if scope == 'route' and status == 'healthy' and (vpn_handshake is not True or transit is not True):
        raise ValueError('Route success requires authenticated VPN and transit checks')
    if error_stage not in (None,'dns','tcp','tls','vpn_handshake','transit'):
        raise ValueError('Invalid connection failure stage')
    previous = await db.vpn_infra_health.find_one({'scope': scope, 'target_id': target_id})
    failures = (previous or {}).get('consecutive_failures', 0) + 1 if status == 'unhealthy' else 0
    observation = {'scope': scope, 'target_id': target_id, 'status': status,
                   'source': 'server_operator', 'observed_at': observed_at,
                   'metrics': validate_metrics(metrics), 'consecutive_failures': failures,
                   'vpn_handshake': vpn_handshake, 'transit': transit, 'error_stage': error_stage}
    await db.vpn_infra_health.update_one({'scope': scope, 'target_id': target_id}, {'$set': observation}, upsert=True)
    return observation


async def summary(db):
    measured = await db.vpn_infra_health.find({}, {'_id': 0}).to_list(2000)
    client_reports = await db.vpn_infra_diagnostics.count_documents({'source': 'client_report'})
    events = await db.vpn_infra_events.count_documents({'kind': 'failover'})
    diagnostics = await db.vpn_infra_diagnostics.find({}, {'_id': 0}).sort('observed_at', -1).limit(100).to_list(100)
    from .usage import summary as usage_summary
    return {'measurements': measured, 'diagnostics': diagnostics, 'failover_events': events,
            'configuration_distribution': await usage_summary(db),
            'client_report_count': client_reports, 'metrics_collected': bool(measured),
            'server_metrics_source': 'server_operator', 'client_metrics_source': 'client_report',
            'traffic_content_collected': False}
