#!/usr/bin/env python3
"""Live router API + authenticated tunnel check; JSON credentials arrive on stdin.

Run from the repository root with the verified OpenWrt runtime Docker image
already present. Reads {email,password}; never prints credentials, bearer tokens,
pairing codes, account IDs, VPN UUIDs or full configurations. This creates and
revokes only a temporary router binding against an existing operator test grant.
No account, grant, purchase or VPN identity is created by this utility.
"""
import argparse
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from urllib.parse import urlparse

IMAGE = "teavpn-rd23-runtime-smoke:25.12.6"


class CheckError(Exception):
    pass


class ApiError(CheckError):
    def __init__(self, status, path):
        self.status = status
        super().__init__("API HTTP " + str(status) + " at " + path.split("?", 1)[0])


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class API:
    def __init__(self, site):
        parsed = urlparse(site)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password or parsed.path not in ("", "/"):
            raise CheckError("A plain HTTPS website origin is required")
        self.base = site.rstrip("/") + "/api"
        self.opener = urllib.request.build_opener(NoRedirect())

    def call(self, path, method="GET", body=None, token=None):
        headers = {"Accept": "application/json", "User-Agent": "TeaVPN-Operator-Live-Check/1"}
        if token:
            headers["Authorization"] = "Bearer " + token
        encoded = None
        if body is not None:
            encoded = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self.base + path, data=encoded, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=20) as response:
                value = json.loads(response.read(262145))
                if not isinstance(value, dict):
                    raise ValueError()
                if path.startswith("/router/v1/") and response.headers.get("Cache-Control") != "no-store":
                    raise CheckError("Router response is missing no-store protection")
                return value
        except urllib.error.HTTPError as error:
            raise ApiError(error.code, path) from None
        except (OSError, ValueError, urllib.error.URLError):
            raise CheckError("HTTPS API request failed") from None


CONTAINER_PROBE = r'''
import ipaddress,json,subprocess,time
from pathlib import Path
path='/probe/config.json'
result={'up':False,'stage':'config_validation'}
child=None
def curl_failure(code):
    return {5:'dns',6:'dns',7:'connect_failed',28:'connect_timeout',35:'TLS_handshake',
            52:'empty_reply',56:'receive_failure',60:'TLS_certificate',97:'SOCKS_general'}.get(code,'other_curl_error' if code else None)
def xray_failures():
    log=Path('/tmp/teavpn-router-live-xray-error.log')
    content=log.read_text(errors='replace')[-65536:].lower() if log.exists() else ''
    classes=[]
    for matched,label in (
        ('x509' in content or 'certificate' in content,'TLS_certificate'),
        ('connection refused' in content,'connect_refused'),
        ('timeout' in content,'transport_timeout'),
        ('no such host' in content or 'failed to lookup' in content,'dns'),
        ('status code' in content or 'bad status' in content or 'unexpected http' in content,'HTTP_upstream_status'),
        ('handshake' in content,'transport_handshake'),
        ('failed to find an available destination' in content,'destination_unavailable'),
        ('failed to process outbound traffic' in content,'outbound_failed'),
    ):
        if matched:classes.append(label)
    return classes
try:
    checked=subprocess.run(['/usr/bin/xray','run','-test','-config',path],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15)
    if checked.returncode:
        raise RuntimeError()
    child=subprocess.Popen(['/usr/bin/xray','run','-config',path],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    time.sleep(1)
    result['stage']='https_204'
    common=['/usr/bin/curl','--disable','--silent','--show-error','--max-time','12','--connect-timeout','4','--socks5-hostname','127.0.0.1:10808','--proto','=https']
    result['initial_failure']=None
    for attempt in range(1,4):
        checked=subprocess.run(common+['--output','/dev/null','--write-out','%{http_code}','https://www.gstatic.com/generate_204'],capture_output=True,text=True,timeout=15)
        result['health_attempts']=attempt
        result['https_status']=checked.stdout.strip() if checked.stdout.strip().isdigit() else None
        result['curl_exit_code']=checked.returncode
        result['curl_failure']=curl_failure(checked.returncode)
        if not checked.returncode and result['https_status']=='204':
            break
        if attempt==1:result['initial_failure']=curl_failure(checked.returncode) or 'unexpected_http_status'
        if attempt<3:time.sleep(2)
    else:raise RuntimeError()
    result['stage']='public_ip'
    traced=subprocess.run(common+['--fail','https://www.cloudflare.com/cdn-cgi/trace'],capture_output=True,text=True,timeout=15)
    result['curl_exit_code']=traced.returncode
    result['curl_failure']=curl_failure(traced.returncode)
    fields=dict(line.split('=',1) for line in traced.stdout.splitlines() if '=' in line)
    address=ipaddress.ip_address(fields.get('ip',''))
    if traced.returncode or not address.is_global:
        raise RuntimeError()
    result.update(up=True,stage='complete',egress_ip=str(address),observed_country=fields.get('loc'))
except Exception:
    pass
finally:
    if child:
        child.terminate()
        try:child.wait(timeout=3)
        except subprocess.TimeoutExpired:child.kill();child.wait(timeout=3)
    result['xray_failures']=xray_failures()
print(json.dumps(result))
'''


