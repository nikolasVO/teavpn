#!/usr/bin/env python3
"""Make synthetic visual fixtures. No production service or credentials are used."""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit('Usage: make-brew-preview-fixtures.py <output-directory>')
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
now = datetime.now(timezone.utc)
iso = lambda dt: dt.isoformat(timespec='milliseconds').replace('+00:00', 'Z')
for percent in (0, 25, 50, 75, 90, 100):
    taps = round(percent * 2700 / 100)
    fixture = {
        'owner': 'guest_synthetic_preview_only', 'guest': True,
        'server_time': iso(now), 'day': now.date().isoformat(),
        'reset_at': iso(now + timedelta(hours=8)), 'balance_seconds': taps,
        'balance_limit_seconds': 86400, 'daily_taps': taps, 'daily_tap_limit': 2700,
        'seconds_per_tap': 1, 'taps_per_second': 8, 'tea_strength': float(percent),
        'streak': 0, 'best_streak': 0, 'points': 0, 'nickname': 'Preview',
        'selected_cup': 'TEA BASIC', 'cups': ['TEA BASIC'], 'enabled': True,
        'free_connections_enabled': False, 'haptics': False,
        'marketing_notifications': False, 'league_enabled': False,
        'speed_mbps': 20, 'daily_traffic_bytes': 0, 'daily_traffic_limit_bytes': 5368709120,
        'tasks': [], 'next_reward': None,
        'referrals': {'awarded': 0, 'season_limit': 5, 'points': 500, 'active_days_required': 3},
    }
    (out / f'state-{percent:03}.json').write_text(json.dumps(fixture, ensure_ascii=False) + '\n')
