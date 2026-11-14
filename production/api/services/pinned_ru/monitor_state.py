"""Deterministic, exact-IP service health. Monitoring cannot change RU policy."""
from copy import deepcopy
import hashlib
import math
import re

from .policy import PolicyError, canonical_bytes, public_ip

DEFAULTS = {
    'browser_enabled': True, 'auto_ru_mode': 'observe',
    'browser_interval_seconds': 1800, 'confirmation_checks': 2,
    'confirmation_interval_seconds': 60, 'confirmation_window_seconds': 3600,
    'fresh_seconds': 28800, 'stale_alert_seconds': 86400,
    'deny_ttl_seconds': 1800, 'recovery_successes': 2,
    'network_backoff_seconds': 300, 'challenge_backoff_seconds': 3600,
    'max_backoff_seconds': 86400, 'global_parallelism': 1,
    'service_gap_seconds': 10, 'result_retention_days': 14,
    'comparison_max_age_seconds': 3600, 'auto_ru_confirmations': 3,
}
OUTCOMES = frozenset({
    'AVAILABLE', 'EXPLICIT_VPN_RESTRICTION', 'ACCESS_DENIED_UNCLASSIFIED',
    'GEO_RESTRICTION_SUSPECTED', 'CAPTCHA_OR_BOT_CHALLENGE', 'RATE_LIMITED',
    'AUTH_REQUIRED', 'PARTIAL_FAILURE', 'NETWORK_ERROR', 'INCONCLUSIVE',
})
AMBIGUOUS = frozenset({'CAPTCHA_OR_BOT_CHALLENGE', 'RATE_LIMITED', 'AUTH_REQUIRED',
                       'PARTIAL_FAILURE', 'NETWORK_ERROR', 'INCONCLUSIVE',
                       'ACCESS_DENIED_UNCLASSIFIED', 'GEO_RESTRICTION_SUSPECTED'})
IDENTITY = ('service_id', 'scenario_id', 'profile_revision', 'egress_id', 'expected_exit_ip')


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}', value):
        raise PolicyError('invalid_monitor_identifier')
    return value


def pair_id(value):
    revision = value['profile_revision']
    if type(revision) is not int or not 1 <= revision < 2**53:
        raise PolicyError('invalid_profile_revision')
    identity = [identifier(value[key]) for key in ('service_id', 'scenario_id', 'egress_id')]
    identity += [revision, public_ip(value['expected_exit_ip'])]
    return hashlib.sha256(canonical_bytes(identity)).hexdigest()


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise PolicyError('invalid_monitor_time')
    return float(value)


def settings(value=None):
    supplied = value or {}
    if not isinstance(supplied, dict) or set(supplied)-set(DEFAULTS):
        raise PolicyError('invalid_monitor_settings')
    result = {**DEFAULTS, **supplied}
    if type(result['browser_enabled']) is not bool or result['auto_ru_mode'] not in ('observe', 'enforce'):
        raise PolicyError('invalid_monitor_mode')
    bounds = {
        'browser_interval_seconds': (300, 86400), 'confirmation_checks': (2, 5),
        'confirmation_interval_seconds': (60, 3600), 'confirmation_window_seconds': (180, 86400),
        'fresh_seconds': (60, 604800), 'stale_alert_seconds': (60, 2592000),
        'deny_ttl_seconds': (60, 86400), 'recovery_successes': (2, 5),
        'network_backoff_seconds': (60, 86400), 'challenge_backoff_seconds': (300, 86400),
        'max_backoff_seconds': (300, 604800), 'global_parallelism': (1, 4),
        'service_gap_seconds': (1, 300), 'result_retention_days': (1, 90),
        'comparison_max_age_seconds': (60, 86400), 'auto_ru_confirmations': (3, 10),
    }
    for key, (minimum, maximum) in bounds.items():
        if type(result[key]) is not int or not minimum <= result[key] <= maximum:
            raise PolicyError('invalid_monitor_setting_'+key)
    if (result['stale_alert_seconds'] < result['fresh_seconds']
            or result['confirmation_window_seconds'] < (result['confirmation_checks']+1)*result['confirmation_interval_seconds']
            or result['max_backoff_seconds'] < max(result['network_backoff_seconds'], result['challenge_backoff_seconds'])):
        raise PolicyError('inconsistent_monitor_intervals')
    return result


