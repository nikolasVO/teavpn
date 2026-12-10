import os
import sys
from pathlib import Path

import pytest

os.environ["JWT_SECRET"] = "test-only-signing-key-never-for-production-0000000000"
os.environ["TELEGRAM_BOT_TOKEN"] = "12345:test-only-token"
os.environ["MONGO_URL"] = "mongodb://127.0.0.1:1"
os.environ["DB_NAME"] = "teavpn_test"
os.environ["TEAVPN_TESTING"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "deploy" / "teavpn"))


@pytest.fixture
def legacy_canonical_template(monkeypatch):
    """Keep legacy provisioning tests independent of the current RU3/RU4 rollout.

    The real compiler still validates an immutable shipped snapshot; no
    protocol, country, digest or authorization checks are replaced by doubles.
    """
    from services.vpn_infrastructure import protocols
    snapshot = Path(__file__).with_name('fixtures') / 'legacy_client_template.json'
    monkeypatch.setattr(protocols, 'TEMPLATE', snapshot)
    return snapshot
