"""Human installer orchestration in a sandbox: no sockets, SSH, Docker or NAND."""
from contextlib import ExitStack
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from teavpn_station import StationError, private
from teavpn_station import wizard


CREDENTIALS = {"ssid": "Дом TeaVPN", "psk": "Public-Fixture-Wifi-Password",
               "root_password": "Public-Fixture-Panel-Password", "account_password": ""}
EXISTING_PASSWORD = "Public-Fixture-Existing-Account-Password"
ADMIN_PASSWORD = "Public-Fixture-Operator-Password"
TELEGRAM_ID = "314159265"
TELEGRAM_USER = "01234567-89ab-4def-8123-456789abcdef"
TELEGRAM_CLIENT = "11111111-2222-4333-8444-555555555555"
TELEGRAM_DEVICE = "22222222-3333-4444-8555-666666666666"
TELEGRAM_SECRET_SENTINELS = ("Private-Fixture-Access-Token", "Private-Fixture-Refresh-Token",
                             "Private-Fixture-PKCE-Verifier", "Private-Fixture-Device-Code")


class Console:
    def __init__(self, mode="unbound"):
        self.mode = mode
        self.messages = []
        self.questions = []
        self.secrets_requested = []
        self.pauses = []
        self.confirmation = "СОЗДАТЬ"
        self.repeated = iter([CREDENTIALS["psk"], CREDENTIALS["root_password"]])
        self.telegram_id = None
        self.opened = []
        self.binding_method = "telegram"
        self.wifi_mode = "protected"
        self.admin_auth = "telegram"

    def say(self, text):
        self.messages.append(text)

    def ask(self, text, default=""):
        self.questions.append(text)
        if "Email" in text:
            return "owner@example.org"
        if "Новое имя Wi-Fi" in text:
            return CREDENTIALS["ssid"]
        if "Логин администратора" in text:
            return "operator-fixture"
        if "СОЗДАТЬ" in text:
            return self.confirmation
        if "Имя владельца" in text:
            return "Owner Fixture"
        if "Telegram ID" in text:
            return self.telegram_id or default
        return default

    def secret(self, text):
        self.secrets_requested.append(text)
        if "Повторите" in text:
            return next(self.repeated)
        if "Новый пароль Wi-Fi" in text:
            return CREDENTIALS["psk"]
        if "Новый пароль панели" in text:
            return CREDENTIALS["root_password"]
        if "НОВОГО аккаунта" in text:
            return "Public-Fixture-New-Account-Password"
        if "существующего аккаунта" in text:
            return EXISTING_PASSWORD
        if "администратора TeaVPN" in text:
            return ADMIN_PASSWORD
        return "Public-Fixture-Factory-Password"

    def pause(self, text):
        self.pauses.append(text)

    def choose(self, text, choices):
        self.questions.append(text)
        if text == "Аккаунт TeaVPN":
            return self.mode
        if text == "Защита Wi-Fi":
            return self.wifi_mode
        if text.startswith("Как привязать аккаунт Telegram"):
            return self.binding_method
        if text == "Вход администратора TeaVPN":
            return self.admin_auth
        return choices[0][0]

    def open(self, url):
        self.opened.append(url)


class WizardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.home = self.root / "new-router"
        self.console = Console()
        self.order = []
        self.unit = {}
        self.context = {"unit": self.unit, "target": {"ip": "192.168.31.1", "interface": "en0", "transport": "wifi"}}
        self.adapter = SimpleNamespace(
            detect=Mock(side_effect=self.detect),
            ensure_builder=Mock(side_effect=lambda *_: self.order.append("builder")),
            enable_ssh=Mock(side_effect=lambda *_: self.order.append("unlock") or {"root_password": "root"}),
            build_profile=Mock(side_effect=lambda *_: self.order.append("build") or self.context),
            credential_connector=Mock(return_value=object()),
        )
        self.finalizer = Mock(side_effect=lambda plan, *_args, **_kwargs: {"mode": plan.mode, "email": plan.email,
                                  "paired": plan.mode != "unbound", "vpn_enabled": False})
        self.installer = wizard.Installer(self.home, console=self.console, adapter=self.adapter, finalize=self.finalizer)
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        def management(state, *_):
            state["management"] = {"verified": True, "router_id": "fixture-fleet-router", "agent_id": "fixture-agent"}
            return state["management"]
        self.management_setup = self.patch(wizard.Installer, "management_setup", side_effect=management)
        def finalize_with_management(*args, **kwargs):
            result = self.finalizer(*args, **kwargs)
            kwargs["management"](None, None)
            return result
        self.installer.finalize = finalize_with_management
        self.patch(wizard.factory, "operator_terminal", return_value=None)
        self.connected_targets = self.patch(wizard.network, "connected_router_targets", return_value=[dict(self.context["target"])])
        self.factory_candidate = self.patch(wizard.readiness, "factory_identity", return_value={
            "model": "RD23", "firmware_version": "1.0.90", "serial": "FIXTURE-RD23-UNIT-01"})
        self.patch(wizard.network, "audit", return_value={"source_ip": "192.168.32.100", "target": "192.168.32.1"})
        self.network_diagnose = self.patch(wizard.network, "diagnose", return_value={
            "target": "192.168.32.1", "interface": "en0", "addresses": ["192.168.1.22/24"],
            "route_interface": "utun225", "route_via_gateway": True, "vpn_route": True, "indirect_route": True})
        self.real_workspace_unit = wizard.factory.workspace_unit
        self.patch(wizard.factory, "workspace_unit", return_value=self.context)
        self.patch(wizard.factory, "plan", return_value=self.context)
        self.trust = self.patch(wizard.factory, "trust", side_effect=self.trust_unit)
        self.backup = self.patch(wizard.factory, "backup", side_effect=self.backup_unit)
        self.profile = self.patch(wizard.factory, "create_profile", side_effect=self.profile_unit)
        self.install = self.patch(wizard.factory, "install", side_effect=self.install_unit)
        self.verify = self.patch(wizard.factory, "check_final", side_effect=self.verify_unit)
        self.verify_initial = self.patch(self.installer, "_verify_initial", side_effect=lambda *_args:
                                         self.unit.update(initial_boot_verified=True))
        self.telegram_target = self.root / "operator-prepared-account.json"
        private.write_json(self.telegram_target, {"version": 1, "telegram_id": TELEGRAM_ID, "user_id": TELEGRAM_USER,
                           "name": "Operator-Verified Fixture", "profile_id": TELEGRAM_CLIENT,
                           "verified_at": "2026-11-07T00:00:00+00:00"})
        self.patch(wizard, "TELEGRAM_TARGET", new=self.telegram_target)

    def patch(self, target, name, **kwargs):
        return self.stack.enter_context(patch.object(target, name, **kwargs))

    def detect(self, *_args):
        self.order.append("detect")
        return {"model": "RD23", "firmware_version": "1.0.90", "initialized": True, "mac": "02:00:00:00:00:01"}

    def trust_unit(self, *_args, initial=False, **_kwargs):
        self.order.append("trust-initial" if initial else "trust-factory")
        self.unit["initial_fingerprint" if initial else "factory_fingerprint"] = "SHA256:" + "A" * 43

    def backup_unit(self, *_args, **_kwargs):
        self.order.append("backup")
        self.unit["backup_dir"] = str(self.home / "own-unit-backup")

    def profile_unit(self, *_args, **_kwargs):
        self.order.append("profile")
        self.unit["profile_id"] = "0123456789abcdef"

    def install_unit(self, _context, phase, **_kwargs):
        self.order.append("install-" + phase)
        self.unit[phase + "_attempt"] = {"state": "scheduled"}

    def verify_unit(self, *_args, **_kwargs):
        self.order.append("verify-final")
        self.unit["final_boot_verified"] = True

    def persisted(self, mode="unbound", phase="configured", **unit):
        self.console.mode = mode
        router_id = str(uuid.uuid4())
        state = {"version": 1, "router_id": router_id, "config": {"targets": {router_id: {
            "ip": "192.168.31.1", "interface": "en0", "transport": "wifi", "isolation_id": "fixture-isolated"}}},
            "account_mode": mode, "phase": phase, "email": "owner@example.org" if mode in ("existing", "new") else "",
            "account_name": "Owner Fixture", "subscription": "max_12m", "operation_id": str(uuid.uuid4()),
            "complete": False}
        credentials = dict(CREDENTIALS, account_password="Public-Fixture-New-Account-Password" if mode == "new" else "")
        if mode == "manual":
            state.update(subscription="", manual_profile_name="TeaFather", manual_profile_id="")
        if mode in ("telegram", "operator"):
            state.update(subscription="", telegram_id=TELEGRAM_ID, expected_user_id=TELEGRAM_USER,
                         client_id=TELEGRAM_CLIENT, expected_device_id="")
        self.unit.update(unit)
        self.installer.save(state)
        private.write_json(self.home / "new-credentials.json", credentials)
        wizard.write_card(self.installer.card, wizard.card_text(state, credentials))
        return state, credentials

    def firmware_done(self, mode="unbound"):
        return self.persisted(mode=mode, phase="firmware_verified", initial_attempt={"state": "scheduled"},
                              final_attempt={"state": "scheduled"}, final_boot_verified=True)

    def fingerprint_context(self, **identity):
        state, _ = self.persisted()
        data = {"model": "RD23", "firmware_version": "1.0.90", "serial": "FIXTURE-RD23-UNIT-01"}
        data.update(identity)
        self.unit.update(router_id=state["router_id"], factory_identity=data)
        return state["router_id"], "SHA256:" + "A" * 43

    def test_first_local_trust_accepts_enter_and_displays_unit_identity_without_label_hash_instructions(self):
        router_id, fingerprint = self.fingerprint_context()
        with patch.object(self.console, "ask", return_value="") as prompt:
            self.assertEqual(self.installer.confirm_fingerprint(router_id, "factory", fingerprint), fingerprint)
        text = "\n".join(self.console.messages)
        self.assertIn("FIXTURE-RD23-UNIT-01", text)
        self.assertIn("RD23", text)
        self.assertIn(fingerprint, text)
        self.assertIn("На наклейке SSH-отпечатка нет", text)
        self.assertNotIn("Сверьте ключ", text)
        self.assertIn("Enter", prompt.call_args.args[0])
        self.assertNotIn("factory_fingerprint", self.unit)
        self.assertEqual(self.console.secrets_requested, [])
        self.backup.assert_not_called()
        self.install.assert_not_called()

    def test_open_wifi_is_an_explicit_choice_without_asking_or_persisting_a_wifi_password(self):
        self.console.wifi_mode = "open"
        self.console.repeated = iter([CREDENTIALS["root_password"]])
        state, credentials = self.installer.collect()
        self.assertEqual(credentials["psk"], "")
        self.assertEqual(credentials["root_password"], CREDENTIALS["root_password"])
        self.assertFalse(any("Новый пароль Wi-Fi" in text for text in self.console.secrets_requested))
        card = self.installer.card.read_text(encoding="utf-8")
        self.assertIn("без пароля — открытая сеть", card)
        self.assertNotIn(CREDENTIALS["psk"], card)
        self.assertEqual(private.read_json(self.home / "new-credentials.json")["psk"], "")
        self.install.assert_not_called()

    def test_default_vpn_ssid_and_card_explain_both_ordinary_wifi_bands(self):
        _state, credentials = self.installer.collect()
        self.assertEqual(credentials["ssid"], "teavpn_5")
        for question in self.console.questions:
            self.assertFalse(any(value in question for value in (
                "Новое имя Wi-Fi", "Адрес нового роутера", "Адрес панели Xiaomi",
                "Как компьютер подключён", "Сетевой интерфейс")))
        card = self.installer.card.read_text()
        for label in ("5 ГГц с VPN: teavpn_5", "5 ГГц без VPN: tea_5", "2,4 ГГц без VPN: tea_2.4",
                      "http://192.168.33.1/teavpn/", "http://192.168.32.1/teavpn/"):
            self.assertIn(label, card)

    def test_both_router_passwords_accept_eight_zeroes_without_complexity_rules(self):
        answers = iter(["00000000"] * 4)
        with patch.object(self.console, "secret", side_effect=lambda _: next(answers)):
            _state, credentials = self.installer.collect()
        self.assertEqual(credentials["psk"], "00000000")
        self.assertEqual(credentials["root_password"], "00000000")

    def test_manual_ip_fallback_still_resolves_connection_and_checks_factory_identity(self):
        self.connected_targets.return_value = []
        target = {"ip": "192.168.50.1", "interface": "en7", "transport": "ethernet"}
        original = self.console.ask
        with patch.object(self.console, "ask", side_effect=lambda text, default="":
                          target["ip"] if text == "Адрес панели Xiaomi" else original(text, default)), \
                patch.object(wizard.network, "router_target", return_value=target) as resolve:
            state, _credentials = self.installer.collect()
        resolve.assert_called_once_with("192.168.50.1")
        selected = state["config"]["targets"][state["router_id"]]
        for key, value in target.items():
            self.assertEqual(selected[key], value)
        self.adapter.detect.assert_called_once()
        self.install.assert_not_called()

    def test_multiple_supported_gateways_require_explicit_selection_by_serial(self):
        second = {"ip": "192.168.50.1", "interface": "en7", "transport": "ethernet"}
        self.connected_targets.return_value.append(second)
        self.factory_candidate.side_effect = [{"serial": "FIRST-UNIT"}, {"serial": "SECOND-UNIT"}]
        original = self.console.choose
        with patch.object(self.console, "choose", side_effect=lambda text, choices:
                          choices[1][0] if text.startswith("Обнаружено несколько") else original(text, choices)) as choose:
            state, _credentials = self.installer.collect()
        selected = state["config"]["targets"][state["router_id"]]
        self.assertEqual(selected["ip"], second["ip"])
        self.assertEqual(selected["interface"], second["interface"])
        labels = choose.call_args_list[0].args[1]
        self.assertIn("FIRST-UNIT", labels[0][1])
        self.assertIn("SECOND-UNIT", labels[1][1])
        self.install.assert_not_called()

    def test_existing_router_gateway_is_not_selected_as_new_factory_router(self):
        second = {"ip": "192.168.50.1", "interface": "en7", "transport": "ethernet"}
        self.connected_targets.return_value.append(second)
        self.factory_candidate.side_effect = [None, {"serial": "NEW-UNIT"}]
        state, _credentials = self.installer.collect()
        self.assertEqual(state["config"]["targets"][state["router_id"]]["ip"], second["ip"])

    def test_final_write_enter_confirmation_is_scoped_to_own_profile_and_can_be_cancelled(self):
        state, _ = self.persisted(profile_id="0123456789abcdef")
        for response, accepted in (("", True), ("INSTALL TEAVPN " + state["router_id"], True), ("СТОП", False), ("yes", False)):
            with self.subTest(response=response), patch.object(self.console, "ask", return_value=response):
                self.assertIs(self.installer.confirm_install(state["router_id"], "final", "0123456789abcdef"), accepted)
        self.assertFalse(self.installer.confirm_install(state["router_id"], "initial", "0123456789abcdef"))
        with self.assertRaisesRegex(StationError, "UNIT_PROFILE_CONTEXT_REQUIRED"):
            self.installer.confirm_install(state["router_id"], "final", "fedcba9876543210")
        with self.assertRaisesRegex(StationError, "UNIT_IDENTITY_INVALID"):
            self.installer.confirm_install("another-router", "final", "0123456789abcdef")
        self.install.assert_not_called()

    def test_failed_final_upload_is_recovered_before_an_explicit_final_install_without_repeating_initial(self):
        self.persisted(phase='initial_scheduled', initial_attempt={'state': 'scheduled'},
                       initial_fingerprint='SHA256:' + 'A' * 43, final_attempt={'state': 'staging_failed'})
        def recovered(*_args, **_kwargs):
            self.order.append('recover-upload')
            del self.unit['final_attempt']
        with patch.object(wizard.factory, 'recover_final_staging', side_effect=recovered) as recovery:
            self.installer.run()
        recovery.assert_called_once()
        self.assertEqual([call.args[1] for call in self.install.call_args_list], ['final'])
        self.assertLess(self.order.index('recover-upload'), self.order.index('install-final'))
        self.adapter.enable_ssh.assert_not_called()
        self.backup.assert_not_called()

    def test_operator_can_select_any_canonical_customer_id_without_a_prepared_customer_login_pin(self):
        self.console.mode = "operator"
        self.console.telegram_id = TELEGRAM_ID
        self.telegram_target.unlink()
        state, credentials = self.installer.collect()
        self.assertEqual(state["account_mode"], "operator")
        self.assertEqual(state["telegram_id"], TELEGRAM_ID)
        self.assertEqual(state["expected_user_id"], "")
        self.assertEqual(state["client_id"], "")
        self.assertFalse(any("существующего аккаунта" in text for text in self.console.secrets_requested))
        self.assertEqual(self.console.opened, [])
        self.assertNotIn(ADMIN_PASSWORD, self.installer.path.read_text())
        self.assertIn("Владелец роутера (клиент): Telegram ID " + TELEGRAM_ID + ".", self.console.messages)
        self.assertTrue(any("Вход в Telegram клиента не требуется" in message for message in self.console.messages))

    def test_existing_customer_telegram_session_can_switch_to_operator_without_repeating_flash(self):
        self.firmware_done(mode="telegram")
        self.console.binding_method = "operator"
        selected = {"telegram_id": TELEGRAM_ID, "user_id": TELEGRAM_USER, "client_id": TELEGRAM_CLIENT,
                    "device_id": TELEGRAM_DEVICE, "user_name": "Customer Fixture", "username": "customer_fixture"}
        def finalize(account_plan, _password, **options):
            self.assertEqual(account_plan.mode, "operator")
            self.assertEqual(account_plan.admin_auth, "telegram")
            self.assertEqual(account_plan.telegram_id, TELEGRAM_ID)
            self.assertIn("operator_notify", options)
            options["remember_selection"](selected)
            return {"mode": "operator", **selected, "paired": True, "vpn_enabled": True,
                    "source": "operator_existing_account", "subscription": {"status": "annual", "label": "MAX 12 мес."}}
        self.finalizer.side_effect = finalize
        state = self.installer.run()
        self.assertTrue(state["complete"])
        self.assertEqual(state["account_mode"], "operator")
        self.assertTrue(state["operator_selection_verified"])
        self.assertNotIn("telegram_selection_verified", state)
        self.install.assert_not_called()
        self.verify.assert_called_once()
        self.assertEqual(self.console.secrets_requested, [])
        self.assertIn("привязан администратором", self.installer.card.read_text())
        self.assertIn("Владелец роутера (клиент): Telegram ID " + TELEGRAM_ID + ".", self.console.messages)
        self.assertTrue(any("свой Telegram оператора" in message and "ID может отличаться" in message
                            for message in self.console.messages))

    def test_operator_lookup_identity_is_pinned_and_different_customer_cannot_replace_it(self):
        state, _ = self.persisted(mode="operator")
        state["expected_user_id"] = state["client_id"] = ""
        self.installer.save(state)
        selected = {"telegram_id": TELEGRAM_ID, "user_id": TELEGRAM_USER, "client_id": TELEGRAM_CLIENT,
                    "user_name": "Customer", "username": "customer"}
        self.installer.remember_telegram_selection(state, selected)
        self.assertEqual(state["expected_user_id"], TELEGRAM_USER)
        self.assertTrue(state["operator_selection_verified"])
        with self.assertRaisesRegex(StationError, "TELEGRAM_ACCOUNT_SELECTION_CHANGED"):
            self.installer.remember_telegram_selection(state, dict(selected, user_id=TELEGRAM_DEVICE))

    def test_operator_selection_accepts_the_servers_exact_legacy_profile_id_grammar(self):
        state, _ = self.persisted(mode="operator")
        state["expected_user_id"] = state["client_id"] = ""
        selected = {"telegram_id": TELEGRAM_ID, "user_id": TELEGRAM_USER, "client_id": "legacy.customer-slot",
                    "user_name": "Customer", "username": "customer"}
        self.installer.remember_telegram_selection(state, selected)
        self.assertEqual(state["client_id"], "legacy.customer-slot")

    def test_operator_password_credentials_are_requested_only_for_operator_and_never_saved(self):
        state, credentials = self.persisted(mode="operator")
        self.console.admin_auth = "password"
        account_plan = self.installer.account_plan(state, credentials)
        self.assertEqual(account_plan.admin_auth, "password")
        self.assertEqual(account_plan.admin_password, ADMIN_PASSWORD)
        self.assertNotIn(ADMIN_PASSWORD, self.installer.path.read_text() + self.installer.card.read_text())

    def test_first_local_trust_preserves_exact_old_pasted_fingerprint_for_all_supported_phases(self):
        router_id, fingerprint = self.fingerprint_context(serial="", mac="02:00:00:00:00:01")
        for phase in ("factory", "initial", "final"):
            with self.subTest(phase=phase), patch.object(self.console, "ask", return_value=fingerprint):
                self.assertEqual(self.installer.confirm_fingerprint(router_id, phase, fingerprint), fingerprint)
        self.assertIn("02:00:00:00:00:01", "\n".join(self.console.messages))
        self.install.assert_not_called()

    def test_nonempty_first_trust_response_cancels_without_requesting_password_or_saving_a_pin(self):
        router_id, fingerprint = self.fingerprint_context()
        for response in ("СТОП", "yes", "root", "SHA256:" + "B" * 43):
            with self.subTest(response=response), patch.object(self.console, "ask", return_value=response), \
                    self.assertRaisesRegex(StationError, "LOCAL_HOSTKEY_CONFIRMATION_MISSING"):
                self.installer.confirm_fingerprint(router_id, "factory", fingerprint)
        self.assertNotIn("factory_fingerprint", self.unit)
        self.assertEqual(self.console.secrets_requested, [])
        self.adapter.credential_connector.assert_not_called()
        self.install.assert_not_called()

    def test_first_trust_rejects_invalid_phase_and_noncanonical_fingerprints_before_confirmation(self):
        router_id, fingerprint = self.fingerprint_context()
        cases = [("wrong-phase", fingerprint), ("factory", None), ("factory", "SHA256:" + "a" * 43),
                 ("factory", fingerprint + "="), ("factory", fingerprint + "\n"), ("factory", "MD5:fixture")]
        with patch.object(self.console, "ask") as prompt:
            for phase, value in cases:
                with self.subTest(phase=phase, value=value), self.assertRaisesRegex(StationError, "UNIT_SSH_FINGERPRINT_INVALID"):
                    self.installer.confirm_fingerprint(router_id, phase, value)
        prompt.assert_not_called()
        self.install.assert_not_called()

    def test_first_trust_rejects_different_session_missing_identity_and_missing_private_state(self):
        router_id, fingerprint = self.fingerprint_context()
        with patch.object(self.console, "ask") as prompt:
            with self.assertRaisesRegex(StationError, "UNIT_IDENTITY_INVALID"):
                self.installer.confirm_fingerprint("another-unit", "factory", fingerprint)
            for identity in ({}, {"model": "RD03v2", "firmware_version": "1.0.90", "serial": "fixture"},
                             {"model": "RD23", "firmware_version": "1.0.100", "serial": "fixture"},
                             {"model": "RD23", "firmware_version": "1.0.90"}):
                self.unit["factory_identity"] = identity
                with self.subTest(identity=identity), self.assertRaisesRegex(StationError, "FACTORY_IDENTITY_REQUIRED"):
                    self.installer.confirm_fingerprint(router_id, "factory", fingerprint)
            self.installer.path.unlink()
            with self.assertRaises(StationError):
                self.installer.confirm_fingerprint(router_id, "factory", fingerprint)
        prompt.assert_not_called()
        self.install.assert_not_called()

    def test_first_trust_reads_actual_unit_ledger_and_rejects_another_device_record(self):
        router_id, fingerprint = self.fingerprint_context()
        private.write_json(self.home / "devices" / router_id / "factory-unit.json", {
            "version": 1, "router_id": "different-unit", "factory_identity": self.unit["factory_identity"]})
        wizard.factory.workspace_unit.side_effect = self.real_workspace_unit
        with patch.object(self.console, "ask") as prompt, self.assertRaisesRegex(StationError, "UNIT_IDENTITY_INVALID"):
            self.installer.confirm_fingerprint(router_id, "factory", fingerprint)
        prompt.assert_not_called()
        self.install.assert_not_called()

    def test_unknown_factory_root_password_is_requested_only_after_local_host_key_trust(self):
        self.persisted()
        self.adapter.enable_ssh.side_effect = lambda *_: self.order.append("unlock") or {
            "enabled": True, "root_password": None, "password_required": True}
        original_secret = self.console.secret
        def secret(text):
            if "root" in text.lower():
                self.assertIn("factory_fingerprint", self.unit)
                self.order.append("prompt-root")
            return original_secret(text)
        with patch.object(self.console, "secret", side_effect=secret):
            self.installer.run()
        self.assertTrue(callable(self.adapter.enable_ssh.call_args.args[3]))
        self.assertFalse(any("пароль панели Xiaomi" in prompt for prompt in self.console.secrets_requested))
        self.assertLess(self.order.index("trust-factory"), self.order.index("prompt-root"))
        self.assertLess(self.order.index("prompt-root"), self.order.index("backup"))
        self.assertEqual(self.adapter.credential_connector.call_args_list[0].args[0], "Public-Fixture-Factory-Password")

    def test_cancelled_first_trust_stops_before_unknown_root_password_backup_or_flash(self):
        self.persisted()
        self.adapter.enable_ssh.return_value = {"enabled": True, "root_password": None, "password_required": True}
        self.adapter.enable_ssh.side_effect = None
        self.trust.side_effect = StationError("LOCAL_HOSTKEY_CONFIRMATION_MISSING")
        with self.assertRaisesRegex(StationError, "LOCAL_HOSTKEY_CONFIRMATION_MISSING"):
            self.installer.run()
        self.assertFalse(any("root" in prompt.lower() for prompt in self.console.secrets_requested))
        self.adapter.credential_connector.assert_not_called()
        self.backup.assert_not_called()
        self.install.assert_not_called()

    def test_wrong_model_detection_stops_before_secrets_ssh_builder_or_nand(self):
        self.adapter.detect.side_effect = StationError("FACTORY_RD23_1_0_90_REQUIRED")
        with self.assertRaisesRegex(StationError, "FACTORY_RD23_1_0_90_REQUIRED"):
            self.installer.run()
        self.assertEqual(self.console.secrets_requested, [])
        for mock in (self.adapter.enable_ssh, self.adapter.ensure_builder, self.backup, self.profile, self.install, self.finalizer):
            mock.assert_not_called()
        self.assertFalse(self.installer.path.exists())

    def test_uninitialized_factory_must_be_set_up_before_any_secret_or_write(self):
        self.adapter.detect.side_effect = lambda *_: {"initialized": False}
        with self.assertRaisesRegex(StationError, "COMPLETE_XIAOMI_INITIAL_SETUP_FIRST"):
            self.installer.run()
        self.assertEqual(self.console.secrets_requested, [])
        self.adapter.enable_ssh.assert_not_called()
        self.install.assert_not_called()

    def test_missing_builder_stops_before_ssh_unlock_backup_or_nand(self):
        self.persisted()
        self.adapter.ensure_builder.side_effect = StationError("LOCAL_REVIEWED_BUILDER_REQUIRED")
        with self.assertRaisesRegex(StationError, "LOCAL_REVIEWED_BUILDER_REQUIRED"):
            self.installer.run()
        for mock in (self.adapter.enable_ssh, self.backup, self.profile, self.install):
            mock.assert_not_called()

    def test_backup_failure_preserves_session_and_never_builds_or_flashes(self):
        self.persisted()
        self.backup.side_effect = StationError("BACKUP_READBACK_MISMATCH")
        with self.assertRaisesRegex(StationError, "BACKUP_READBACK_MISMATCH"):
            self.installer.run()
        self.assertFalse(private.read_json(self.installer.path)["complete"])
        self.profile.assert_not_called()
        self.adapter.build_profile.assert_not_called()
        self.install.assert_not_called()
        self.finalizer.assert_not_called()

    def test_full_fresh_flow_is_ordered_and_credentials_remain_private(self):
        with patch("sys.stdout", new=io.StringIO()) as output:
            result = self.installer.run()
        self.assertTrue(result["complete"])
        expected = ["builder", "detect", "unlock", "trust-factory", "backup", "profile", "build",
                    "install-initial", "trust-initial", "install-final", "verify-final"]
        self.assertEqual(self.order[-len(expected):], expected)
        self.assertEqual([call.args[1] for call in self.install.call_args_list], ["initial", "final"])
        self.assertGreaterEqual(len(self.console.pauses), 3)
        self.assertEqual(self.profile.call_args.kwargs, {"ssid": "teavpn_5", "psk": CREDENTIALS["psk"],
                                                        "root_password": CREDENTIALS["root_password"]})
        public = "\n".join(self.console.messages) + output.getvalue()
        for secret in (CREDENTIALS["psk"], CREDENTIALS["root_password"], "Public-Fixture-Factory-Password"):
            self.assertNotIn(secret, public)
        for filename in ("wizard.json", "new-credentials.json", "ACCESS.txt"):
            self.assertEqual(stat.S_IMODE((self.home / filename).stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.home.stat().st_mode), 0o700)
        self.assertIn("Установка и вход проверены", self.installer.card.read_text(encoding="utf-8"))
        self.assertIn("Аккаунт TeaVPN: не привязан", self.installer.card.read_text(encoding="utf-8"))

    def test_unknown_initial_write_with_failed_read_only_boot_proof_is_never_retried(self):
        self.persisted(phase="initial_scheduled", initial_attempt={"state": "unknown"})
        self.verify_initial.side_effect = StationError("FINAL_STAGE_REQUIRES_INITRAMFS")
        with self.assertRaises(StationError):
            self.installer.run()
        self.install.assert_not_called()
        self.adapter.enable_ssh.assert_not_called()
        self.finalizer.assert_not_called()
        self.assertFalse(private.read_json(self.installer.path)["complete"])

    def test_unknown_final_write_with_failed_read_only_boot_proof_is_never_retried(self):
        self.persisted(phase="final_scheduled", initial_attempt={"state": "scheduled"}, final_attempt={"state": "unknown"})
        self.verify.side_effect = StationError("FINAL_BOOT_NOT_CONFIRMED")
        with self.assertRaisesRegex(StationError, "FINAL_BOOT_NOT_CONFIRMED"):
            self.installer.run()
        self.install.assert_not_called()
        self.adapter.enable_ssh.assert_not_called()
        self.finalizer.assert_not_called()
        self.assertFalse(private.read_json(self.installer.path)["complete"])

    def test_unknown_initial_ack_can_continue_only_after_read_only_proof_without_repeating_initial(self):
        self.persisted(phase="initial_scheduled", initial_attempt={"state": "unknown"})
        self.installer.run()
        self.verify_initial.assert_called_once()
        self.assertEqual([call.args[1] for call in self.install.call_args_list], ["final"])
        self.assertEqual(self.unit["initial_attempt"]["state"], "unknown")
        self.assertTrue(private.read_json(self.installer.path)["complete"])

    def test_unknown_final_ack_can_be_proven_by_reading_final_boot_without_any_flash(self):
        self.persisted(phase="final_scheduled", initial_attempt={"state": "scheduled"}, final_attempt={"state": "unknown"})
        self.installer.run()
        self.verify.assert_called_once()
        self.install.assert_not_called()
        self.assertTrue(private.read_json(self.installer.path)["complete"])

    def test_scheduled_initial_resume_only_flashes_final_after_reconnect(self):
        self.persisted(phase="initial_scheduled", initial_attempt={"state": "scheduled"})
        self.installer.run()
        self.assertEqual([call.args[1] for call in self.install.call_args_list], ["final"])
        self.adapter.enable_ssh.assert_not_called()
        self.backup.assert_not_called()
        self.profile.assert_not_called()
        self.adapter.build_profile.assert_not_called()
        self.assertGreaterEqual(len(self.console.pauses), 2)
        self.verify.assert_called_once()

    def test_reconnect_retries_wrong_network_without_repeating_initial_or_asking_credentials(self):
        self.persisted(phase="initial_scheduled", initial_attempt={"state": "scheduled"})
        checks = 0

        def audit(target):
            nonlocal checks
            checks += 1
            if checks == 1:
                raise StationError("DIRECT_ISOLATED_LAN_REQUIRED")
            if checks == 2:
                self.install.assert_not_called()
                self.trust.assert_not_called()
                self.verify_initial.assert_not_called()
                self.finalizer.assert_not_called()
                self.assertFalse(self.console.secrets_requested)
            self.assertEqual(target["ip"], "192.168.32.1")
            return {"source_ip": "192.168.32.100", "target": target["ip"]}

        wizard.network.audit.side_effect = audit
        self.installer.run()
        self.assertEqual([call.args[1] for call in self.install.call_args_list], ["final"])
        self.adapter.enable_ssh.assert_not_called()
        self.network_diagnose.assert_called_once()
        text = "\n".join(self.console.messages)
        self.assertIn("192.168.1.22", text)
        self.assertIn("utun225", text)
        self.assertIn(CREDENTIALS["ssid"], text)
        self.assertNotIn(CREDENTIALS["psk"], text)
        self.assertNotIn(CREDENTIALS["root_password"], text)
        self.assertTrue(private.read_json(self.installer.path)["complete"])

    def test_reconnect_diagnostic_failure_never_substitutes_for_a_successful_network_audit(self):
        self.persisted(phase="initial_scheduled", initial_attempt={"state": "scheduled"})
        wizard.network.audit.side_effect = StationError("DIRECT_ISOLATED_LAN_REQUIRED")
        self.network_diagnose.side_effect = StationError("LOCAL_NETWORK_INSPECTION_FAILED")
        before = self.installer.path.read_bytes()
        with patch.object(self.console, "ask", side_effect=["", "СТОП"]), \
                self.assertRaisesRegex(StationError, "NETWORK_RECONNECT_CANCELLED"):
            self.installer.run()
        self.assertEqual(wizard.network.audit.call_count, 2)
        self.assertEqual(self.network_diagnose.call_count, 2)
        self.install.assert_not_called()
        self.trust.assert_not_called()
        self.finalizer.assert_not_called()
        self.assertEqual(self.installer.path.read_bytes(), before)
        self.assertNotIn("Готово:", "\n".join(self.console.messages))

    def test_reconnect_does_not_retry_configuration_errors(self):
        state, credentials = self.persisted(phase="initial_scheduled", initial_attempt={"state": "scheduled"})
        wizard.network.audit.side_effect = StationError("LOCAL_INTERFACE_REQUIRED")
        with self.assertRaisesRegex(StationError, "LOCAL_INTERFACE_REQUIRED"):
            self.installer.reconnect(state, credentials, "initial")
        self.network_diagnose.assert_not_called()
        self.assertFalse(self.console.questions)
        self.install.assert_not_called()

    def test_reconnect_network_inspection_can_be_retried_without_resuming_firmware_operations(self):
        state, credentials = self.persisted(phase="initial_scheduled", initial_attempt={"state": "scheduled"})
        wizard.network.audit.side_effect = [StationError("LOCAL_NETWORK_INSPECTION_FAILED"),
                                          {"source_ip": "192.168.32.100", "target": "192.168.32.1"}]
        self.installer.reconnect(state, credentials, "initial")
        self.assertEqual(wizard.network.audit.call_count, 2)
        self.install.assert_not_called()
        self.finalizer.assert_not_called()

    def test_final_verification_failure_never_contacts_account_or_marks_ready(self):
        self.persisted(phase="final_scheduled", initial_attempt={"state": "scheduled"}, final_attempt={"state": "scheduled"})
        self.verify.side_effect = StationError("FINAL_BOOT_NOT_CONFIRMED")
        before = self.installer.card.read_bytes()
        with self.assertRaisesRegex(StationError, "FINAL_BOOT_NOT_CONFIRMED"):
            self.installer.run()
        self.finalizer.assert_not_called()
        self.install.assert_not_called()
        self.assertFalse(private.read_json(self.installer.path)["complete"])
        self.assertEqual(self.installer.card.read_bytes(), before)

    def test_account_finalization_failure_retains_new_credentials_card_and_resume_identity(self):
        before, credentials = self.firmware_done(mode="existing")
        card_before = self.installer.card.read_bytes()
        credentials_before = (self.home / "new-credentials.json").read_bytes()
        self.finalizer.side_effect = StationError("ACCOUNT_PAIRING_PENDING")
        with self.assertRaisesRegex(StationError, "ACCOUNT_PAIRING_PENDING"):
            self.installer.run()
        saved = private.read_json(self.installer.path)
        self.assertFalse(saved["complete"])
        self.assertEqual(saved["operation_id"], before["operation_id"])
        self.assertEqual(saved["phase"], "firmware_verified")
        self.assertEqual(self.installer.card.read_bytes(), card_before)
        self.assertEqual((self.home / "new-credentials.json").read_bytes(), credentials_before)
        self.assertNotIn("Готово:", "\n".join(self.console.messages))
        for path in (self.installer.path, self.installer.card, self.home / "new-credentials.json"):
            self.assertNotIn(EXISTING_PASSWORD, path.read_text(encoding="utf-8"))
        self.install.assert_not_called()
        self.verify.assert_called_once()

    def test_cached_final_boot_proof_cannot_authorize_account_binding_to_another_router(self):
        self.firmware_done(mode="existing")
        self.verify.side_effect = StationError("UNIT_SSH_HOSTKEY_MISMATCH")
        card_before = self.installer.card.read_bytes()
        with self.assertRaisesRegex(StationError, "UNIT_SSH_HOSTKEY_MISMATCH"):
            self.installer.run()
        self.verify.assert_called_once()
        self.finalizer.assert_not_called()
        self.install.assert_not_called()
        self.assertFalse(private.read_json(self.installer.path)["complete"])
        self.assertEqual(self.installer.card.read_bytes(), card_before)
        self.assertFalse(any("существующего аккаунта" in prompt for prompt in self.console.secrets_requested))

    def test_resumed_account_finalization_audits_physical_route_before_panel_or_customer_password(self):
        self.firmware_done(mode="existing")
        wizard.network.audit.side_effect = StationError("DIRECT_ISOLATED_LAN_REQUIRED")
        with patch.object(self.console, "ask", return_value="СТОП"), \
                self.assertRaisesRegex(StationError, "NETWORK_RECONNECT_CANCELLED"):
            self.installer.run()
        self.verify.assert_not_called()
        self.finalizer.assert_not_called()
        self.install.assert_not_called()
        self.assertFalse(self.console.secrets_requested)
        self.assertFalse(private.read_json(self.installer.path)["complete"])

    def test_existing_account_reprompts_password_but_does_not_persist_or_print_it(self):
        self.firmware_done(mode="existing")
        self.installer.run()
        plan = self.finalizer.call_args.args[0]
        self.assertEqual(plan.mode, "existing")
        self.assertEqual(plan.password, EXISTING_PASSWORD)
        self.assertEqual(plan.admin_password, "")
        self.assertNotIn(EXISTING_PASSWORD, "\n".join(self.console.messages))
        self.assertIn("не изменялся и не сохранялся", self.installer.card.read_text(encoding="utf-8"))
        for path in (self.installer.path, self.installer.card, self.home / "new-credentials.json"):
            self.assertNotIn(EXISTING_PASSWORD, path.read_text(encoding="utf-8"))

    def test_new_account_requires_exact_local_creation_confirmation_and_leaves_firmware_intact(self):
        self.firmware_done(mode="new")
        self.console.confirmation = "yes"
        with self.assertRaisesRegex(StationError, "ACCOUNT_CREATION_NOT_CONFIRMED"):
            self.installer.run()
        self.finalizer.assert_not_called()
        self.install.assert_not_called()
        self.assertFalse(private.read_json(self.installer.path)["complete"])
        self.console.confirmation = "СОЗДАТЬ"
        self.installer.run()
        plan = self.finalizer.call_args.args[0]
        self.assertEqual(plan.mode, "new")
        self.assertEqual(plan.subscription, "max_12m")
        self.assertEqual(plan.admin_password, ADMIN_PASSWORD)
        for path in (self.installer.path, self.installer.card, self.home / "new-credentials.json"):
            self.assertNotIn(ADMIN_PASSWORD, path.read_text(encoding="utf-8"))
        card = self.installer.card.read_text(encoding="utf-8")
        self.assertIn("Пароль нового аккаунта: Public-Fixture-New-Account-Password", card)
        self.assertIn("MAX 12 мес.", card)
        self.assertIn("Привязка: подтверждена", card)

    def manual_result(self):
        return {"mode": "manual", "paired": True, "vpn_enabled": True, "profile_id": "manual-fixture-one",
                "profile_name": "TeaFather", "source": "existing_manual_profile",
                "subscription": {"status": "active", "label": "Профиль TeaFather"}}

    def telegram_result(self):
        return {"mode": "telegram", "paired": True, "vpn_enabled": True, "telegram_id": TELEGRAM_ID,
                "user_id": TELEGRAM_USER, "client_id": TELEGRAM_CLIENT, "device_id": TELEGRAM_DEVICE,
                "user_name": "Verified Telegram Fixture", "username": "fixture_owner",
                "subscription": {"status": "lifetime", "label": "MAX навсегда"}}

    def finish_telegram(self, plan, _password, **options):
        self.assertEqual(plan.mode, "telegram")
        self.assertEqual(plan.telegram_id, TELEGRAM_ID)
        self.assertEqual(plan.expected_user_id, TELEGRAM_USER)
        self.assertEqual(plan.client_id, TELEGRAM_CLIENT)
        self.assertEqual((plan.email, plan.password, plan.admin_username, plan.admin_password), ("", "", "", ""))
        result = self.telegram_result()
        selection = {key: result[key] for key in ("telegram_id", "user_id", "client_id", "user_name", "username")}
        options["remember_selection"](selection)
        # Selection must survive a lost POST response before the server approves
        # this router; it cannot silently pick the account's next free slot.
        saved = private.read_json(self.installer.path)
        self.assertEqual(saved["client_id"], TELEGRAM_CLIENT)
        self.assertEqual(saved["expected_user_id"], TELEGRAM_USER)
        self.assertFalse(saved["complete"])
        options["remember_selection"]({**selection, "device_id": TELEGRAM_DEVICE})
        return result

    def test_telegram_collect_uses_private_preverified_pin_and_never_prompts_account_or_admin_password(self):
        self.console.mode = "telegram"
        state, credentials = self.installer.collect()
        self.assertEqual(state["telegram_id"], TELEGRAM_ID)
        self.assertEqual(state["expected_user_id"], TELEGRAM_USER)
        self.assertEqual(state["client_id"], TELEGRAM_CLIENT)
        self.assertEqual(state["email"], "")
        self.assertEqual(state["subscription"], "")
        self.assertEqual(credentials["account_password"], "")
        self.assertFalse(any("Email" in prompt or "Логин администратора" in prompt or "Доступ нового аккаунта" in prompt for prompt in self.console.questions))
        self.assertFalse(any("аккаунта" in prompt or "администратора" in prompt for prompt in self.console.secrets_requested))
        self.assertTrue(any(TELEGRAM_ID in line and "именно" in line for line in self.console.messages))
        self.install.assert_not_called()

    def test_unknown_telegram_id_is_blocked_before_flash_or_account_login(self):
        self.console.mode = "telegram"; self.console.telegram_id = "314159266"
        with self.assertRaisesRegex(StationError, "TELEGRAM_ACCOUNT_PIN_REQUIRED"):
            self.installer.run()
        self.assertFalse(self.installer.path.exists())
        self.adapter.ensure_builder.assert_not_called()
        self.adapter.enable_ssh.assert_not_called()
        self.install.assert_not_called(); self.finalizer.assert_not_called()

    def test_public_or_missing_telegram_preset_is_not_a_login_proof(self):
        self.console.mode = "telegram"
        self.telegram_target.chmod(0o644)
        with self.assertRaisesRegex(StationError, "TELEGRAM_ACCOUNT_PIN_REQUIRED"):
            self.installer.run()
        self.install.assert_not_called(); self.finalizer.assert_not_called()
        self.telegram_target.unlink()
        with self.assertRaisesRegex(StationError, "TELEGRAM_ACCOUNT_PIN_REQUIRED"):
            wizard.telegram_target()

    def test_telegram_handoff_writes_only_verified_identity_and_new_router_credentials(self):
        self.firmware_done(mode="telegram")
        def finish(plan, password, **options):
            result = self.finish_telegram(plan, password, **options)
            result.update(dict(zip(("access_token", "refresh_token", "code_verifier", "device_code"), TELEGRAM_SECRET_SENTINELS)))
            return result
        self.finalizer.side_effect = finish
        self.installer.run()
        saved = private.read_json(self.installer.path)
        self.assertTrue(saved["complete"])
        self.assertEqual(saved["expected_device_id"], TELEGRAM_DEVICE)
        card = self.installer.card.read_text()
        for value in (TELEGRAM_ID, TELEGRAM_USER, TELEGRAM_CLIENT, "@fixture_owner", "Verified Telegram Fixture", "MAX навсегда"):
            self.assertIn(value, card)
        self.assertNotIn("Operator-Verified Fixture", card)
        self.assertFalse(any("аккаунта" in prompt or "администратора" in prompt for prompt in self.console.secrets_requested))
        for path in (self.installer.path, self.installer.card, self.home / "new-credentials.json"):
            text = path.read_text()
            for value in (*TELEGRAM_SECRET_SENTINELS, EXISTING_PASSWORD, ADMIN_PASSWORD):
                self.assertNotIn(value, text)
        self.install.assert_not_called()

    def test_telegram_pending_approval_preserves_exact_account_slot_for_resume(self):
        self.firmware_done(mode="telegram")
        def pending(plan, password, **options):
            self.finish_telegram(plan, password, **options)
            raise StationError("ACCOUNT_PAIRING_PENDING")
        self.finalizer.side_effect = pending
        with self.assertRaisesRegex(StationError, "ACCOUNT_PAIRING_PENDING"):
            self.installer.run()
        saved = private.read_json(self.installer.path)
        self.assertEqual(saved["client_id"], TELEGRAM_CLIENT)
        self.assertEqual(saved["expected_device_id"], TELEGRAM_DEVICE)
        self.assertFalse(saved["complete"])
        self.finalizer.side_effect = self.finish_telegram
        self.installer.run()
        plan = self.finalizer.call_args.args[0]
        self.assertEqual(plan.expected_device_id, TELEGRAM_DEVICE)
        self.assertTrue(private.read_json(self.installer.path)["complete"])
        self.install.assert_not_called()

    def test_telegram_result_cannot_change_requested_account_slot_or_own_device(self):
        for field, value in (("telegram_id", "314159266"), ("user_id", str(uuid.uuid4())),
                             ("client_id", str(uuid.uuid4())), ("device_id", str(uuid.uuid4()))):
            with self.subTest(field=field):
                self.firmware_done(mode="telegram")
                def wrong(plan, password, **options):
                    result = self.finish_telegram(plan, password, **options)
                    result[field] = value
                    return result
                self.finalizer.side_effect = wrong
                with self.assertRaisesRegex(StationError, "TELEGRAM_ACCOUNT_SELECTION_CHANGED"):
                    self.installer.run()
                self.assertFalse(private.read_json(self.installer.path)["complete"])
                self.assertNotIn("Установка и вход проверены", self.installer.card.read_text())
        self.install.assert_not_called()

    def test_telegram_selection_callback_rejects_profile_switch_before_approval(self):
        state, _ = self.firmware_done(mode="telegram")
        before = self.installer.path.read_bytes()
        with self.assertRaisesRegex(StationError, "TELEGRAM_ACCOUNT_SELECTION_CHANGED"):
            self.installer.remember_telegram_selection(state, {"telegram_id": TELEGRAM_ID, "user_id": TELEGRAM_USER,
                                                             "client_id": "unrelated-slot"})
        self.assertEqual(self.installer.path.read_bytes(), before)

    def test_telegram_confirmation_failure_does_not_reflash_or_mark_card_ready(self):
        self.firmware_done(mode="telegram")
        before = self.installer.card.read_bytes()
        self.finalizer.side_effect = StationError("TELEGRAM_ACCOUNT_MISMATCH")
        with self.assertRaisesRegex(StationError, "TELEGRAM_ACCOUNT_MISMATCH"):
            self.installer.run()
        self.assertEqual(self.installer.card.read_bytes(), before)
        self.assertFalse(private.read_json(self.installer.path)["complete"])
        self.install.assert_not_called()
        self.assertFalse(self.console.secrets_requested)

    def test_telegram_browser_handoff_checks_exact_origin_and_does_not_persist_comparison_code(self):
        self.firmware_done(mode="telegram")
        request_id = "mra_" + "A" * 24
        url = "https://teavpn.cc/api/mobile/v1/auth/telegram/open/" + request_id
        challenge = {"request_id": request_id, "verification_url": url, "user_code": "ABCD-1234",
                     "expires_at": "2026-11-07T12:00:00+00:00"}
        self.installer.telegram_notify(challenge)
        self.assertEqual(self.console.opened, [url])
        self.assertTrue(any("ABCD-1234" in line for line in self.console.messages))
        for path in (self.installer.path, self.installer.card, self.home / "new-credentials.json"):
            self.assertNotIn(request_id, path.read_text())
            self.assertNotIn("ABCD-1234", path.read_text())
        for invalid in ("https://wrong-site.example/api/mobile/v1/auth/telegram/open/" + request_id,
                        "javascript:alert(1)", url + "?redirect=https://wrong-site.example"):
            with self.assertRaises(StationError):
                self.installer.telegram_notify({**challenge, "verification_url": invalid})
        self.assertEqual(self.console.opened, [url])

    def test_console_browser_open_uses_argument_vector_without_a_shell(self):
        url = "https://teavpn.cc/api/mobile/v1/auth/telegram/open/mra_" + "A" * 24
        with patch.object(wizard.sys, "platform", "darwin"), patch.object(wizard.subprocess, "run") as run:
            wizard.Console().open(url)
        run.assert_called_once_with(["open", url], capture_output=True, timeout=10)

    def finish_manual(self, plan, _password, **options):
        self.assertEqual(plan.mode, "manual")
        self.assertEqual(plan.profile_name, "TeaFather")
        self.assertEqual(plan.email, "")
        self.assertEqual(plan.password, "")
        self.assertEqual(plan.subscription, "")
        options["remember_profile"]({"profile_id": "manual-fixture-one", "profile_name": "TeaFather"})
        self.assertFalse(private.read_json(self.installer.path)["complete"])
        return self.manual_result()

    def test_manual_collect_does_not_ask_for_email_customer_password_or_new_subscription(self):
        self.console.mode = "manual"
        state, credentials = self.installer.collect()
        self.assertEqual(state["manual_profile_name"], "TeaFather")
        self.assertEqual(state["manual_profile_id"], "")
        self.assertEqual(state["email"], "")
        self.assertEqual(state["subscription"], "")
        self.assertEqual(credentials["account_password"], "")
        self.assertFalse(any("Email" in question or "Доступ нового аккаунта" in question for question in self.console.questions))
        self.assertFalse(any("аккаунта" in question for question in self.console.secrets_requested))
        self.assertNotIn("MAX", self.installer.card.read_text(encoding="utf-8"))

    def test_manual_handoff_records_profile_and_personal_wifi_without_admin_or_account_password(self):
        self.firmware_done(mode="manual")
        self.finalizer.side_effect = self.finish_manual
        self.installer.run()
        state = private.read_json(self.installer.path)
        self.assertEqual(state["manual_profile_id"], "manual-fixture-one")
        self.assertTrue(state["complete"])
        card = self.installer.card.read_text(encoding="utf-8")
        self.assertIn("VPN-профиль из админки: TeaFather", card)
        self.assertIn("Доступ на роутере: Профиль TeaFather", card)
        self.assertIn("Привязка профиля: подтверждена", card)
        self.assertNotIn("MAX", card)
        self.assertNotIn("Пароль нового аккаунта", card)
        self.assertNotIn("Пароль существующего аккаунта", card)
        for secret in (ADMIN_PASSWORD, EXISTING_PASSWORD):
            for path in (self.installer.path, self.installer.card, self.home / "new-credentials.json"):
                self.assertNotIn(secret, path.read_text(encoding="utf-8"))
            self.assertNotIn(secret, "\n".join(self.console.messages))
        self.install.assert_not_called()

    def test_manual_failed_approval_retains_selected_profile_for_exact_resume(self):
        self.firmware_done(mode="manual")
        def pending(plan, password, **options):
            self.finish_manual(plan, password, **options)
            raise StationError("ACCOUNT_PAIRING_PENDING")
        self.finalizer.side_effect = pending
        with self.assertRaisesRegex(StationError, "ACCOUNT_PAIRING_PENDING"):
            self.installer.run()
        saved = private.read_json(self.installer.path)
        self.assertEqual(saved["manual_profile_id"], "manual-fixture-one")
        self.assertFalse(saved["complete"])
        self.finalizer.side_effect = self.finish_manual
        self.installer.run()
        self.assertEqual(self.finalizer.call_args.args[0].client_id, "manual-fixture-one")
        self.assertTrue(private.read_json(self.installer.path)["complete"])
        self.install.assert_not_called()

    def test_manual_callback_or_result_cannot_silently_change_selected_profile(self):
        self.firmware_done(mode="manual")
        state = private.read_json(self.installer.path)
        with self.assertRaisesRegex(StationError, "MANUAL_PROFILE_SELECTION_CHANGED"):
            self.installer.remember_manual_profile(state, {"profile_id": "wrong-profile", "profile_name": "Another"})
        def wrong_result(plan, password, **options):
            self.finish_manual(plan, password, **options)
            return dict(self.manual_result(), profile_name="Another")
        self.finalizer.side_effect = wrong_result
        with self.assertRaisesRegex(StationError, "ACCOUNT_COMPLETION_NOT_CONFIRMED"):
            self.installer.run()
        self.assertFalse(private.read_json(self.installer.path)["complete"])
        self.assertNotIn("Установка и вход проверены", self.installer.card.read_text(encoding="utf-8"))

    def test_complete_session_restores_missing_or_stale_card_without_repeating_network_work(self):
        state, credentials = self.firmware_done(mode="existing")
        state.update(complete=True, phase="complete", management={"verified": True}, account_result={"mode": "existing", "paired": True, "vpn_enabled": False})
        self.installer.save(state)
        self.installer.card.unlink()
        self.installer.run()
        self.assertTrue(self.installer.card.exists())
        self.assertEqual(self.installer.card.read_text(encoding="utf-8"), wizard.card_text(state, credentials, state["account_result"]))
        self.adapter.detect.assert_not_called()
        self.adapter.ensure_builder.assert_not_called()
        self.install.assert_not_called()
        self.finalizer.assert_not_called()

    def test_incomplete_finalizer_result_cannot_produce_ready_card(self):
        self.firmware_done(mode="existing")
        self.finalizer.side_effect = None
        self.finalizer.return_value = {"mode": "existing", "paired": False, "vpn_enabled": False}
        with self.assertRaises(StationError):
            self.installer.run()
        self.assertFalse(private.read_json(self.installer.path)["complete"])
        self.assertNotIn("Установка и вход проверены", self.installer.card.read_text(encoding="utf-8"))

    def test_card_write_rejects_symlink_without_modifying_external_file(self):
        outside = self.root / "outside.txt"
        outside.write_text("untouched", encoding="utf-8")
        self.installer.card.symlink_to(outside)
        with self.assertRaisesRegex(StationError, "PRIVATE_PATH_SYMLINK"):
            wizard.write_card(self.installer.card, "private fixture")
        self.assertEqual(outside.read_text(encoding="utf-8"), "untouched")

    def test_default_launcher_offers_pending_session_instead_of_starting_another_router(self):
        station = self.root / "station-root" / "Station"
        pending = station / "installations" / "20261106-120000-abcd"
        private.write_json(pending / "wizard.json", {"version": 1, "complete": False})
        console = Console()
        with patch.object(wizard.private, "default_home", return_value=station), \
                patch.object(wizard.sys, "platform", "darwin"), patch.object(wizard, "Console", return_value=console), \
                patch.object(wizard, "Installer") as installer, patch("sys.stdout", new=io.StringIO()):
            self.assertEqual(wizard.main([]), 0)
        self.assertEqual(installer.call_args.args[0], pending)
        installer.return_value.run.assert_called_once()
        self.assertEqual(len(console.questions), 1)

    def test_explicit_new_flag_preserves_pending_session_and_selects_a_new_private_home(self):
        station = self.root / "station-root" / "Station"
        pending = station / "installations" / "20261106-120000-abcd"
        private.write_json(pending / "wizard.json", {"version": 1, "complete": False})
        before = (pending / "wizard.json").read_bytes()
        with patch.object(wizard.private, "default_home", return_value=station), \
                patch.object(wizard.sys, "platform", "darwin"), patch.object(wizard, "Console") as console, \
                patch.object(wizard, "Installer") as installer, patch("sys.stdout", new=io.StringIO()):
            self.assertEqual(wizard.main(["--new"]), 0)
        chosen = installer.call_args.args[0]
        self.assertNotEqual(chosen, pending)
        self.assertEqual(chosen.parent, pending.parent)
        console.assert_not_called()
        self.assertEqual((pending / "wizard.json").read_bytes(), before)

    def test_launcher_without_interactive_terminal_returns_a_safe_error_before_installing(self):
        wizard.factory.operator_terminal.side_effect = StationError("LOCAL_OPERATOR_TERMINAL_REQUIRED")
        with patch.object(wizard.sys, "platform", "darwin"), patch.object(wizard, "Installer") as installer, \
                patch("sys.stdout", new=io.StringIO()) as output:
            self.assertEqual(wizard.main(["--home", str(self.home)]), 2)
        installer.assert_not_called()
        self.assertIn("LOCAL_OPERATOR_TERMINAL_REQUIRED", output.getvalue())
        self.assertNotIn("Traceback", output.getvalue())
        self.assertFalse(self.installer.path.exists())

    def test_corrupt_pending_session_stops_with_safe_error_instead_of_a_fresh_install(self):
        station = self.root / "station-root" / "Station"
        pending = private.directory(station / "installations" / "20261106-120000-abcd")
        path = pending / "wizard.json"
        path.write_text('{"private-fixture-password":', encoding="utf-8")
        path.chmod(0o600)
        before = path.read_bytes()
        with patch.object(wizard.private, "default_home", return_value=station), \
                patch.object(wizard.sys, "platform", "darwin"), patch.object(wizard, "Installer") as installer, \
                patch("sys.stdout", new=io.StringIO()) as output:
            self.assertEqual(wizard.main([]), 2)
        installer.assert_not_called()
        self.assertIn("PRIVATE_JSON_INVALID", output.getvalue())
        self.assertNotIn("private-fixture-password", output.getvalue())
        self.assertNotIn("Traceback", output.getvalue())
        self.assertEqual(path.read_bytes(), before)

    def test_actual_initial_proof_requires_existing_pin_before_opening_ssh(self):
        context = {**self.context, "lan_ip": "192.168.32.1"}
        with self.assertRaisesRegex(StationError, "UNIT_PHASE_SSH_PIN_REQUIRED"):
            wizard.Installer._verify_initial(self.installer, context, CREDENTIALS["root_password"])
        self.adapter.credential_connector.assert_not_called()
        self.install.assert_not_called()

    def test_actual_initial_proof_only_reads_guarded_boot_and_closes_connection_on_failure(self):
        pin = "SHA256:" + "A" * 43
        self.unit["initial_fingerprint"] = pin
        context = {**self.context, "lan_ip": "192.168.32.1"}
        ssh = SimpleNamespace(authenticate=Mock(), command=Mock(side_effect=[b"public-mtd-fixture", StationError("INITIAL_PROFILE_MISMATCH")]), close=Mock())
        connector = Mock(return_value=ssh)
        self.adapter.credential_connector.return_value = connector
        guard = self.patch(wizard.factory, "final_guards", return_value="test exact-profile = expected-profile")
        save = self.patch(wizard.factory, "save_unit")
        with self.assertRaisesRegex(StationError, "INITIAL_PROFILE_MISMATCH"):
            wizard.Installer._verify_initial(self.installer, context, CREDENTIALS["root_password"])
        self.assertEqual(connector.call_args.args[1], pin)
        self.assertEqual(ssh.command.call_args_list[0].args[0], "cat /proc/mtd")
        guard.assert_called_once_with(context, b"public-mtd-fixture")
        self.assertEqual(ssh.command.call_args_list[1].args[0], "set -eu\ntest exact-profile = expected-profile")
        self.assertNotIn("initial_boot_verified", self.unit)
        ssh.close.assert_called_once()
        save.assert_not_called()
        self.install.assert_not_called()


if __name__ == "__main__":
    unittest.main()