def tunnel_probe(outbound, image=IMAGE):
    """Run the real ARM OpenWrt Xray binary; no host ports or router changes."""
    if not isinstance(outbound, dict) or outbound.get("protocol") != "vless":
        raise CheckError("Expected a canonical VLESS outbound")
    container = "teavpn-router-live-" + secrets.token_hex(8)
    with tempfile.TemporaryDirectory(prefix="teavpn-router-live-") as directory:
        config = {
            "log": {"loglevel": "warning", "error": "/tmp/teavpn-router-live-xray-error.log"},
            "inbounds": [{"tag": "probe", "listen": "127.0.0.1", "port": 10808, "protocol": "socks", "settings": {"auth": "noauth", "udp": False}}],
            "outbounds": [outbound],
        }
        path = Path(directory) / "config.json"
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            json.dump(config, stream)
        completed = False
        try:
            response = subprocess.run([
                "docker", "run", "--rm", "--pull=never", "--platform=linux/arm64", "--name", container,
                "--mount", "type=bind,source=" + str(Path(directory).resolve()) + ",target=/probe,readonly",
                "--entrypoint", "/usr/bin/python3", image, "-c", CONTAINER_PROBE,
            ], capture_output=True, text=True, timeout=100)
            completed = True
            if response.returncode:
                return {"up": False, "stage": "container_failed"}
            data = json.loads(response.stdout)
            # Whitelist fields before producing a public report.
            result = {key: data.get(key) for key in ("up", "stage", "https_status", "egress_ip", "observed_country", "curl_exit_code", "curl_failure", "xray_failures", "health_attempts", "initial_failure")}
            if result.get("egress_ip") and not ipaddress.ip_address(result["egress_ip"]).is_global:
                raise ValueError()
            return result
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return {"up": False, "stage": "container_unavailable_or_timeout"}
        finally:
            if not completed:
                # Killing the docker CLI alone does not stop its container.
                try:
                    subprocess.run(["docker", "rm", "--force", container], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
                except (OSError, subprocess.TimeoutExpired):
                    pass


def run_check(api, credentials, countries=("NL", "DE"), probe=tunnel_probe):
    if (not isinstance(credentials, dict) or set(credentials) != {"email", "password"}
            or not all(isinstance(credentials.get(key), str) and credentials[key] for key in ("email", "password"))):
        raise CheckError("JSON stdin must contain only email and password")
    report = {"checked_at": datetime.now(timezone.utc).isoformat(), "kind": "router_api_and_real_xray_tunnel",
              "authentication_ok": False, "pairing_ok": False, "countries": [], "cleanup": {"revoked": False}, "passed": False}
    user_token = device_token = device_id = None
    try:
        login = api.call("/auth/login-email", "POST", credentials)
        user_token = login.get("token")
        if not isinstance(user_token, str) or not user_token:
            raise CheckError("Login did not return a user token")
        report["authentication_ok"] = True
        clients = api.call("/router/v1/account/clients", token=user_token).get("clients", [])
        devices = api.call("/router/v1/account/devices", token=user_token).get("devices", [])
        bound = {device["xray_client_id"] for device in devices if device.get("status") in ("active", "pending")}
        slot = next((client for client in clients if client.get("access_type") == "operator_test" and client["id"] not in bound), None)
        if not slot:
            raise CheckError("No free, eligible operator test grant is available")
        authorization = api.call("/router/v1/pair/start", "POST", {"name": "Temporary operator live check", "model": "Xiaomi AX3000T RD23", "firmware_version": "operator-check"})
        approved = api.call("/router/v1/pair/approve", "POST", {"user_code": authorization["user_code"], "xray_client_id": slot["id"]}, token=user_token)
        device_id = approved["device_id"]
        token_result = api.call("/router/v1/pair/token", "POST", {"device_code": authorization["device_code"]})
        if token_result.get("status") != "approved" or not token_result.get("access_token"):
            raise CheckError("Device token exchange was not approved")
        device_token = token_result["access_token"]
        report["pairing_ok"] = True
        try:
            api.call("/router/v1/pair/token", "POST", {"device_code": authorization["device_code"]})
            raise CheckError("A consumed one-time device code was accepted twice")
        except ApiError as error:
            report["device_code_replay_status"] = error.status
            if error.status != 409:
                raise CheckError("Consumed device code did not return HTTP 409") from None
        state = api.call("/router/v1/state", token=device_token)
        subscription = state.get("subscription", {})
        if subscription.get("status") != "active" or subscription.get("plan_code") != "max_test":
            raise CheckError("Expected explicit active operator test access")
        report["subscription"] = {key: subscription.get(key) for key in ("label", "plan_code", "expires_at")}
        available = {country["code"] for country in state.get("countries", [])}
        report["skipped_countries"] = sorted(set(countries) - available)
        selected = [country for country in countries if country in available]
        if not selected:
            raise CheckError("None of the requested countries is available")
        for country in selected:
            config = api.call("/router/v1/config?country=" + country, token=device_token)
            if config.get("country") != country:
                raise CheckError("API returned a different country")
            result = probe(config["outbound"])
            report["countries"].append({"country": country, **result,
                                        "country_match": result.get("observed_country") == country,
                                        "transport": config["outbound"].get("streamSettings", {}).get("network")})
        report["passed"] = all(result.get("up") and result.get("country_match") for result in report["countries"])
    except CheckError as error:
        report["error"] = str(error)
    except Exception:
        report["error"] = "Live check failed; private response details were suppressed"
    finally:
        if device_id and user_token:
            try:
                if device_token:
                    try:
                        api.call("/router/v1/device", "DELETE", token=device_token)
                        method = "device_bearer"
                    except CheckError:
                        api.call("/router/v1/account/devices/" + device_id, "DELETE", token=user_token)
                        method = "account_bearer_fallback"
                else:
                    api.call("/router/v1/account/devices/" + device_id, "DELETE", token=user_token)
                    method = "account_bearer"
                report["cleanup"] = {"revoked": True, "method": method}
                if device_token:
                    try:
                        api.call("/router/v1/state", token=device_token)
                        report["cleanup"]["revoked_token_rejected"] = False
                    except ApiError as error:
                        report["cleanup"]["revoked_token_rejected"] = error.status == 401
                        report["cleanup"]["revoked_token_status"] = error.status
                    if report["cleanup"].get("revoked_token_rejected") is not True:
                        report["passed"] = False
            except Exception:
                report["cleanup"] = {"revoked": False, "error": "Synthetic device revocation needs operator retry"}
                report["passed"] = False
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", default="https://vpntea.store")
    parser.add_argument("--countries", default="NL,DE")
    parser.add_argument("--docker-image", default=IMAGE)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        raw = sys.stdin.buffer.read(16385)
        if len(raw) > 16384:
            raise CheckError("Credential input is too large")
        credentials = json.loads(raw)
        countries = tuple(value.strip().upper() for value in args.countries.split(","))
        if not countries or any(len(value) != 2 or not value.isascii() or not value.isalpha() for value in countries):
            raise CheckError("Countries must be comma-separated ISO country codes")
        report = run_check(API(args.site), credentials, countries, lambda outbound: tunnel_probe(outbound, args.docker_image))
    except Exception as error:
        report = {"passed": False, "error": str(error) if isinstance(error, CheckError) else "Invalid input or unavailable test environment"}
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            stream.write(encoded)
    sys.stdout.write(encoded)
    raise SystemExit(0 if report.get("passed") else 1)


if __name__ == "__main__":
    main()
