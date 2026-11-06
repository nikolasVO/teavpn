"""Outbound HTTPS fleet client. Redirects and ambient proxies are forbidden."""
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request

from . import StationError

PREFIX = "/api/router/fleet/v1"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class FleetClient:
    def __init__(self, origin, token=None, context=None, opener=None):
        parsed = urllib.parse.urlsplit(origin)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ("", "/"):
            raise StationError("HTTPS_FLEET_ORIGIN_REQUIRED")
        self.origin = origin.rstrip("/")
        self.token = token
        context = context or ssl.create_default_context()
        if context.verify_mode != ssl.CERT_REQUIRED or not context.check_hostname:
            raise StationError("TLS_VERIFICATION_REQUIRED")
        self.opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPSHandler(context=context))

    def post(self, path, body):
        if not (path in ("/agent/enroll", "/agent/heartbeat", "/agent/jobs/claim") or
                __import__("re").fullmatch(r"/agent/jobs/[A-Za-z0-9][A-Za-z0-9_.-]{0,95}/result", path)):
            raise StationError("FLEET_ENDPOINT_FORBIDDEN")
        headers = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "TeaVPN-Station/0.1"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        request = urllib.request.Request(self.origin + PREFIX + path, data=json.dumps(body).encode(), headers=headers, method="POST")
        try:
            with self.opener.open(request, timeout=20) as response:
                if response.status != 200 or response.geturl() != request.full_url:
                    raise StationError("FLEET_RESPONSE_REJECTED")
                raw = response.read(131073)
                if len(raw) > 131072:
                    raise StationError("FLEET_RESPONSE_TOO_LARGE")
                value = json.loads(raw)
                if not isinstance(value, dict):
                    raise ValueError()
                return value
        except urllib.error.HTTPError as exc:
            status = exc.code
            exc.close()
            if status in (301, 302, 303, 307, 308):
                raise StationError("FLEET_REDIRECT_REJECTED", http_status=status) from None
            raise StationError("FLEET_AUTH_REJECTED" if status in (401, 403) else "FLEET_HTTP_FAILED", http_status=status) from None
        except (urllib.error.URLError, OSError, ValueError):
            raise StationError("FLEET_CONNECTION_FAILED") from None
