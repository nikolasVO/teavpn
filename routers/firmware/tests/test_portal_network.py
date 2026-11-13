"""Host-only subscription portal regressions; no router or DNS access."""
import contextlib
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


LIB = Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"
sys.path.insert(0, str(LIB))
core = importlib.import_module("core")
engine = importlib.import_module("engine")
portal = importlib.import_module("portal")
devices = importlib.import_module("devices")


class PortalFixture(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        directory = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.config = directory / "etc"
        self.run = directory / "run"
        self.now = 1_800_000_000
        self.stack.enter_context(patch.multiple(core, CONFIG=self.config, RUN=self.run))
        self.stack.enter_context(patch.multiple(engine, CONFIG=self.config, RUN=self.run))
        self.clock = self.stack.enter_context(patch.object(portal.time, "time", return_value=self.now))
        self.resolver = self.stack.enter_context(patch.object(
            portal.socket, "getaddrinfo", side_effect=AssertionError("Unexpected DNS lookup")))
        self.command = self.stack.enter_context(patch.object(
            engine, "command", side_effect=AssertionError("Unexpected router command")))
        self.stack.enter_context(patch.object(
            core, "command", side_effect=AssertionError("Unexpected system command")))
        self.stack.enter_context(patch.object(
            core, "cloud", side_effect=AssertionError("Unexpected cloud request")))
        self.stack.enter_context(patch.object(
            engine, "cloud", side_effect=AssertionError("Unexpected cloud request")))

    def iso(self, seconds):
        return datetime.fromtimestamp(self.now + seconds, timezone.utc).isoformat()

    def cached_host(self, addresses=None, sampled=-10, expires=500):
        return {"addresses": addresses if addresses is not None else ["31.130.128.100"],
                "sampledAt": self.now + sampled, "expiresAt": self.now + expires}

    def cache(self, hosts):
        value = {"version": 1, "hosts": hosts}
        core.write_json(self.run / "portal-dns.json", value)
        return value


class PortalIntentTests(PortalFixture):
    def test_entitlement_matrix_distinguishes_subscription_from_technical_outage(self):
        future = self.iso(300)
        expired = self.iso(-1)
        valid_lease = {"country": "NL", "valid_until": future}
        active = {"status": "active", "expires_at": self.iso(3600)}
        cases = [
            ("unpaired", {}, {}, {}, True, {}),
            ("unpaired cached lease", {}, {"subscription": active}, valid_lease, True, {}),
            ("pairing code only", {"device_code": "example-code"}, {}, {}, True, {}),
            ("paid no tunnel", {"access_token": "example-token"}, {"subscription": active}, {}, False, {}),
            ("paid expired config lease", {"access_token": "example-token"}, {"subscription": active},
             {"country": "NL", "valid_until": expired}, False, {}),
            ("lifetime technical outage", {"access_token": "example-token"},
             {"subscription": {"status": "active", "expires_at": None}}, {}, False, {}),
            ("expired subscription overrides lease", {"access_token": "example-token"},
             {"subscription": {"status": "active", "expires_at": expired}}, valid_lease, True, {}),
            ("unpaid overrides lease", {"access_token": "example-token"},
             {"subscription": {"status": "unpaid"}}, valid_lease, True, {}),
            ("revoked overrides paid cache", {"access_token": "example-token"},
             {"subscription": active, "access_rejected": "revoked"}, valid_lease, True, {}),
            ("denied overrides paid cache", {"access_token": "example-token"},
             {"subscription": active, "access_rejected": "denied"}, valid_lease, True, {}),
            ("unknown with signed lease", {"access_token": "example-token"}, {}, valid_lease, False, {}),
            ("unknown without lease", {"access_token": "example-token"}, {}, {}, True, {}),
            ("unknown wrong country", {"access_token": "example-token"}, {},
             {"country": "DE", "valid_until": future}, True, {}),
            ("unknown expired lease", {"access_token": "example-token"}, {},
             {"country": "NL", "valid_until": expired}, True, {}),
            ("unknown unbounded lease", {"access_token": "example-token"}, {},
             {"country": "NL", "valid_until": self.iso(961)}, True, {}),
            ("explicit direct mode", {}, {}, {}, False,
             {"enabled": False, "allow_vpn_direct": True}),
            ("ordinary disabled VPN remains protected", {}, {}, {}, True,
             {"enabled": False, "allow_vpn_direct": False}),
            ("paid user intentionally stopped VPN", {"access_token": "example-token"},
             {"subscription": active}, {}, False, {"enabled": False}),
        ]
        for name, device, cloud, lease, expected, changes in cases:
            with self.subTest(name=name):
                core.write_json(self.config / "device.json", device)
                core.write_json(self.run / "cloud.json", cloud)
                config = {"enabled": True, "country": "NL", "allow_vpn_direct": False, **changes}
                self.assertEqual(portal.intent(config, lease), {"enabled": expected})
        self.resolver.assert_not_called()
        self.command.assert_not_called()

    def test_default_intent_reads_only_isolated_settings_and_lease(self):
        core.write_json(self.config / "settings.json", {"enabled": True, "country": "NL"})
        core.write_json(self.config / "device.json", {"access_token": "example-token"})
        core.write_json(self.run / "lease.json", {"country": "NL", "valid_until": self.iso(300)})
        self.assertEqual(portal.intent(), {"enabled": False})


class PortalGardenTests(PortalFixture):
    def test_only_public_ipv4_addresses_are_accepted(self):
        self.assertEqual(portal.public_ipv4("31.130.128.100"), "31.130.128.100")
        for value in ("127.0.0.1", "10.1.2.3", "172.16.1.2", "192.168.33.1", "169.254.1.1",
                      "100.64.0.1", "0.0.0.0", "224.0.0.1", "255.255.255.255", "::1",
                      "2606:4700:4700::1111", "31.130.128.100\nflush ruleset", "https://teavpn.cc", None):
            with self.subTest(value=value):
                self.assertIsNone(portal.public_ipv4(value))

    def test_client_supplied_hostnames_and_private_dns_answers_cannot_expand_garden(self):
        self.cache({
            "teavpn.cc": self.cached_host(["31.130.128.100", "127.0.0.1", "192.168.32.1"]),
            "business.oxypay.kz": self.cached_host(["144.31.24.91", "31.130.128.100"]),
            "attacker.example": self.cached_host(["8.8.8.8"]),
            "teavpn.cc.attacker.example": self.cached_host(["1.1.1.1"]),
        })
        self.assertEqual(portal.garden_ipv4(), ["144.31.24.91", "31.130.128.100"])
        self.resolver.assert_not_called()

    def test_expired_answers_are_unusable_without_deleting_the_cache(self):
        cached = self.cache({
            "teavpn.cc": self.cached_host(expires=0),
            "business.oxypay.kz": self.cached_host(["144.31.24.91"], expires=-1),
        })
        self.assertEqual(portal.garden_ipv4(), [])
        self.assertEqual(portal.garden_timeout(), 0)
        self.assertEqual(core.read_json(self.run / "portal-dns.json"), cached)

    def test_firewall_reload_cannot_extend_dns_lifetime(self):
        cached = self.cache({
            "teavpn.cc": self.cached_host(expires=250),
            "business.oxypay.kz": self.cached_host(["144.31.24.91"], expires=600),
        })
        self.assertEqual(portal.garden_timeout(), 250)
        self.clock.return_value = self.now + 90
        self.assertEqual(portal.garden_timeout(), 160)
        self.assertEqual(core.read_json(self.run / "portal-dns.json"), cached)
        self.resolver.assert_not_called()

    def test_future_cache_deadline_cannot_create_unbounded_garden_access(self):
        self.cache({"teavpn.cc": self.cached_host(expires=portal.DNS_TTL + 1)})
        self.assertEqual(portal.garden_timeout(), 0)
        self.assertEqual(portal.garden_ipv4(), [])

    def test_refresh_queries_only_fixed_hosts_and_bounds_stored_addresses(self):
        addresses = [f"8.8.8.{number}" for number in range(1, 41)]
        records = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))
                   for address in addresses + ["127.0.0.1", "192.168.32.1", "8.8.8.1"]]
        self.cache({"attacker.example": self.cached_host(["1.1.1.1"])})
        self.resolver.side_effect = None
        self.resolver.return_value = records
        self.assertTrue(portal.refresh_garden())
        self.assertEqual([call.args for call in self.resolver.call_args_list], [
            (host, 443, socket.AF_INET, socket.SOCK_STREAM) for host in portal.HOSTS])
        cache = core.read_json(self.run / "portal-dns.json")
        self.assertEqual(set(cache["hosts"]), set(portal.HOSTS))
        for entry in cache["hosts"].values():
            self.assertEqual(len(entry["addresses"]), portal.MAX_ADDRESSES)
            self.assertEqual(entry["sampledAt"], self.now)
            self.assertEqual(entry["expiresAt"], self.now + portal.DNS_TTL)
            self.assertTrue(all(portal.public_ipv4(address) for address in entry["addresses"]))

    def test_fresh_cache_avoids_dns_and_any_write(self):
        self.cache({host: self.cached_host(sampled=-portal.DNS_REFRESH + 1) for host in portal.HOSTS})
        with patch.object(core, "write_json") as write:
            self.assertFalse(portal.refresh_garden())
        self.resolver.assert_not_called()
        write.assert_not_called()

    def test_resolver_failure_preserves_previous_deadline_and_data(self):
        cached = self.cache({host: self.cached_host(sampled=-400, expires=200) for host in portal.HOSTS})
        self.resolver.side_effect = socket.gaierror("example failure")
        with patch.object(core, "write_json") as write:
            self.assertFalse(portal.refresh_garden())
        self.assertEqual(core.read_json(self.run / "portal-dns.json"), cached)
        self.assertEqual(portal.garden_timeout(), 200)
        write.assert_not_called()

    def test_private_only_dns_response_does_not_replace_last_public_answer(self):
        cached = self.cache({host: self.cached_host(sampled=-400) for host in portal.HOSTS})
        self.resolver.side_effect = None
        self.resolver.return_value = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.32.1", 443))]
        self.assertFalse(portal.refresh_garden())
        self.assertEqual(core.read_json(self.run / "portal-dns.json"), cached)

    def test_successful_host_refresh_preserves_other_host_on_failure(self):
        previous = self.cached_host(["144.31.24.91"], sampled=-400, expires=100)
        self.cache({"business.oxypay.kz": previous})

        def resolve(host, *args):
            if host == "business.oxypay.kz":
                raise socket.gaierror("example failure")
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("31.130.128.100", 443))]

        self.resolver.side_effect = resolve
        self.assertTrue(portal.refresh_garden())
        cached = core.read_json(self.run / "portal-dns.json")["hosts"]
        self.assertEqual(cached["business.oxypay.kz"], previous)
        self.assertEqual(cached["teavpn.cc"]["expiresAt"], self.now + portal.DNS_TTL)
        self.assertEqual(portal.garden_timeout(), 100)

    def test_missing_corrupt_or_wrong_version_cache_fails_closed(self):
        self.assertEqual(portal.garden_ipv4(), [])
        self.assertEqual(portal.garden_timeout(), 0)
        for raw in ("{invalid", json.dumps({"version": 2, "hosts": {}}), "[]", "null"):
            with self.subTest(raw=raw):
                self.run.mkdir(parents=True, exist_ok=True)
                (self.run / "portal-dns.json").write_text(raw)
                self.assertEqual(portal.garden_ipv4(), [])
                self.assertEqual(portal.garden_timeout(), 0)


