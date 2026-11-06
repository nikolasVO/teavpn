"""Human-run, resumable installation of one new RD23. No cloud-triggered flash."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import uuid

from . import StationError
from . import factory, installer_steps as steps, network, private, readiness
from .provisioning import AccountPlan, SUBSCRIPTIONS, finalize_account, profile_name as validate_profile_name

ERRORS = {
    "FACTORY_RD23_1_0_90_REQUIRED": "Нужен Xiaomi AX3000T RD23 с заводской версией 1.0.90. Другая модель или версия не прошивается этим мастером.",
    "DIRECT_ISOLATED_LAN_REQUIRED": "Подключите компьютер прямо к новому роутеру и выключите VPN на компьютере. Затем запустите мастер ещё раз.",
    "LOCAL_NETWORK_INSPECTION_FAILED": "Не удалось проверить подключение. Подключитесь к новому роутеру и повторите запуск.",
    "LOCAL_REVIEWED_BUILDER_REQUIRED": "Для сборки нужен этот проект на Mac и настроенный Docker. Запускайте Install-New-Router.command из каталога проекта.",
    "LOCAL_INSTALLER_COMMAND_FAILED": "Локальная подготовка не завершилась. Проверьте, что Docker запущен и интернет работает. Данные сохранены для продолжения.",
    "PREVIOUS_FLASH_ATTEMPT_REQUIRES_REVIEW": "Предыдущая запись уже запускалась. Мастер не будет повторять её. Выберите продолжение после перезагрузки; при неизвестном результате сначала нужна проверка устройства.",
    "BACKUP_ALREADY_EXISTS_DO_NOT_OVERWRITE": "Есть незавершённая резервная копия. Она сохранена; перед продолжением нужна её проверка.",
    "ACCOUNT_AUTH_REJECTED": "Не подошёл пароль аккаунта или логин оператора. Прошивка уже установлена; можно повторить только привязку.",
    "ACCOUNT_NODES_PENDING": "Аккаунт создан, серверы ещё готовят доступ. Продолжите этот же сеанс позже: второй аккаунт не создаётся.",
    "ACCOUNT_PAIRING_PENDING": "Роутер установлен, подтверждение привязки ещё ожидается. Сохранены данные для проверки и продолжения.",
    "FIRST_SSH_UNLOCK_REQUIRES_REVIEWED_MAC_STATION": "Первое включение SSH из мастера сейчас проверено только на Mac.",
    "MANUAL_PROFILE_NOT_FOUND": "Точный VPN-профиль не найден. Проверьте его имя в админке; другой профиль автоматически не выбирается.",
    "MANUAL_PROFILE_IN_USE": "Этот VPN-профиль уже занят другим роутером. Сначала проверьте его привязку в админке.",
    "MANUAL_PROFILE_INACTIVE": "Выбранный VPN-профиль не активен. Проверьте его состояние в админке.",
    "MANUAL_PROFILE_SUBSCRIPTION_MISMATCH": "Роутер ещё не подтвердил выбранный VPN-профиль. Готовность не отмечена; повторите проверку этого же сеанса.",
    "COMPLETE_XIAOMI_INITIAL_SETUP_FIRST": "Сначала завершите настройку Xiaomi в браузере по адресу http://192.168.31.1, затем снова запустите мастер.",
    "SSH_UNLOCK_FAILED": "Не удалось включить SSH. Проверьте текущий пароль панели Xiaomi и доступ Python к локальной сети. Запись прошивки ещё не запускалась.",
}


class Console:
    def say(self, text):
        print(text, flush=True)

    def ask(self, text, default=""):
        value = input(text + (" [" + default + "]" if default else "") + ": ").strip()
        return value or default

    def secret(self, text):
        return getpass.getpass(text + ": ")

    def pause(self, text):
        input(text + " Затем нажмите Enter.")

    def reveal(self, path):
        if sys.platform == "darwin":
            try:
                subprocess.run(["open", "-R", str(path)], capture_output=True, timeout=10)
            except (OSError, subprocess.SubprocessError):
                pass

    def choose(self, text, choices):
        self.say(text)
        for index, (_, label) in enumerate(choices, 1):
            self.say(str(index) + ". " + label)
        while True:
            value = self.ask("Номер варианта", "1")
            if value.isdigit() and 1 <= int(value) <= len(choices):
                return choices[int(value) - 1][0]
            self.say("Введите номер из списка.")


def write_card(path, text):
    path = Path(path)
    private.directory(path.parent)
    if path.is_symlink():
        raise StationError("PRIVATE_PATH_SYMLINK")
    descriptor, name = tempfile.mkstemp(prefix=".access-", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            private.protect(temporary)
            stream.write(text); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)
        private.protect(path)
    finally:
        temporary.unlink(missing_ok=True)


def card_text(state, credentials, result=None):
    result = result or {}
    completed = state.get("complete") is True
    lines = ["TeaVPN — карточка роутера", "", "Статус: " + ("Установка и вход проверены" if completed else "ПОДГОТОВКА — готовность ещё не подтверждена"),
             "Номер устройства: " + state["router_id"], "Модель: Xiaomi AX3000T RD23", "",
             "Сеть Wi-Fi: " + credentials["ssid"], "Пароль Wi-Fi: " + credentials["psk"],
             "Панель: http://192.168.32.1/teavpn/", "Логин панели / SSH: root",
             "Пароль панели / SSH: " + credentials["root_password"], "", "Сайт: https://vpntea.store"]
    if state["account_mode"] == "unbound":
        lines.append("Аккаунт TeaVPN: не привязан")
    elif state["account_mode"] == "manual":
        lines.append("VPN-профиль из админки: " + state["manual_profile_name"])
        profile_id = result.get("profile_id") or state.get("manual_profile_id")
        if profile_id:
            lines.append("Номер VPN-профиля: " + profile_id)
        lines.append("Аккаунт пользователя: не создавался; email и пароль не требуются")
        lines.append("Привязка профиля: " + ("подтверждена" if result.get("paired") else "ещё не подтверждена"))
    else:
        lines.append("Аккаунт TeaVPN: " + state["email"])
        if state["account_mode"] == "new":
            lines.append("Пароль нового аккаунта: " + credentials["account_password"])
            lines.append("Выбранный доступ: " + SUBSCRIPTIONS[state["subscription"]]["label"])
        else:
            lines.append("Пароль существующего аккаунта: не изменялся и не сохранялся")
        lines.append("Привязка: " + ("подтверждена" if result.get("paired") else "ещё не подтверждена"))
    label = result.get("subscription", {}).get("label")
    if label:
        lines.append("Доступ на роутере: " + str(label))
    lines.extend(["VPN: выключен после подготовки; включается владельцем в панели при доступном профиле." if state["account_mode"] == "manual" else
                  "VPN: выключен после подготовки; включается владельцем в панели при доступной подписке.",
                  "", "Карточка содержит личные пароли. Храните её у владельца устройства.", ""])
    return "\n".join(lines)


def default_interface(ip):
    """Read only the route to the explicit target, never scan for other boxes."""
    network.private_ip(ip)
    if sys.platform == "darwin":
        raw = network.run(["route", "-n", "get", ip])
        match = re.search(r"^\s*interface:\s*(en[0-9]+)\s*$", raw, re.M)
        return match[1] if match else "en0"
    return "Wi-Fi"


class Installer:
    def __init__(self, home, console=None, adapter=steps, finalize=finalize_account, builder_dir=None):
        self.home = private.directory(home)
        self.io = console or Console()
        self.adapter = adapter
        self.finalize = finalize
        self.builder_dir = builder_dir
        self.path = self.home / "wizard.json"
        self.card = self.home / "ACCESS.txt"

    def save(self, state):
        private.write_json(self.path, state)

    def collect(self):
        io = self.io
        io.say("TeaVPN — новый роутер\n\nПоддерживается Xiaomi AX3000T RD23 / MediaTek, MiWiFi 1.0.90.")
        io.say("Подключите интернет-кабель к новому роутеру, включите питание и подключите компьютер к его заводскому Wi-Fi.")
        io.say("Откройте http://192.168.31.1, завершите настройку Xiaomi: Router mode → Dynamic IP (DHCP). Запомните заданный пароль панели Xiaomi.")
        io.pause("После заводской настройки подключитесь к Wi-Fi именно нового роутера")
        ip = io.ask("Адрес нового роутера", "192.168.31.1")
        network.private_ip(ip)
        transport = io.choose("Как компьютер подключён к новому роутеру?", [("wifi", "По Wi-Fi"), ("ethernet", "Кабелем")])
        interface = io.ask("Сетевой интерфейс компьютера", default_interface(ip))
        router_id = "RD23-" + secrets.token_hex(6)
        target = {"ip": ip, "interface": interface, "transport": transport, "isolation_id": "new-" + router_id[-8:]}
        config = {"targets": {router_id: target}}
        readiness.local_targets(config)
        identity = self.adapter.detect(self.home, config, router_id)
        if identity.get("initialized") is False:
            raise StationError("COMPLETE_XIAOMI_INITIAL_SETUP_FIRST")
        io.say("Обнаружен новый RD23: " + str(identity.get("serial") or identity.get("mac") or router_id))
        validators = factory.source_module("wifi_profile")
        def setting(label, validator, secret=False, generated=False):
            while True:
                value = io.secret(label + (" (Enter — сгенерировать)" if generated else "")) if secret else io.ask(label, "TeaVPN-" + router_id[-8:])
                if secret and not value and generated:
                    value = secrets.token_urlsafe(18)
                try:
                    validator(value)
                    if secret and not generated:
                        if io.secret("Повторите пароль") != value:
                            io.say("Пароли отличаются."); continue
                    return value
                except ValueError:
                    io.say("Не подходит. Имя Wi-Fi: до 32 байт; пароль Wi-Fi: 8–63 символа, пароль панели: 12–128. Пароли — печатные латинские символы без пробелов по краям.")
        ssid = setting("Новое имя Wi-Fi", validators.validate_ssid)
        psk = setting("Новый пароль Wi-Fi", validators.validate_psk, secret=True)
        root_password = setting("Новый пароль панели", validators.validate_root_password, secret=True)
        mode = io.choose("Аккаунт TeaVPN", [("unbound", "Без привязки — владелец подключит аккаунт позже"),
                                              ("existing", "Привязать к существующему аккаунту"), ("new", "Создать новый аккаунт и выбрать доступ"),
                                              ("manual", "Существующий VPN-профиль из админки (например TeaFather)")])
        state = {"version": 1, "router_id": router_id, "config": config, "account_mode": mode,
                 "phase": "configured", "email": "", "account_name": "", "subscription": "max_unpaid",
                 "operation_id": str(uuid.uuid4()), "complete": False, "created_at": datetime.now(timezone.utc).isoformat()}
        account_password = ""
        if mode == "manual":
            state["subscription"] = ""
            state["manual_profile_id"] = ""
            while True:
                name = io.ask("Точное имя VPN-профиля в админке", "TeaFather")
                try:
                    state["manual_profile_name"] = validate_profile_name(name)
                    break
                except StationError:
                    io.say("Укажите точное имя профиля: 1–96 символов, без управляющих символов и пробелов по краям.")
        elif mode != "unbound":
            while True:
                email = io.ask("Email аккаунта TeaVPN").lower()
                if re.fullmatch(r"[^\s@\x00-\x1f\x7f]+@[^\s@\x00-\x1f\x7f]+\.[^\s@\x00-\x1f\x7f]+", email) and len(email.encode()) <= 254:
                    state["email"] = email; break
                io.say("Введите корректный email.")
            if mode == "new":
                while True:
                    name = io.ask("Имя владельца аккаунта", "Владелец роутера")
                    if 2 <= len(name) <= 100 and not any(ord(c) < 32 or ord(c) == 127 for c in name):
                        state["account_name"] = name; break
                    io.say("Нужно имя длиной 2–100 символов.")
                state["subscription"] = io.choose("Доступ нового аккаунта", [(key, value["label"]) for key, value in SUBSCRIPTIONS.items()])
                while True:
                    account_password = io.secret("Пароль НОВОГО аккаунта (Enter — сгенерировать)") or secrets.token_urlsafe(18)
                    if 12 <= len(account_password) and len(account_password.encode()) <= 72 and not any(ord(c) < 32 or ord(c) == 127 for c in account_password):
                        break
                    io.say("Пароль аккаунта: минимум 12 символов и максимум 72 байта, без управляющих символов.")
        credentials = {"ssid": ssid, "psk": psk, "root_password": root_password, "account_password": account_password}
        # Only the requested NEW router credentials persist. Factory password,
        # existing customer password and operator credentials never do.
        private.write_json(self.home / "new-credentials.json", credentials)
        self.save(state)
        write_card(self.card, card_text(state, credentials))
        return state, credentials

    def confirm_fingerprint(self, router_id, phase, fingerprint):
        self.io.say("Новый SSH-ключ этого роутера (" + phase + "): " + fingerprint)
        return self.io.ask("Сверьте ключ устройства и вставьте полный отпечаток SHA256")

    def reconnect(self, state, credentials, phase):
        if phase == "verify":
            self.io.say("Перед продолжением проверим именно этот роутер по его сохранённому ключу и личному профилю.")
        else:
            self.io.say("Роутер перезагружается. Подождите 3–5 минут; питание оставьте подключённым.")
        self.io.say("После появления сети выберите Wi-Fi «" + credentials["ssid"] + "». Пароль вы задали; он также записан в " + str(self.card))
        self.io.pause("Подключитесь к новой сети и дождитесь адреса компьютера 192.168.32.x")
        target = dict(state["config"]["targets"][state["router_id"]], ip="192.168.32.1")
        network.audit(target)

    def account_plan(self, state, credentials):
        mode = state["account_mode"]
        password = credentials["account_password"] if mode == "new" else self.io.secret("Пароль существующего аккаунта TeaVPN") if mode == "existing" else ""
        admin_username = admin_password = ""
        if mode in ("new", "manual"):
            self.io.say("Новый доступ выдаётся оператором TeaVPN. Платёж или покупка этим действием не создаются." if mode == "new" else
                        "Существующий VPN-профиль привязывает владелец админки TeaVPN. Аккаунт пользователя и покупка не создаются.")
            admin_username = self.io.ask("Логин администратора TeaVPN")
            admin_password = self.io.secret("Пароль администратора TeaVPN")
        return AccountPlan(mode=mode, email=state["email"], name=state["account_name"], password=password,
                           subscription=state["subscription"], admin_username=admin_username, admin_password=admin_password,
                           operation_id=state["operation_id"], reason="Подготовка роутера " + state["router_id"],
                           profile_name=state.get("manual_profile_name", ""), client_id=state.get("manual_profile_id", "")).validate()

    def choose_client(self, clients):
        choices = [(item["id"], str(item.get("name") or item.get("label") or item["id"]) + " — " + str(item.get("status", "")) + " · " + item["id"]) for item in clients]
        return self.io.choose("Выберите нужный VPN-профиль или доступ", choices)

    def remember_manual_profile(self, state, selected):
        if (selected.get("profile_name") != state.get("manual_profile_name")
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", str(selected.get("profile_id", "")))
                or (state.get("manual_profile_id") and state["manual_profile_id"] != selected["profile_id"])):
            raise StationError("MANUAL_PROFILE_SELECTION_CHANGED")
        state["manual_profile_id"] = selected["profile_id"]
        self.save(state)

    def _verify_initial(self, context, password):
        """Resolve a lost first-stage acknowledgement by READING the new boot.

        This never clears/repeats an earlier write. The independent final phase
        may start only if that exact unit and profile actually booted initramfs.
        """
        target = dict(context["target"], ip=context["lan_ip"])
        route = network.audit(target)
        pin = context["unit"].get("initial_fingerprint")
        if not pin:
            raise StationError("UNIT_PHASE_SSH_PIN_REQUIRED")
        ssh = self.adapter.credential_connector(password)(route, pin)
        try:
            ssh.authenticate()
            raw = ssh.command("cat /proc/mtd")
            ssh.command("set -eu\n" + factory.final_guards(context, raw))
            if network.audit(target) != route:
                raise StationError("LOCAL_ROUTE_CHANGED")
            context["unit"]["initial_boot_verified"] = True
            factory.save_unit(context)
        finally:
            ssh.close()

    def run(self):
        factory.operator_terminal()
        if self.path.exists():
            state = private.read_json(self.path)
            if state.get("version") != 1:
                raise StationError("WIZARD_STATE_INVALID")
            credentials = private.read_json(self.home / "new-credentials.json")
            if state.get("complete"):
                write_card(self.card, card_text(state, credentials, state.get("account_result", {})))
                self.io.say("Этот роутер уже подготовлен. Карточка: " + str(self.card))
                if hasattr(self.io, "reveal"):
                    self.io.reveal(self.card)
                return state
            self.io.say("Продолжаем подготовку устройства " + state["router_id"] + ". Выполненные записи не повторяются.")
        else:
            state, credentials = self.collect()
        config, router_id = state["config"], state["router_id"]
        context = factory.workspace_unit(self.home, config, router_id)
        unit = context["unit"]
        initial_reconnected = final_reconnected = False
        if not unit.get("initial_attempt"):
            self.io.say("1/6 Проверяем сборщик прошивки. Откройте Docker и дождитесь его готовности.")
            self.adapter.ensure_builder(self.builder_dir)
            self.adapter.detect(self.home, config, router_id)
            if not unit.get("factory_fingerprint"):
                self.io.say("2/6 Включаем SSH. Прошивка на этом этапе ещё не записывается.")
                web_password = self.io.secret("ТЕКУЩИЙ пароль панели Xiaomi, заданный при заводской настройке")
                try:
                    unlocked = self.adapter.enable_ssh(self.home, config, router_id, web_password)
                except StationError as error:
                    if error.code == "LOCAL_INSTALLER_COMMAND_FAILED":
                        raise StationError("SSH_UNLOCK_FAILED") from None
                    raise
                web_password = None
                factory.trust(self.home, config, router_id, confirm_fingerprint=self.confirm_fingerprint)
                stock_password = unlocked["root_password"]
            else:
                stock_password = self.io.secret("Текущий пароль root заводской системы (после включения SSH мастером: root)")
            unit = factory.workspace_unit(self.home, config, router_id)["unit"]
            if not unit.get("backup_dir"):
                self.io.say("3/6 Сохраняем и проверяем все 13 разделов этого роутера.")
                factory.backup(self.home, config, router_id, connector=self.adapter.credential_connector(stock_password))
            unit = factory.workspace_unit(self.home, config, router_id)["unit"]
            if not unit.get("profile_id"):
                factory.create_profile(self.home, config, router_id, ssid=credentials["ssid"], psk=credentials["psk"], root_password=credentials["root_password"])
            self.io.say("4/6 Собираем персональную прошивку с вашими настройками. Это может занять несколько минут.")
            context = self.adapter.build_profile(self.home, config, router_id, self.builder_dir)
            self.io.say("5/6 Первая установка. Введите подтверждение, которое покажет установщик.")
            factory.install(context, "initial", connector=self.adapter.credential_connector(stock_password))
            stock_password = None
            state["phase"] = "initial_scheduled"; self.save(state)
            self.reconnect(state, credentials, "initial")
            initial_reconnected = True
        context = factory.plan(self.home, config, router_id)
        unit = context["unit"]
        if not unit.get("final_attempt"):
            if not initial_reconnected:
                self.reconnect(state, credentials, "initial")
            if not unit.get("initial_fingerprint"):
                factory.trust(self.home, config, router_id, initial=True, confirm_fingerprint=self.confirm_fingerprint)
            context = factory.plan(self.home, config, router_id)
            self._verify_initial(context, credentials["root_password"])
            self.io.say("6/6 Устанавливаем TeaVPN. Введите подтверждение для финальной записи.")
            factory.install(context, "final", connector=self.adapter.credential_connector(credentials["root_password"]))
            state["phase"] = "final_scheduled"; self.save(state)
            self.reconnect(state, credentials, "final")
            final_reconnected = True
        context = factory.plan(self.home, config, router_id)
        if not final_reconnected:
            self.reconnect(state, credentials, "verify" if context["unit"].get("final_boot_verified") else "final")
        # The cached flag records history, never the identity of the box which
        # happens to occupy this LAN IP during a later resumed invocation.
        factory.check_final(context, connector=self.adapter.credential_connector(credentials["root_password"]), confirm_fingerprint=self.confirm_fingerprint)
        state["phase"] = "firmware_verified"; self.save(state)
        self.io.say("Проверяем вход в панель и выбранный вариант аккаунта.")
        plan = self.account_plan(state, credentials)
        if plan.mode == "new":
            self.io.say("Будет создан аккаунт " + plan.email + ", доступ: " + SUBSCRIPTIONS[plan.subscription]["label"])
            if self.io.ask("Для создания аккаунта и выдачи доступа введите СОЗДАТЬ") != "СОЗДАТЬ":
                raise StationError("ACCOUNT_CREATION_NOT_CONFIRMED")
        options = {"choose_client": self.choose_client}
        if plan.mode == "manual":
            options["remember_profile"] = lambda selected: self.remember_manual_profile(state, selected)
        result = self.finalize(plan, credentials["root_password"], **options)
        expected_pairing = plan.mode != "unbound"
        if (not isinstance(result, dict) or result.get("paired") is not expected_pairing
                or result.get("vpn_enabled") is not False or result.get("mode") != plan.mode
                or (plan.mode in ("existing", "new") and result.get("email") != plan.email)
                or (plan.mode == "manual" and (result.get("profile_name") != plan.profile_name
                    or not state.get("manual_profile_id") or result.get("profile_id") != state["manual_profile_id"]
                    or result.get("source") != "existing_manual_profile"))):
            raise StationError("ACCOUNT_COMPLETION_NOT_CONFIRMED")
        state.update(phase="complete", complete=True, account_result=result, completed_at=datetime.now(timezone.utc).isoformat())
        # A missing final card must not be recorded as a completed handoff.
        write_card(self.card, card_text(state, credentials, result))
        self.save(state)
        self.io.say("\nГотово: прошивка, персональный профиль и вход в панель подтверждены. VPN оставлен выключенным.")
        self.io.say("Панель: http://192.168.32.1/teavpn/\nКарточка с паролями: " + str(self.card))
        if hasattr(self.io, "reveal"):
            self.io.reveal(self.card)
        return state


def choose_home(args):
    factory.operator_terminal()
    root = private.default_home() / "installations"
    home = args.home
    if home is None and not args.new and root.exists():
        pending = []
        for entry in sorted(root.glob('*/wizard.json'), reverse=True):
            if not entry.is_symlink():
                record = private.read_json(entry)
                if record.get('complete') is not True:
                    pending.append(entry.parent)
        if pending:
            console = Console()
            action = console.choose("Есть незавершённая установка. Что сделать?", [("resume", "Продолжить последнюю"), ("new", "Подготовить другой новый роутер")])
            if action == "resume":
                home = pending[0]
    return home or root / (datetime.now().strftime("%Y%m%d-%H%M%S") + '-' + secrets.token_hex(2))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Пошаговая установка TeaVPN на новый RD23; пароли вводятся только в локальном окне.")
    parser.add_argument("--home", type=Path, help="Приватная папка конкретной установки; тот же путь продолжает её")
    parser.add_argument("--builder-dir", type=Path)
    parser.add_argument("--new", action="store_true", help="Начать подготовку другого роутера")
    args = parser.parse_args(argv)
    if sys.platform != "darwin":
        print("Полный мастер первого запуска сейчас рассчитан на macOS со сборщиком. В Windows доступен station.py factory для личной сборки с Mac.")
        return 2
    try:
        home = choose_home(args)
        print("Папка установки: " + str(home))
        Installer(home, builder_dir=args.builder_dir).run()
        return 0
    except KeyboardInterrupt:
        print("Остановлено. Данные сохранены. Повторная запись не запускается автоматически.")
    except StationError as error:
        print(ERRORS.get(error.code, "Мастер остановился на проверке: " + error.code))
    except (EOFError, OSError, ValueError, KeyError, subprocess.SubprocessError):
        print("Подготовка не завершена. Приватные файлы сохранены; готовность устройства не подтверждена.")
    except Exception:
        print("Установщик остановился. Подробности с паролями не выводятся; запись автоматически не повторяется.")
    print("Чтобы продолжить, снова откройте Install-New-Router.command и выберите незавершённую установку.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
