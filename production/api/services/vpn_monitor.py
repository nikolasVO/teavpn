"""
VPN Monitoring Service
Real-time monitoring of OpenVPN connections and logs
"""

import asyncio
import aiofiles
import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional
import os

logger = logging.getLogger(__name__)

# OpenVPN status file paths
STATUS_FILES = [
    '/etc/openvpn/server/logs/status-main.log',
    '/run/openvpn-server/status-vpn-main.log',
]

LOG_FILES = [
    '/etc/openvpn/server/logs/vpn-main.log',
]


async def parse_openvpn_status() -> Dict:
    """Parse OpenVPN status file and return active sessions"""

    for status_path in STATUS_FILES:
        try:
            if not os.path.exists(status_path):
                continue

            async with aiofiles.open(status_path, 'r') as f:
                content = await f.read()

            sessions = []
            routing_table = []
            global_stats = {}
            server_time = None

            for line in content.strip().split('\n'):
                if line.startswith('TIME,'):
                    parts = line.split(',')
                    server_time = parts[1] if len(parts) > 1 else None

                elif line.startswith('CLIENT_LIST,'):
                    parts = line.split(',')
                    if len(parts) >= 8:
                        sessions.append({
                            'common_name': parts[1],
                            'real_address': parts[2],
                            'virtual_address': parts[3],
                            'bytes_received': int(parts[5]) if parts[5].isdigit() else 0,
                            'bytes_sent': int(parts[6]) if parts[6].isdigit() else 0,
                            'connected_since': parts[7],
                            'status': 'active'
                        })

                elif line.startswith('ROUTING_TABLE,'):
                    parts = line.split(',')
                    if len(parts) >= 4:
                        routing_table.append({
                            'virtual_address': parts[1],
                            'common_name': parts[2],
                            'real_address': parts[3],
                            'last_ref': parts[4] if len(parts) > 4 else None
                        })

                elif line.startswith('GLOBAL_STATS,'):
                    parts = line.split(',')
                    if len(parts) >= 3:
                        global_stats[parts[1]] = parts[2]

            return {
                'success': True,
                'server_time': server_time,
                'active_sessions': sessions,
                'routing_table': routing_table,
                'global_stats': global_stats,
                'active_count': len(sessions),
                'status_file': status_path
            }

        except Exception as e:
            logger.error(f'Failed to parse status file {status_path}: {e}')
            continue

    return {
        'success': False,
        'error': 'No status file found',
        'active_sessions': [],
        'active_count': 0
    }


async def get_vpn_logs(lines: int = 100) -> List[Dict]:
    """Get recent VPN log entries"""

    log_entries = []

    for log_path in LOG_FILES:
        try:
            if not os.path.exists(log_path):
                continue

            async with aiofiles.open(log_path, 'r') as f:
                content = await f.read()

            all_lines = content.strip().split('\n')
            recent_lines = all_lines[-lines:] if len(all_lines) > lines else all_lines

            for line in recent_lines:
                # Parse log line
                entry = parse_log_line(line)
                if entry:
                    log_entries.append(entry)

            break

        except Exception as e:
            logger.error(f'Failed to read log file {log_path}: {e}')
            continue

    return log_entries


def parse_log_line(line: str) -> Optional[Dict]:
    """Parse a single log line"""

    if not line.strip():
        return None

    # Determine log type
    log_type = 'info'

    if 'error' in line.lower() or 'failed' in line.lower():
        log_type = 'error'
    elif 'warning' in line.lower() or 'WARN' in line:
        log_type = 'warning'
    elif 'TLS:' in line or 'VERIFY' in line:
        log_type = 'auth'
    elif 'Peer Connection' in line:
        log_type = 'connection'
    elif 'SENT CONTROL' in line or 'PUSH_REPLY' in line:
        log_type = 'config'

    return {
        'message': line,
        'type': log_type,
        'timestamp': datetime.now(timezone.utc).isoformat()
    }


async def get_server_health() -> Dict:
    """Get overall VPN server health status"""

    import subprocess

    health = {
        'openvpn_running': False,
        'ip_forward_enabled': False,
        'iptables_nat_configured': False,
        'issues': []
    }

    # Check OpenVPN service
    try:
        result = subprocess.run(
            ['systemctl', 'is-active', 'openvpn-server@vpn-main'],
            capture_output=True, text=True
        )
        health['openvpn_running'] = result.stdout.strip() == 'active'
        if not health['openvpn_running']:
            health['issues'].append('OpenVPN service is not running')
    except:
        health['issues'].append('Cannot check OpenVPN service status')

    # Check IP forwarding
    try:
        async with aiofiles.open('/proc/sys/net/ipv4/ip_forward', 'r') as f:
            content = await f.read()
            health['ip_forward_enabled'] = content.strip() == '1'
            if not health['ip_forward_enabled']:
                health['issues'].append('IP forwarding is disabled')
    except:
        health['issues'].append('Cannot check IP forwarding')

    # Check iptables NAT
    try:
        result = subprocess.run(
            ['iptables', '-t', 'nat', '-L', 'POSTROUTING', '-n'],
            capture_output=True, text=True
        )
        health['iptables_nat_configured'] = 'MASQUERADE' in result.stdout and '10.28.0.0' in result.stdout
        if not health['iptables_nat_configured']:
            health['issues'].append('NAT rules not properly configured')
    except:
        health['issues'].append('Cannot check iptables NAT rules')

    health['healthy'] = len(health['issues']) == 0

    return health