class PortalFirewallTests(PortalFixture):
    def rules(self, **kwargs):
        return engine.nft_rules("br-teavpn", intercept=False,
                                portal={"enabled": True, "supported": True}, **kwargs)

    def chain(self, rules, name):
        return rules.split(" chain " + name + " {", 1)[1].split("\n }", 1)[0]

    def test_portal_redirects_http_and_dns_without_intercepting_https(self):
        rules = self.rules()
        nat = self.chain(rules, "portal_nat")
        redirects = [line for line in nat.splitlines() if "redirect" in line]
        self.assertEqual(len(redirects), 3)
        self.assertIn('iifname "br-teavpn" meta nfproto ipv4 udp dport 53 redirect to :53', nat)
        self.assertIn('iifname "br-teavpn" meta nfproto ipv4 tcp dport 53 redirect to :53', nat)
        self.assertIn('iifname "br-teavpn" meta nfproto ipv4 tcp dport 80 redirect to :2080', nat)
        self.assertTrue(all(re.search(r"dport (53|80) redirect", line) for line in redirects))
        self.assertNotIn("tproxy", rules)
        self.assertNotIn("br-lan", rules)

    def test_portal_nat_precedes_capture_and_preserves_local_admin_http(self):
        rules = self.rules()
        nat = self.chain(rules, "portal_nat")
        capture = self.chain(rules, "capture")
        # Linux's inet NAT registration uses NF_IP_PRI_NAT_DST (-100), even
        # when an nft NAT chain advertises an earlier lookup priority. Device
        # blocking must precede that hook, and capture must follow it so DNAT
        # does not act on a packet with an already assigned TPROXY socket.
        nat_priority = int(re.search(r"priority (-?\d+)", nat).group(1))
        self.assertLessEqual(nat_priority, -100)
        self.assertGreater(int(re.search(r"priority (-?\d+)", capture).group(1)), -100)
        device_chain = self.chain(devices.nft_rules({}, ["br-teavpn"]), "before_vpn")
        self.assertLess(int(re.search(r"priority (-?\d+)", device_chain).group(1)), -100)
        self.assertLess(nat.index("fib daddr type local return"), nat.index("tcp dport 80 redirect"))
        # DNS must stay local even when a client hardcodes an outside resolver.
        self.assertLess(nat.index("udp dport 53 redirect"), nat.index("fib daddr type local return"))

    def test_only_dnat_dns_is_exempted_before_fail_closed_capture(self):
        capture = self.chain(self.rules(), "capture")
        exemption = "ct status dnat fib daddr type local meta l4proto { tcp, udp } th dport 53 return"
        self.assertIn(exemption, capture)
        self.assertLess(capture.index(exemption), capture.index(
            'iifname "br-teavpn" meta nfproto ipv4 meta l4proto { tcp, udp } th dport 53 drop'))
        self.assertIn("meta nfproto ipv6 meta l4proto { tcp, udp } th dport 53 drop", capture)
        self.assertIn('iifname "br-teavpn" meta nfproto ipv4 meta l4proto { tcp, udp } drop', capture)

    def test_garden_allows_only_expiring_https_destinations_in_both_guards(self):
        rules = self.rules(garden=["31.130.128.100", "144.31.24.91", "31.130.128.100"], garden_seconds=37.5)
        self.assertIn("set portal_web_v4 { type ipv4_addr; flags timeout;", rules)
        self.assertEqual(rules.count("31.130.128.100 timeout 37500ms"), 1)
        self.assertEqual(rules.count("144.31.24.91 timeout 37500ms"), 1)
        allow = 'iifname "br-teavpn" ip daddr @portal_web_v4 tcp dport 443 return'
        for name in ("capture", "guard"):
            chain = self.chain(rules, name)
            self.assertIn(allow, chain)
            self.assertLess(chain.index(allow), chain.rindex("drop"))
        self.assertNotRegex(rules, r"udp dport 443 (return|accept)")
        self.assertNotRegex(rules, r'\n\s+iifname "br-teavpn" tcp dport 443 (return|accept)')
        self.assertIn('iifname "br-teavpn" meta nfproto ipv6 counter drop', rules)
        self.assertIn('oifname "br-teavpn" meta nfproto { ipv4, ipv6 } counter drop', rules)

    def test_empty_garden_still_serves_notice_without_internet_exception(self):
        rules = self.rules(garden=[], garden_seconds=0)
        self.assertIn("tcp dport 80 redirect to :2080", rules)
        self.assertIn("set portal_web_v4 { type ipv4_addr; flags timeout; }", rules)
        self.assertNotIn("elements =", rules)
        self.assertIn('iifname "br-teavpn" counter drop', rules)

    def test_paid_lease_bypasses_portal_nat_and_never_uses_direct_garden(self):
        rules = engine.nft_rules("br-teavpn", intercept=True, lease_seconds=300,
                                 portal={"enabled": False, "supported": True},
                                 garden=["31.130.128.100"], garden_seconds=300)
        nat = self.chain(rules, "portal_nat")
        self.assertLess(nat.index("iifname @live_vpn return"), nat.index("redirect"))
        self.assertIn('"br-teavpn" timeout 300000ms', rules)
        self.assertIn("iifname @live_vpn meta nfproto ipv4 meta l4proto { tcp, udp }", rules)
        self.assertIn("tproxy ip to :12345 accept", rules)
        self.assertNotIn("portal_web_v4", rules)
        self.assertNotIn("31.130.128.100", rules)
        self.assertNotIn("tcp dport 443 return", rules)

    def test_renewed_lease_captures_dns_before_old_conntrack_dnat_can_use_wan(self):
        rules = engine.nft_rules("br-teavpn", intercept=True, lease_seconds=300,
                                 portal={"enabled": False, "supported": True})
        capture = self.chain(rules, "capture")
        live_dns = ("iifname @live_vpn meta nfproto ipv4 meta l4proto { tcp, udp } "
                    "th dport 53 meta mark set 0x5445 tproxy ip to :12345 accept")
        old_dnat = ("ct status dnat fib daddr type local meta l4proto { tcp, udp } "
                    "th dport 53 return")
        self.assertEqual(capture.count(live_dns), 1)
        self.assertLess(capture.index(live_dns), capture.index(old_dnat))
        # After the ifname set times out, that first rule no longer matches;
        # DNATed captive DNS remains available before the expired-lease drop.
        expired_drop = ('iifname "br-teavpn" meta nfproto ipv4 meta l4proto '
                        '{ tcp, udp } th dport 53 drop')
        self.assertLess(capture.index(old_dnat), capture.index(expired_drop))

    def test_subscription_portal_supersedes_an_old_intercepting_lease(self):
        rules = engine.nft_rules("br-teavpn", intercept=True, lease_seconds=300,
                                 portal={"enabled": True, "supported": True})
        self.assertIn("portal_nat", rules)
        self.assertNotIn("live_vpn", rules)
        self.assertNotIn("tproxy", rules)

    def test_unsupported_or_disabled_portal_never_adds_captive_or_garden_rules(self):
        for descriptor in ({"enabled": True, "supported": False},
                           {"enabled": False, "supported": True}, {}):
            with self.subTest(descriptor=descriptor):
                rules = engine.nft_rules("br-teavpn", intercept=False, portal=descriptor,
                                         garden=["31.130.128.100"], garden_seconds=300)
                self.assertNotIn("redirect", rules)
                self.assertNotIn("portal_web_v4", rules)
                self.assertIn('iifname "br-teavpn" counter drop', rules)

    def test_firewall_cannot_activate_portal_on_the_direct_lan_even_if_requested(self):
        self.command.side_effect = lambda args, **kwargs: subprocess.CompletedProcess(
            args, 1 if args == ["nft", "list", "table", "inet", "teavpn"] else 0, "", "")
        with (patch.object(core, "vpn_device", return_value="br-lan"),
              patch.object(core, "lan_device", return_value="br-lan"),
              patch.object(portal, "garden_ipv4") as addresses,
              patch.object(portal, "garden_timeout") as timeout):
            self.assertFalse(engine.firewall(True, intercept=False,
                                             portal={"enabled": True, "supported": True}))
        batches = [call.kwargs["data"] for call in self.command.call_args_list if "data" in call.kwargs]
        self.assertEqual(len(batches), 2)
        self.assertNotIn("redirect", batches[0])
        self.assertNotIn("portal_web_v4", batches[0])
        addresses.assert_not_called()
        timeout.assert_not_called()

    def test_dns_cache_expiring_between_reads_keeps_a_closed_empty_garden(self):
        self.command.side_effect = lambda args, **kwargs: subprocess.CompletedProcess(
            args, 1 if args == ["nft", "list", "table", "inet", "teavpn"] else 0, "", "")
        with (patch.object(core, "vpn_device", return_value="br-teavpn"),
              patch.object(core, "lan_device", return_value="br-lan"),
              patch.object(portal, "garden_ipv4", return_value=["31.130.128.100"]),
              patch.object(portal, "garden_timeout", return_value=0)):
            self.assertFalse(engine.firewall(True, intercept=False, portal={"enabled": True}))
        batches = [call.kwargs["data"] for call in self.command.call_args_list if "data" in call.kwargs]
        self.assertEqual(len(batches), 2)
        self.assertIn("set portal_web_v4 { type ipv4_addr; flags timeout; }", batches[0])
        self.assertNotIn("31.130.128.100", batches[0])

    def test_invalid_garden_addresses_never_become_nft_syntax(self):
        for value in ("127.0.0.1", "192.168.33.1", "10.1.2.3", "224.0.0.1", "::1",
                      "teavpn.cc", "31.130.128.100; flush ruleset", None):
            with self.subTest(value=value), self.assertRaises(core.Error):
                self.rules(garden=[value], garden_seconds=300)
        self.command.assert_not_called()

    def test_invalid_garden_timeout_cannot_disable_expiration(self):
        for seconds in (None, True, False, 0, -1, 900.01, float("inf"), float("nan"), "300"):
            with self.subTest(seconds=seconds), self.assertRaises(core.Error):
                self.rules(garden=["31.130.128.100"], garden_seconds=seconds)
        self.command.assert_not_called()

    def test_submillisecond_garden_still_has_a_finite_kernel_timeout(self):
        rules = self.rules(garden=["31.130.128.100"], garden_seconds=0.0001)
        self.assertIn("31.130.128.100 timeout 1ms", rules)


if __name__ == "__main__":
    unittest.main()
