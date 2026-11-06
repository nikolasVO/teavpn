#!/usr/bin/env python3
"""Read-only, credential-free production health probe. Never starts pairing.

Usage: python3 routers/firmware/tests/check_public_health.py
Only GET /api/health is requested; no account, device, billing or provisioning
endpoint is called. The output contains health flags, not arbitrary responses.
"""
import json
import sys
from datetime import datetime, timezone
import urllib.error
import urllib.request


URL = "https://vpntea.store/api/health"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, url):
        return None


def main():
    result = {"checked_at": datetime.now(timezone.utc).isoformat(), "url": URL,
              "method": "GET", "credentials": False}
    try:
        request = urllib.request.Request(URL, headers={"Accept": "application/json", "User-Agent": "TeaVPN-Router-HealthCheck/1.0"})
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=15) as response:
            raw = response.read(16385)
            if len(raw) > 16384:
                raise ValueError("Oversized response")
            value = json.loads(raw)
            result.update(http_status=response.status, healthy=value.get("status") == "ok",
                          database_connected=value.get("database") == "connected",
                          version=value.get("version") if isinstance(value.get("version"), str) else None)
    except urllib.error.HTTPError as error:
        result.update(http_status=error.code, healthy=False)
    except (OSError, ValueError, TypeError, AttributeError):
        result.update(http_status=None, healthy=False, error="Health endpoint unavailable or invalid")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("healthy") and result.get("database_connected") else 1


if __name__ == "__main__":
    sys.exit(main())
