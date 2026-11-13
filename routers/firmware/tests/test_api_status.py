"""Keep an unavailable WAN query distinct from a confirmed disconnected WAN."""
from contextlib import ExitStack
import importlib
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "package/files/usr/lib/teavpn"))
api = importlib.import_module("api")
core = importlib.import_module("core")
devices = importlib.import_module("devices")


class RouterStatusTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(api, "wireless_config", return_value={}))
        self.stack.enter_context(patch.object(core, "lan_device", return_value="br-lan"))
        self.stack.enter_context(patch.object(core, "defaults", return_value={"model": "RD23", "version": "test"}))
        self.stack.enter_context(patch.object(api, "command", return_value=SimpleNamespace(stdout="[]")))
        self.stack.enter_context(patch.object(api.Path, "read_text", return_value=""))
        self.traffic = self.stack.enter_context(patch.object(api, "wan_traffic", return_value={"available": False}))
        self.inventory = self.stack.enter_context(patch.object(devices, "collect_inventory", return_value=[]))

    def test_status_delegates_inventory_with_wifi_roles_and_current_client(self):
        wifi = {"Vpn5g": ("vpn_ap", {"ssid": "teavpn_5", "key": "Private-Fixture-Key"})}
        rows = [{"mac": "02:11:22:33:44:55", "name": "Мой Mac", "ip": "192.168.33.122",
                 "isCurrent": True, "allowedWifi": ["Vpn5g"], "internetBlocked": False}]
        self.inventory.return_value = rows
        with (patch.object(api, "wireless_config", return_value=wifi), patch.object(api, "ubus", return_value={"up": False}),
              patch.object(api, "authenticated", return_value=True)):
            response, session = api.handle({"HTTP_HOST": "192.168.33.1", "REMOTE_ADDR": "192.168.33.122",
                                            "REQUEST_METHOD": "GET", "PATH_INFO": "/status"}, {})
        self.inventory.assert_called_once_with(wifi, current_ip="192.168.33.122")
        self.assertEqual(response["devices"], rows)
        self.assertNotIn("Private-Fixture-Key", str(response))
        self.assertIsNone(session)

    def test_empty_inventory_still_reports_wan_state(self):
        with patch.object(api, "ubus", return_value={"up": False}):
            state = api.router_status()
        self.assertEqual(state["devices"], [])
        self.inventory.assert_called_once_with({}, current_ip=None)
        self.assertTrue(state["router"]["wanKnown"])

    def test_missing_malformed_or_timed_out_status_is_unknown_instead_of_false_cable_warning(self):
        for wan in ({}, [], {"up": 1}, {"up": None}, core.Error("Unavailable", 503)):
            with self.subTest(wan=wan), patch.object(api, "ubus", **({"side_effect": wan} if isinstance(wan, core.Error) else {"return_value": wan})):
                router = api.router_status()["router"]
                self.assertFalse(router["wanKnown"])
                self.assertFalse(router["wanConnected"])
                self.assertFalse(router["online"])
                self.assertEqual(router["wanError"], "Не удалось прочитать состояние WAN. Обновите страницу.")
                self.assertNotIn("кабель", router["wanError"].lower())

    def test_confirmed_down_is_known_and_keeps_the_provider_warning(self):
        with patch.object(api, "ubus", return_value={"up": False, "proto": "pppoe"}):
            router = api.router_status()["router"]
        self.assertTrue(router["wanKnown"])
        self.assertFalse(router["wanConnected"])
        self.assertIn("Проверьте кабель", router["wanError"])

    def test_pppoe_ipv4_and_default_route_are_reported_without_claiming_active_internet_probe(self):
        wan = {"up": True, "proto": "pppoe", "l3_device": "pppoe-wan", "ipv4-address": [{"address": "192.0.2.5"}],
               "route": [{"target": "0.0.0.0", "mask": 0, "nexthop": "192.0.2.1"}], "dns-server": ["192.0.2.2"]}
        with patch.object(api, "ubus", return_value=wan):
            router = api.router_status()["router"]
        self.assertTrue(router["wanKnown"])
        self.assertTrue(router["wanConnected"])
        self.assertTrue(router["online"])
        self.assertFalse(router["internetVerified"])
        self.assertEqual(router["wanIp"], "192.0.2.5")
        self.assertIsNone(router["wanError"])
        self.traffic.assert_called_once_with(wan)
        self.assertEqual(router["traffic"], {"available": False})

    def test_address_without_default_route_preserves_routing_error(self):
        with patch.object(api, "ubus", return_value={"up": True, "ipv4-address": [{"address": "192.0.2.5"}]}):
            router = api.router_status()["router"]
        self.assertTrue(router["wanKnown"])
        self.assertTrue(router["wanConnected"])
        self.assertFalse(router["online"])
        self.assertEqual(router["wanError"], "Нет маршрута к провайдеру")


if __name__ == "__main__":
    unittest.main()
