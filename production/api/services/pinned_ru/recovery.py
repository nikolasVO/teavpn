"""Compatibility gate for operator recovery plans; never performs rollback."""
import hashlib
from .policy import SCHEMA, PolicyError, canonical_bytes, mandatory_domains

COMPONENTS = {'backend', 'compiler', 'android', 'router', 'database', 'active_rules'}


def seed_digest():
    return hashlib.sha256(canonical_bytes(mandatory_domains())).hexdigest()


def validate_recovery(target):
    if not isinstance(target, dict) or set(target) != COMPONENTS:
        raise PolicyError('recovery_requires_all_six_components')
    for name, component in target.items():
        if (component.get('policy_schema') != SCHEMA or component.get('mandatory_seed_sha256') != seed_digest()
                or component.get('preserves_ru_or_block') is not True or component.get('tested') is not True):
            raise PolicyError('unsafe_recovery_component_' + name)
    return True
