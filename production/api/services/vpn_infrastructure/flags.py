"""Opt-in issuance switch. Existing profiles do not depend on new collections."""
import os


def routing_enabled():
    return os.environ.get("TEAVPN_ROUTING_POLICIES", "false").strip().lower() in {"true", "1"}
