"""Server-side privacy defaults. DNS resolution does not require browsing history."""
import os


def dns_history_enabled():
    """Legacy collection is explicit opt-in and incompatible with the iOS privacy profile."""
    return os.environ.get("TEAVPN_LEGACY_DNS_HISTORY_ENABLED", "").strip().lower() == "true"


def require_browsing_history():
    """Disable legacy history views and profiling as well as future collection."""
    if not dns_history_enabled():
        from fastapi import HTTPException
        raise HTTPException(410, "Browsing history and profiling are disabled",
                            headers={"Cache-Control": "no-store"})