def normalize_result(value, job, now):
    """No raw HTML, cookies, URL query strings or free-form browser output stored."""
    if not isinstance(value, dict) or value.get('status') not in OUTCOMES:
        raise PolicyError('invalid_probe_outcome')
    if any(value.get(key) != job.get(key) for key in ('service_id', 'scenario_id', 'profile_revision', 'egress_id')):
        raise PolicyError('probe_identity_mismatch')
    expected = public_ip(job['expected_exit_ip'])
    checked = number(value.get('checked_at', now))
    if checked > now+5 or checked < job.get('requested_at', now)-5:
        raise PolicyError('probe_time_outside_job')
    if type(value.get('egress_verified')) is not bool:
        raise PolicyError('probe_egress_verification_required')
    verified = value['egress_verified']
    if verified and public_ip(value.get('exit_ip')) != expected:
        raise PolicyError('probe_egress_ip_mismatch')
    if not verified and (value.get('exit_ip') is not None or value['status'] != 'NETWORK_ERROR'):
        raise PolicyError('unverified_egress_cannot_classify_service')
    flags = ('profile_verified', 'scenario_completed', 'visible_blocking_message', 'verified_api_denial')
    if any(type(value.get(flag, False)) is not bool for flag in flags):
        raise PolicyError('invalid_probe_evidence_flag')
    for field in ('evidence_sha256', 'environment_sha256'):
        if not isinstance(value.get(field), str) or not re.fullmatch(r'[0-9a-f]{64}', value[field]):
            raise PolicyError('invalid_probe_'+field)
    reason = value.get('reason', value['status'].lower())
    if not isinstance(reason, str) or not re.fullmatch(r'[a-z0-9_.:-]{1,128}', reason):
        raise PolicyError('invalid_probe_reason')
    row = {key: job[key] for key in IDENTITY}
    row.update({key: job.get(key) for key in ('egress_country', 'egress_role')})
    row['monitor_policy'] = job.get('monitor_policy', 'PINNED_RU')
    row.update({key: value.get(key, False) for key in flags})
    row.update(checked_at=checked, exit_ip=expected if verified else None, egress_verified=verified,
               status=value['status'], evidence_sha256=value['evidence_sha256'],
               environment_sha256=value['environment_sha256'], reason=reason,
               confidence='low', source='central_browser', request_id=job['request_id'])
    if row['status'] == 'AVAILABLE' and not (verified and row['profile_verified'] and row['scenario_completed']):
        row.update(status='INCONCLUSIVE', reason='public_scenario_not_completed')
    observations = value.get('dependency_observations', [])
    if not isinstance(observations, list) or len(observations) > 32:
        raise PolicyError('invalid_dependency_observations')
    from .policy import canonical_domain
    row['dependency_observations'] = []
    for observation in observations:
        if (not isinstance(observation, dict) or set(observation) != {'domain', 'kind', 'evidence_sha256'}
                or observation['kind'] != 'blocked_subresource'
                or not re.fullmatch(r'[0-9a-f]{64}', str(observation['evidence_sha256']))):
            raise PolicyError('invalid_dependency_observation')
        domain = canonical_domain(observation['domain'])
        if domain != observation['domain']:
            raise PolicyError('noncanonical_dependency_domain')
        row['dependency_observations'].append({**observation, 'domain': domain})
    return row


def explicit_denial(result):
    return (result.get('egress_verified') is True and result.get('profile_verified') is True
            and result.get('status') in ('EXPLICIT_VPN_RESTRICTION', 'ACCESS_DENIED_UNCLASSIFIED', 'GEO_RESTRICTION_SUSPECTED')
            and (result.get('visible_blocking_message') is True or result.get('verified_api_denial') is True))


def projection(state, now, options=None):
    opts = settings(options)
    result = deepcopy(state or {})
    if result.get('admin_denied') is True:
        status = 'ADMIN_DENY'
    elif result.get('deny_until', 0) > now and result.get('stable_status') == 'CONFIRMED_SERVICE_DENY':
        status = 'CONFIRMED_SERVICE_DENY'
    elif result.get('last_success_at') is not None:
        status = 'FRESH_AVAILABLE' if now-result['last_success_at'] <= opts['fresh_seconds'] else 'STALE_AVAILABLE'
    else:
        status = 'UNKNOWN' if result.get('profile_verified') else 'UNVERIFIED'
    result.update(status=status, stale_alert=bool(result.get('last_success_at') is not None
                      and now-result['last_success_at'] > opts['stale_alert_seconds']))
    return result


