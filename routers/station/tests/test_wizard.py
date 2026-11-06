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


class Console:
    def __init__(self, mode="unbound"):
        self.mode = mode
        self.messages = []
        self.questions = []
        self.secrets_requested = []
        self.pauses = []
        self.confirmation = "СОЗДАТЬ"
        self.repeated = iter([CREDENTIALS["psk"], CREDENTIALS["root_password"]])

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
        return choices[0][0]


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
        self.patch(wizard.factory, "operator_terminal", return_value=None)
        self.patch(wizard, "default_interface", return_value="en0")
        self.patch(wizard.network, "audit", return_value={"source_ip": "192.168.32.100", "target": "192.168.32.1"})
        self.patch(wizard.factory, "workspace_unit", return_value=self.context)
        self.patch(wizard.factory, "plan", return_value=self.context)
        self.trust = self.patch(wizard.factory, "trust", side_effect=self.trust_unit)
        self.backup = self.patch(wizard.factory, "backup", side_effect=self.backup_unit)
        self.profile = self.patch(wizard.factory, "create_profile", side_effect=self.profile_unit)
        self.install = self.patch(wizard.factory, "install", side_effect=self.install_unit)
        self.verify = self.patch(wizard.factory, "check_final", side_effect=self.verify_unit)
        self.verify_initial = self.patch(self.installer, "_verify_initial", side_effect=lambda *_args:
                                         self.unit.update(initial_boot_verified=True))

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
        self.unit.update(unit)
        self.installer.save(state)
        private.write_json(self.home / "new-credentials.json", credentials)
        wizard.write_card(self.installer.card, wizard.card_text(state, credentials))
        return state, credentials

    def firmware_done(self, mode="unbound"):
        return self.persisted(mode=mode, phase="firmware_verified", initial_attempt={"state": "scheduled"},
                              final_attempt={"state": "scheduled"}, final_boot_verified=True)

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
        self.assertEqual(self.profile.call_args.kwargs, {"ssid": CREDENTIALS["ssid"], "psk": CREDENTIALS["psk"],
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
        with self.assertRaisesRegex(StationError, "DIRECT_ISOLATED_LAN_REQUIRED"):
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
        return {"mode": "manual", "paired": True, "vpn_enabled": False, "profile_id": "manual-fixture-one",
                "profile_name": "TeaFather", "source": "existing_manual_profile",
                "subscription": {"status": "active", "label": "Профиль TeaFather"}}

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
        state.update(complete=True, phase="complete", account_result={"mode": "existing", "paired": True, "vpn_enabled": False})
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
