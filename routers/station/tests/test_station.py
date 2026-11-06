import contextlib
from datetime import datetime, timedelta, timezone
import http.server
import io
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from teavpn_station import StationError
from teavpn_station import network, private, readiness
from teavpn_station.agent import Agent, validate_job, identity
from teavpn_station.client import FleetClient


def config():
    return {"version": 1, "platform": "macos", "name": "Bench 1", "fleet_origin": "https://fleet.example",
            "agent_token": "test-station-private-token-value", "targets": {"router-one": {
                "ip": "192.168.31.1", "interface": "en7", "transport": "ethernet", "isolation_id": "bench-one"}}}


def job(action="inspect"):
    return {"id": "job-one", "router_id": "router-one", "action": action, "parameters": {},
            "lease_token": "test-private-lease-token-value", "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()}


class LocalTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name).resolve()
        self.addCleanup(self.temp.cleanup)

    def test_tokens_are_private_and_symlinks_cannot_replace_state(self):
        path = self.home / "private" / "config.json"
        private.write_json(path, config())
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        path.unlink()
        target = self.home / "outside"
        target.write_text("do not change")
        path.symlink_to(target)
        with self.assertRaises(StationError):
            private.write_json(path, {"token": "secret"})
        self.assertEqual(target.read_text(), "do not change")

    def test_public_loopback_linklocal_and_shell_targets_are_rejected(self):
        for value in ("8.8.8.8", "127.0.0.1", "169.254.1.2", "::1", "192.168.31.1; reboot", "192.168.31.1/path"):
            with self.subTest(value=value), self.assertRaises(StationError):
                network.private_ip(value)

    def test_direct_route_requires_selected_physical_interface_and_subnet(self):
        good = dict(target="192.168.31.1", interface="en7", addresses=["192.168.31.2/24"], route_interface="en7", gateway=False, hardware=True, active=True)
        self.assertTrue(network.evaluate(**good)["verified"])
        for change in ({"route_interface": "utun4"}, {"gateway": True}, {"hardware": False}, {"active": False}, {"ambiguous": True}, {"addresses": ["192.168.1.2/24"]}):
            with self.subTest(change=change), self.assertRaises(StationError):
                network.evaluate(**{**good, **change})

    def test_windows_more_specific_vpn_route_wins_and_blocks(self):
        data = {"routes": [{"DestinationPrefix": "192.168.31.0/24", "RouteMetric": 10, "InterfaceMetric": None,
                            "InterfaceAlias": "Ethernet", "NextHop": "0.0.0.0"}],
                "addresses": [{"InterfaceAlias": "Ethernet", "IPAddress": "192.168.31.2", "PrefixLength": 24}],
                "adapters": [{"Name": "Ethernet", "HardwareInterface": True, "Virtual": False, "Status": "Up", "InterfaceDescription": "USB Ethernet"}]}
        self.assertTrue(network.evaluate_windows("192.168.31.1", "Ethernet", data)["verified"])
        data["routes"].append({"DestinationPrefix": "192.168.31.1/32", "RouteMetric": 100, "InterfaceAlias": "VPN", "NextHop": "0.0.0.0"})
        with self.assertRaises(StationError):
            network.evaluate_windows("192.168.31.1", "Ethernet", data)

    def test_same_factory_ip_needs_distinct_interfaces_and_isolation_ids(self):
        value = config()
        value["targets"]["router-two"] = {**value["targets"]["router-one"], "isolation_id": "bench-two"}
        with self.assertRaises(StationError):
            readiness.local_targets(value)
        value["targets"]["router-two"]["interface"] = "en8"
        self.assertEqual(len(readiness.local_targets(value)), 2)

    def test_localized_windows_adapter_names_survive_json_and_route_validation(self):
        alias = 'Беспроводная сеть'
        facts = {'routes':[{'DestinationPrefix':'192.168.31.0/24','RouteMetric':10,'InterfaceAlias':alias,'NextHop':'0.0.0.0'}],
                 'addresses':[{'InterfaceAlias':alias,'IPAddress':'192.168.31.2','PrefixLength':24}],
                 'adapters':[{'Name':alias,'HardwareInterface':True,'Virtual':False,'Status':'Up','InterfaceDescription':'Intel Wi-Fi'}]}
        with patch.object(network, 'run', return_value=json.dumps(facts, ensure_ascii=False)):
            result = network.windows('192.168.31.1', alias)
        self.assertEqual(result['interface'], alias)

    def test_job_cannot_execute_commands_or_supply_paths_or_addresses(self):
        for change in ({"action": "exec"}, {"action": "flash"}, {"parameters": {"command": "reboot"}},
                       {"parameters": {"ip": "10.0.0.1"}}, {"parameters": {"path": "/etc/shadow"}}, {"id": "../escape"}):
            with self.subTest(change=change), self.assertRaises(StationError):
                validate_job({**job(), **change})

    def test_inspect_has_no_out_of_scope_router_requests(self):
        agent = Agent(self.home, config(), client=object())
        with patch.object(readiness.network, "audit") as audit:
            result = agent.execute({**job(), "router_id": "other-router"})
        audit.assert_not_called()
        self.assertEqual(result["result"]["error_code"], "ROUTER_NOT_IN_LOCAL_SCOPE")

    def test_inspect_and_prepare_are_real_readiness_but_never_claim_flash(self):
        agent = Agent(self.home, config(), client=object())
        route = {"verified": True, "interface": "en7", "source_ip": "192.168.31.2", "target": "192.168.31.1"}
        detected = {"model": "RD23", "firmware_version": "1.0.90", "station_state": "factory_identified"}
        with patch.object(readiness.network, "audit", return_value=route), patch.object(readiness, "factory_identity", return_value=detected):
            result = agent.execute(job("prepare"))
        self.assertEqual(result["status"], "succeeded")
        public = result["result"]
        self.assertTrue(public["local_route_verified"])
        self.assertFalse(public["prepared"])
        self.assertFalse(public["backup_verified"])
        self.assertTrue(public["manual_required"])
        manifest = private.read_json(self.home / "devices/router-one/installer-adapter.json")
        self.assertFalse(manifest["generic_driver_verified"])
        self.assertFalse(manifest["flash_authorized"])
        serialized = json.dumps(public)
        for secret in ("192.168.31", "test-station-private", str(self.home), "identity_file", "password"):
            self.assertNotIn(secret, serialized)

    def test_reporting_retry_reuses_receipt_without_executing_again(self):
        agent = Agent(self.home, config(), client=object())
        value = {"prepared": False, "manual_required": True, "error_code": "MANUAL_FACTORY_HANDOFF"}
        with patch.object(readiness, "inspect", return_value=value) as inspect:
            first = agent.execute(job())
            second = agent.execute({**job(), "lease_token": "renewed-private-lease-token"})
        self.assertEqual(inspect.call_count, 1)
        self.assertEqual(first["result"], second["result"])
        self.assertEqual(second["lease_token"], "renewed-private-lease-token")

    def test_unknown_previous_outcome_is_not_automatically_repeated(self):
        agent = Agent(self.home, config(), client=object())
        private.write_json(self.home / "jobs/job-one.json", {"state": "running", "router_id": "router-one", "action": "inspect"})
        with patch.object(readiness, "inspect") as inspect, self.assertRaises(StationError):
            agent.execute(job())
        inspect.assert_not_called()

    def test_identity_mismatch_and_route_change_block_preparation(self):
        route = {"verified": True, "interface": "en7", "source_ip": "192.168.31.2", "target": "192.168.31.1"}
        detected = {"model": "RD23", "firmware_version": "1.0.90", "station_state": "factory_identified"}
        with patch.object(readiness.network, "audit", return_value=route), patch.object(readiness, "factory_identity", return_value=detected):
            with self.assertRaises(StationError):
                readiness.inspect(self.home, config(), "router-one", {"serial": "expected-unit-serial"}, prepare=True)
        with patch.object(readiness.network, "audit", side_effect=[route, {**route, "interface": "en8"}]), patch.object(readiness, "factory_identity", return_value=detected):
            with self.assertRaises(StationError):
                readiness.inspect(self.home, config(), "router-one", prepare=True)

    def test_ui_canonical_rd23_model_is_matched_without_relaxing_hardware_identity(self):
        readiness.compatible({'model':'RD23'}, {'model':'xiaomi-rd23'})
        readiness.compatible({'model':'RD23'}, {'model':'Xiaomi AX3000T RD23'})
        with self.assertRaises(StationError):
            readiness.compatible({'model':'RD03v2'}, {'model':'xiaomi-rd23'})

    def test_setup_view_never_embeds_tokens_or_local_credentials(self):
        value = config()
        value["targets"]["router-one"]["password"] = "a-private-local-password"
        view = Agent(self.home, value, client=object()).write_view().read_text()
        for secret in (value["agent_token"], "a-private-local-password", "192.168.31.1"):
            self.assertNotIn(secret, view)
        self.assertIn("Автоматическая первая прошивка не включена", view)
        self.assertNotIn("https://", view)

    def test_enrollment_code_is_not_saved_or_printed(self):
        class FakeClient:
            token = None
            def post(self, path, value):
                self.request = (path, value)
                return {"agent_id": "agent-one", "agent_token": "test-new-private-agent-token"}
        client = FakeClient()
        agent = Agent(self.home, config(), client=client)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            agent.enroll("test-private-enrollment-code")
        self.assertNotIn("test-private-enrollment-code", output.getvalue())
        self.assertNotIn("test-private-enrollment-code", (self.home / "config.json").read_text())
        self.assertEqual(client.request[0], "/agent/enroll")

    def test_full_claim_inspect_report_survives_lost_result_ack_without_reexecution(self):
        class Client:
            def __init__(self): self.claims = 0; self.results = []; self.fail = True
            def post(self, path, body):
                if path.endswith('/claim'):
                    self.claims += 1
                    return {'job': job()}
                if path.endswith('/result'):
                    self.results.append(body)
                    if self.fail:
                        self.fail = False
                        raise StationError('FLEET_CONNECTION_FAILED')
                return {'accepted': True}
        client = Client()
        agent = Agent(self.home, config(), client=client)
        route = {"verified": True, "interface": "en7", "source_ip": "192.168.31.2", "target": "192.168.31.1"}
        detected = {"model": "RD23", "firmware_version": "1.0.90", "station_state": "factory_identified"}
        with patch.object(readiness.network, 'audit', return_value=route), patch.object(readiness, 'factory_identity', return_value=detected) as factory:
            with self.assertRaises(StationError):
                agent.cycle()
            self.assertEqual(agent.cycle(), 'reported')
        self.assertEqual(factory.call_count, 1)
        self.assertEqual(client.claims, 1)
        self.assertEqual(client.results[0], client.results[1])
        self.assertEqual(client.results[0]['status'], 'succeeded')
        self.assertEqual(list((self.home / 'outbox').glob('*.json')), [])

    def test_windows_acl_failure_stops_before_private_json_is_used(self):
        path = self.home / 'config.json'
        private.write_json(path, config())
        with patch.object(private.sys, 'platform', 'win32'), patch.object(private, 'protect', side_effect=StationError('WINDOWS_PRIVATE_ACL_FAILED')):
            with self.assertRaisesRegex(StationError, 'WINDOWS_PRIVATE_ACL_FAILED'):
                private.read_json(path)

    def test_windows_acl_uses_a_fixed_script_and_path_data_without_policy_override(self):
        path = self.home / "private-user-file.json"
        path.write_text('{}')
        with patch.object(private.sys, 'platform', 'win32'), patch.object(private.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as command:
            private.protect(path)
        args = command.call_args.args[0]
        self.assertEqual(args[:4], ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command'])
        self.assertTrue(args[4].startswith("$ErrorActionPreference='Stop';"))
        self.assertNotIn(str(path), args[4])
        self.assertNotIn('-ExecutionPolicy', args)
        self.assertEqual(command.call_args.kwargs['env']['TEAVPN_STATION_PRIVATE_PATH'], str(path))

    def test_station_name_uses_the_same_96_character_contract_as_the_fleet_wizard(self):
        self.assertEqual(identity({**config(), 'name':'x'*96})['name'], 'x'*96)
        with self.assertRaises(StationError):
            identity({**config(), 'name':'x'*97})

    def test_expired_result_lease_discards_delivery_only_and_preserves_cached_execution(self):
        class Client:
            def post(self, path, body):
                if path.endswith('/result'):
                    raise StationError('FLEET_HTTP_FAILED', http_status=409)
                return {'accepted':True}
        agent = Agent(self.home, config(), client=Client())
        outcome = {'status':'succeeded','result':{'prepared':False,'manual_required':True}}
        journal = self.home / 'jobs/job-one.json'
        private.write_json(journal, {'state':'finished','router_id':'router-one','action':'inspect','outcome':outcome})
        delivery = self.home / 'outbox/job-one.json'
        private.write_json(delivery, {'outcome':{**outcome,'lease_token':job()['lease_token']}})
        self.assertEqual(agent.cycle(), 'expired_result_lease')
        self.assertFalse(delivery.exists())
        self.assertEqual(private.read_json(journal)['state'], 'finished')
        with patch.object(readiness, 'inspect') as inspect:
            retry = agent.execute({**job(), 'lease_token':'new-private-lease-token-value'})
        inspect.assert_not_called()
        self.assertEqual(retry['result'], outcome['result'])


@unittest.skipUnless(shutil.which("openssl"), "openssl is needed only for real TLS integration tests")
class TlsIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        root = Path(cls.temp.name)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(root / "server.key"),
                        "-out", str(root / "server.crt"), "-days", "1", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost"],
                       capture_output=True, check=True)
        cls.cert = root / "server.crt"
        cls.requests = []
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                cls.requests.append({"path": self.path, "authorization": self.headers.get("Authorization"),
                                     "body": json.loads(self.rfile.read(int(self.headers["Content-Length"])))})
                if cls.response_status != 200:
                    self.send_response(cls.response_status)
                    self.end_headers()
                    self.wfile.write(b'private-untrusted-error-body')
                elif cls.redirect:
                    self.send_response(302)
                    self.send_header("Location", "https://outside.invalid/steal")
                    self.end_headers()
                else:
                    data = b'{"job":null}'
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
            def log_message(self, *_):
                pass
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(root / "server.crt", root / "server.key")
        cls.server.socket = ctx.wrap_socket(cls.server.socket, server_side=True)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.origin = "https://localhost:" + str(cls.server.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.temp.cleanup()

    def setUp(self):
        self.__class__.requests.clear()
        self.__class__.redirect = False
        self.__class__.response_status = 200

    def client(self):
        return FleetClient(self.origin, "private-test-token", context=ssl.create_default_context(cafile=str(self.cert)))

    def test_verified_https_posts_to_fixed_endpoint(self):
        self.assertEqual(self.client().post("/agent/jobs/claim", {}), {"job": None})
        self.assertEqual(self.requests[0]["authorization"], "Bearer private-test-token")

    def test_redirect_cannot_forward_agent_token(self):
        self.__class__.redirect = True
        with self.assertRaisesRegex(StationError, "FLEET_REDIRECT_REJECTED"):
            self.client().post("/agent/jobs/claim", {})
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.requests[0]["path"], "/api/router/fleet/v1/agent/jobs/claim")

    def test_untrusted_cert_and_disabled_tls_verification_rejected(self):
        with self.assertRaises(StationError):
            FleetClient(self.origin).post("/agent/jobs/claim", {})
        self.assertEqual(self.requests, [])
        with self.assertRaises(StationError):
            FleetClient(self.origin, context=ssl._create_unverified_context())

    def test_plain_http_and_arbitrary_endpoint_are_rejected(self):
        with self.assertRaises(StationError):
            FleetClient("http://localhost")
        with self.assertRaises(StationError):
            self.client().post("/agent/execute", {"command": "reboot"})

    def test_http_status_survives_but_private_remote_error_body_never_does(self):
        self.__class__.response_status = 409
        with self.assertRaises(StationError) as failure:
            self.client().post('/agent/jobs/claim', {})
        self.assertEqual(failure.exception.http_status, 409)
        self.assertEqual(str(failure.exception), 'FLEET_HTTP_FAILED')


if __name__ == "__main__":
    unittest.main()