def transition(previous, result, now, options=None, comparison=None):
    """Suspicion + two later confirmations >=60s. Ambiguity never denies."""
    opts = settings(options)
    state = deepcopy(previous or {})
    if state and any(state.get(key) != result[key] for key in IDENTITY):
        raise PolicyError('service_health_exact_pair_changed')
    state.update({key: result[key] for key in IDENTITY})
    state.update({key: result.get(key) for key in ('egress_country', 'egress_role')})
    state['monitor_policy'] = result.get('monitor_policy', 'PINNED_RU')
    if result.get('request_id') in state.get('recent_requests', []):
        return projection(state, now, opts)
    checked = result['checked_at']
    if checked < state.get('last_checked_at', -1):
        return projection(state, now, opts)
    state.update(last_checked_at=checked, last_outcome=result['status'],
                 profile_verified=result['profile_verified'], evidence_sha256=result['evidence_sha256'],
                 confidence='low', reason=result['reason'])
    state['recent_requests'] = (state.get('recent_requests', [])+[result['request_id']])[-16:]
    state.setdefault('stable_status', 'UNKNOWN')
    if state.get('environment_sha256') not in (None, result['environment_sha256']):
        state['denial_observations'] = []
        state['recovery_observations'] = []
    state['environment_sha256'] = result['environment_sha256']
    normal = now+opts['browser_interval_seconds']
    state['next_check_at'] = normal
    if result['status'] == 'AVAILABLE':
        state.update(last_success_at=checked, stable_status='AVAILABLE', confidence='high',
                     denial_observations=[], ambiguous_streak=0)
        successes = state.get('recovery_observations', [])
        if not successes or checked-successes[-1] >= opts['confirmation_interval_seconds']:
            successes = (successes+[checked])[-opts['recovery_successes']:]
        state['recovery_observations'] = successes
        if state.get('deny_until', 0) > now and len(successes) < opts['recovery_successes']:
            state['stable_status'] = 'CONFIRMED_SERVICE_DENY'
            state['next_check_at'] = now+opts['confirmation_interval_seconds']
        else:
            state['deny_until'] = 0
    elif explicit_denial(result):
        observations = [r for r in state.get('denial_observations', [])
                        if checked-r['at'] <= opts['confirmation_window_seconds']]
        if not observations or checked-observations[-1]['at'] >= opts['confirmation_interval_seconds']:
            observations.append({'at': checked, 'request_id': result['request_id'], 'evidence_sha256': result['evidence_sha256']})
        state['denial_observations'] = observations[-max(opts['confirmation_checks']+1, opts['auto_ru_confirmations']):]
        state['recovery_observations'] = []
        comparable = bool(comparison and comparison.get('status') == 'AVAILABLE'
            and comparison.get('egress_verified') is True and comparison.get('profile_verified') is True
            and comparison.get('scenario_completed') is True and comparison.get('expected_exit_ip') != result['expected_exit_ip']
            and all(comparison.get(k) == result.get(k) for k in ('service_id', 'scenario_id', 'profile_revision', 'environment_sha256'))
            and 0 <= now-comparison.get('checked_at', -1) <= opts['comparison_max_age_seconds'])
        state.update(confidence='high' if comparable and comparison.get('egress_role') == 'RESIDENTIAL_CONTROL' else 'medium',
                     comparison_available=comparable, residential_control=bool(comparable and comparison.get('egress_role') == 'RESIDENTIAL_CONTROL'),
                     comparison_role=comparison.get('egress_role') if comparable else None,
                     next_check_at=now+opts['confirmation_interval_seconds'])
        if len(observations) >= opts['confirmation_checks']+1 and comparable:
            state.update(stable_status='CONFIRMED_SERVICE_DENY', deny_until=now+opts['deny_ttl_seconds'],
                         confirmed_at=now, reason='repeated_explicit_pair_restriction_with_working_comparison')
            state['next_check_at'] = min(normal, now+opts['deny_ttl_seconds'])
        elif len(observations) >= opts['confirmation_checks']+1:
            state['next_check_at'] = min(normal, now+300)
            state['reason'] = 'restriction_without_comparable_working_control'
    else:
        # A CAPTCHA/429/auth/intermittent error interrupts confirmation; retain
        # a prior success or an already-confirmed denial only until its TTL.
        state['denial_observations'] = []
        state['recovery_observations'] = []
        streak = min(10, state.get('ambiguous_streak', 0)+1)
        state['ambiguous_streak'] = streak
        initial = opts['network_backoff_seconds'] if result['status'] == 'NETWORK_ERROR' else opts['challenge_backoff_seconds']
        state['next_check_at'] = now+min(opts['max_backoff_seconds'], initial*2**(streak-1))
    return projection(state, now, opts)
