#!/usr/bin/env python3
"""Check real guest accrual using a fresh synthetic player, never a customer.

Creates one isolated guest with three seconds of test credit. Credentials remain
in memory; receipts contain no tokens. Does not connect VPN or contact providers.
"""
import argparse
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def check(base):
    parsed = urllib.parse.urlsplit(base)
    if (parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in ("", "/")
            or not ((parsed.scheme == "https" and parsed.hostname == "teavpn.cc")
                    or (parsed.scheme == "http" and parsed.hostname == "127.0.0.1"))):
        raise ValueError("Expected the local candidate or official HTTPS origin")
    opener = urllib.request.build_opener(NoRedirect())
    def request(path, body=None, token=None, expected=200):
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base.rstrip("/") + path, data=data, headers=headers)
        try:
            response = opener.open(req, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            if response.status != expected:
                raise RuntimeError("Guest smoke check failed: " + path + " HTTP " + str(response.status))
            if response.headers.get("Cache-Control", "").lower() != "no-store":
                raise RuntimeError("Guest response could be cached: " + path)
            if expected != 200:
                return None
            raw = response.read(1000001)
            if len(raw) > 1000000:
                raise RuntimeError("Guest response too large")
            return json.loads(raw)
    prefix = "/api/tea-brew/v1"
    providers = request(prefix + "/auth/providers")
    identity = {"installation_id": str(uuid.uuid4()), "secret": secrets.token_urlsafe(32),
                "platform": "ios", "device_name": "TEA BREW release verification"}
    guest = request(prefix + "/auth/guest", identity)
    token = guest["token"]
    state = request(prefix + "/state", token=token)
    if (state["balance_seconds"] != 0 or state["daily_taps"] != 0
            or state["free_connections_enabled"] or state["league_enabled"]):
        raise RuntimeError("Unexpected initial guest state or launch gates")
    session = request(prefix + "/tap-sessions", {}, token)
    time.sleep(0.35)
    batch = {"session_id": session["session_id"], "batch_id": str(uuid.uuid4()),
             "events": [{"id": str(uuid.uuid4()), "offset_ms": value} for value in (0, 125, 250)]}
    reply = request(prefix + "/taps", batch, token)
    if (reply["accepted"] != 3 or reply["credited_seconds"] != 3
            or reply["state"]["balance_seconds"] != 3 or reply["state"]["daily_taps"] != 3):
        raise RuntimeError("Three guest taps were not credited exactly once")
    if request(prefix + "/taps", batch, token) != reply:
        raise RuntimeError("Replay did not return the original result")
    state = request(prefix + "/state", token=token)
    if state["balance_seconds"] != 3 or state["daily_taps"] != 3:
        raise RuntimeError("Replay changed the guest balance")
    month = state["day"][:7]
    request(prefix + "/calendar?month=" + month, token=token)
    request(prefix + "/league", token=token)
    request(prefix + "/notifications", token=token)
    request(prefix + "/prizes", token=token)
    request("/api/mobile/v1/account", token=token, expected=401)
    return {"guest_taps": 3, "balance_seconds": 3, "replay_unchanged": True,
            "customer_access_denied": True, "free_connections_enabled": False,
            "league_enabled": False, "providers": providers}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    args = parser.parse_args()
    print(json.dumps(check(args.base), sort_keys=True))
