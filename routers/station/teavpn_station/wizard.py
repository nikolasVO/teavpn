"""Human-run, resumable installation of one new RD23. No cloud-triggered flash."""
from __future__ import annotations

import argparse
import base64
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
import unicodedata
import uuid

from . import StationError
from . import factory, installer_steps as steps, network, private, readiness
from .provisioning import (AccountPlan, SUBSCRIPTIONS, ACTIVE_SUBSCRIPTION_STATUSES,
                           SITE_ORIGIN, finalize_account, profile_name as validate_profile_name)

TELEGRAM_TARGET = Path(__file__).resolve().parents[2] / "firmware" / "artifacts" / "install-target-account.json"

ERRORS = {
    "MANAGEMENT_ADMIN_REQUIRED": "Для подключения обслуживания нужен вход администратора TeaVPN с правами superadmin.",
    "MANAGEMENT_RUNTIME_REQUIRED": "Нужна актуальная прошивка с удалённым управлением. Готовность к выдаче не подтверждена.",
    "MANAGEMENT_BINDING_MISMATCH": "Удалённое управление относится к другой карточке. Существующий ключ не заменён; проверьте этот роутер.",
    "MANAGEMENT_CHECK_PENDING": "Роутер ещё не выполнил удалённую диагностику. Сеанс сохранён: продолжите его, не повторяя прошивку.",
    "MANAGEMENT_CHECK_FAILED": "Удалённая диагностика завершилась ошибкой. Готовность к выдаче не подтверждена.",
    "FINAL_TRANSFER_RECOVERY_REQUIRES_REVIEW": "Предыдущую передачу образа нельзя безопасно повторить автоматически: есть признаки запуска записи или непроверенные файлы. Сеанс сохранён; нужна проверка этого роутера.",
    "FINAL_BOOT_NOT_CONFIRMED": "Финальная система TeaVPN ещё не подтверждена. Возможно, роутер остался в промежуточном OpenWrt; другой сеанс и повторную первую запись не запускайте.",
    "VPN_ON_NOT_CONFIRMED": "Подписка подтверждена, но включение VPN ещё не подтверждено. Обычный интернет доступен через tea_5 и tea_2.4; повторите проверку этого же сеанса.",
    "FACTORY_RD23_1_0_90_REQUIRED": "Нужен Xiaomi AX3000T RD23 с заводской версией 1.0.90. Другая модель или версия не прошивается этим мастером.",
    "DIRECT_ISOLATED_LAN_REQUIRED": "Подключите компьютер прямо к новому роутеру и выключите VPN на компьютере. Затем запустите мастер ещё раз.",
    "LOCAL_NETWORK_INSPECTION_FAILED": "Не удалось проверить подключение. Подключитесь к новому роутеру и повторите запуск.",
    "NETWORK_RECONNECT_CANCELLED": "Проверка сети остановлена. Сеанс сохранён; его можно продолжить после подключения к новому роутеру.",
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
    "LOCAL_HOSTKEY_CONFIRMATION_MISSING": "Подтверждение SSH-ключа отменено. Для продолжения своего сеанса запустите мастер снова; при первом доверии достаточно Enter.",
    "SSH_UNLOCK_RECEIPT_MISMATCH": "SSH-ключ или данные роутера отличаются от сохранённого этапа. Проверьте, к какому роутеру подключён Mac; повторное включение SSH не запускалось.",
    "TELEGRAM_ACCOUNT_PIN_REQUIRED": "Для этого Telegram ID ещё не подготовлена проверенная привязка к аккаунту TeaVPN. Нужна проверка аккаунта оператором; прошивка не запускалась.",
    "TELEGRAM_ID_INVALID": "Укажите числовой Telegram ID без пробелов и знака @.",
    "TELEGRAM_ACCOUNT_SELECTION_CHANGED": "Аккаунт Telegram, профиль или устройство не совпали с сохранённым сеансом. Готовность не подтверждена; другой аккаунт автоматически не выбирается.",
    "TELEGRAM_ACCOUNT_MISMATCH": "Вход выполнен в другой аккаунт. Подтвердите вход именно из Telegram, чей ID указан в мастере.",
    "TELEGRAM_LOGIN_EXPIRED": "Время подтверждения Telegram истекло. Запустите этот же сеанс ещё раз; прошивка не повторяется.",
    "TELEGRAM_LOGIN_EXPIRED_OR_DENIED": "Подтверждение Telegram отменено или истекло. Запустите этот же сеанс ещё раз; прошивка не повторяется.",
    "TELEGRAM_LOGIN_DENIED": "Вход через Telegram отклонён. Подтвердите вход в своём Telegram при следующем запуске этого же сеанса.",
    "TELEGRAM_CURRENT_SESSION_UNCONFIRMED": "Не удалось подтвердить временный вход Telegram. Готовность не отмечена; повторите этот же сеанс.",
    "ROUTER_BINDING_OWNER_MISMATCH": "Этот роутер привязан к другому аккаунту или профилю. Мастер не будет заменять существующую привязку.",
    "OWNER_ADMIN_REQUIRED": "Для привязки к аккаунту клиента войдите под своей учётной записью оператора с правами superadmin TeaVPN. Telegram оператора может отличаться от Telegram владельца роутера; вход клиента не требуется.",
    "OPERATOR_ACCOUNT_RESPONSE_INVALID": "Не удалось подтвердить аккаунт клиента по Telegram ID. Привязка не выполнена.",
    "ACCOUNT_NO_ROUTER_SLOT": "У аккаунта нет доступного VPN-профиля для роутера. Выберите или выдайте доступ в админке.",
    "ACCOUNT_SLOT_UNAVAILABLE": "Выбранный профиль недоступен для этого роутера. Существующая привязка не заменяется.",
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

    def open(self, url):
        """Open an already validated approval URL without shell interpolation."""
        if sys.platform == "darwin":
            try:
                subprocess.run(["open", url], capture_output=True, timeout=10)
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


def telegram_id(value):
    if (not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", value)
            or int(value) >= 2**52):
        raise StationError("TELEGRAM_ID_INVALID")
    return value


def canonical_uuid(value):
    if not isinstance(value, str):
        return False
    try:
        return str(uuid.UUID(value)) == value
    except (ValueError, AttributeError):
        return False


def public_identity_text(value, maximum=160):
    if (not isinstance(value, str) or len(value) > maximum or value != value.strip()
            or any(unicodedata.category(c).startswith("C") or c in "\u2028\u2029" for c in value)):
        raise StationError("TELEGRAM_ACCOUNT_SELECTION_CHANGED")
    return value


def telegram_target():
    """Read operator-verified identity pins; never manufacture a login proof."""
    try:
        path = factory.private_file(TELEGRAM_TARGET)
        value = private.read_json(path)
        if (set(value) != {"version", "telegram_id", "user_id", "name", "profile_id", "verified_at"}
                or type(value.get("version")) is not int or value["version"] != 1 or not canonical_uuid(value.get("user_id"))
                or not isinstance(value.get("profile_id"), str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", value["profile_id"])
                or not isinstance(value.get("verified_at"), str)):
            raise ValueError()
        telegram_id(value["telegram_id"])
        public_identity_text(value["name"])
        if datetime.fromisoformat(value["verified_at"].replace("Z", "+00:00")).tzinfo is None:
            raise ValueError()
        return value
    except (OSError, ValueError, KeyError, StationError):
        raise StationError("TELEGRAM_ACCOUNT_PIN_REQUIRED") from None


def card_text(state, credentials, result=None):
    result = result or {}
    completed = state.get("complete") is True
    lines = ["TeaVPN — карточка роутера", "", "Статус: " + ("Установка и вход проверены" if completed else "ПОДГОТОВКА — готовность ещё не подтверждена"),
             "Номер устройства: " + state["router_id"], "Модель: Xiaomi AX3000T RD23", "",
             "Сеть Wi-Fi: " + credentials["ssid"], "Пароль Wi-Fi: " + (credentials["psk"] or "без пароля — открытая сеть"),
             "5 ГГц с VPN: " + credentials["ssid"], "5 ГГц без VPN: tea_5", "2,4 ГГц без VPN: tea_2.4",
             "Панель: http://" + state.get("management_ip", "192.168.32.1") + "/teavpn/", "Логин панели / SSH: root",
             "Панель из сети с VPN: http://" + state.get("vpn_management_ip", "192.168.33.1") + "/teavpn/",
             "Пароль панели / SSH: " + credentials["root_password"], "", "Сайт: " + state.get("website_url", SITE_ORIGIN)]
    if state["account_mode"] == "unbound":
        lines.append("Аккаунт TeaVPN: не привязан")
    elif state["account_mode"] == "manual":
        lines.append("VPN-профиль из админки: " + state["manual_profile_name"])
        profile_id = result.get("profile_id") or state.get("manual_profile_id")
        if profile_id:
            lines.append("Номер VPN-профиля: " + profile_id)
        lines.append("Аккаунт пользователя: не создавался; email и пароль не требуются")
        lines.append("Привязка профиля: " + ("подтверждена" if result.get("paired") else "ещё не подтверждена"))
    elif state["account_mode"] in ("telegram", "operator"):
        lines.append("Аккаунт TeaVPN: " + ("привязан администратором" if state["account_mode"] == "operator" else "вход через Telegram"))
        lines.append("Telegram ID: " + state["telegram_id"])
        if result.get("paired"):
            if result.get("username"):
                lines.append("Проверенный Telegram username: @" + result["username"])
            if result.get("user_name"):
                lines.append("Проверенное имя: " + result["user_name"])
            lines.append("Номер аккаунта TeaVPN: " + result["user_id"])
            lines.append("Номер VPN-профиля: " + result["client_id"])
        lines.append("Email, пароль Telegram и пароль аккаунта не запрашивались")
        lines.append("Привязка: " + ("подтверждена" if result.get("paired") else "ещё не подтверждена"))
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
    lines.append("Удалённое обслуживание: " + ("подключено и проверено" if state.get("management", {}).get("verified") else "ещё не проверено"))
    lines.extend(["VPN: включён для сети " + credentials["ssid"] + "." if result.get("vpn_enabled") is True else
                  "VPN: доступ ещё не активирован; подключайтесь к tea_5 или tea_2.4 для обычного интернета.",
                  "Обычный интернет в tea_5 и tea_2.4 работает независимо от VPN-подписки.",
                  "", "Карточка содержит личные пароли. Храните её у владельца устройства.", ""])
    return "\n".join(lines)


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

    def select_target(self):
        try:
            targets = network.connected_router_targets()
        except StationError:
            targets = []
        matches = []
        for target in targets:
            try:
                route = network.audit(target)
                identity = readiness.factory_identity(target, route)
            except StationError:
                continue
            if identity:
                matches.append((target, identity))
        if len(matches) == 1:
            target = matches[0][0]
        elif matches:
            choices = [(str(index), str(identity.get("serial") or identity.get("mac") or "RD23") +
                        " — " + item["ip"] + " / " + item["interface"])
                       for index, (item, identity) in enumerate(matches)]
            selected = self.io.choose("Обнаружено несколько новых роутеров. Выберите нужный по наклейке", choices)
            target = matches[int(selected)][0]
        else:
            self.io.say("Не удалось автоматически найти новый RD23. Подключитесь прямо к нему; при необходимости укажите текущий адрес панели Xiaomi.")
            target = network.router_target(self.io.ask("Адрес панели Xiaomi", "192.168.31.1"))
        self.io.say("Подключение: " + target["ip"] + " / " + target["interface"] +
                    (" / Wi-Fi" if target["transport"] == "wifi" else " / кабель"))
        return target

    def collect(self):
        io = self.io
        io.say("TeaVPN — новый роутер\n\nПоддерживается Xiaomi AX3000T RD23 / MediaTek, MiWiFi 1.0.90.")
        io.say("Подключите интернет-кабель к новому роутеру, включите питание и подключите компьютер к его заводскому Wi-Fi.")
        io.say("Откройте http://192.168.31.1, завершите настройку Xiaomi: Router mode → Dynamic IP (DHCP). Запомните заданный пароль панели Xiaomi.")
        io.pause("После заводской настройки подключитесь к Wi-Fi именно нового роутера")
        target = self.select_target()
        router_id = "RD23-" + secrets.token_hex(6)
        target = dict(target, isolation_id="new-" + router_id[-8:])
        config = {"targets": {router_id: target}}
        readiness.local_targets(config)
        identity = self.adapter.detect(self.home, config, router_id)
        if identity.get("initialized") is False:
            raise StationError("COMPLETE_XIAOMI_INITIAL_SETUP_FIRST")
        io.say("Обнаружен новый RD23: " + str(identity.get("serial") or identity.get("mac") or router_id))
        validators = factory.source_module("wifi_profile")
        def setting(label, validator, secret=False, generated=False):
            while True:
                value = io.secret(label + (" (Enter — сгенерировать)" if generated else "")) if secret else io.ask(label, "teavpn_5")
                if secret and not value and generated:
                    value = secrets.token_urlsafe(18)
                try:
                    validator(value)
                    if secret and not generated:
                        if io.secret("Повторите пароль") != value:
                            io.say("Пароли отличаются."); continue
                    return value
                except ValueError:
                    io.say("Не подходит. Пароль Wi-Fi: 8–63 символа, пароль панели: 8–128. Подойдут цифры, латинские буквы и знаки; без пробелов по краям.")
        ssid = validators.DEFAULT_VPN_SSID
        io.say("Сеть Wi-Fi с VPN (5 ГГц): " + ssid + ". Имя можно изменить позже в панели.")
        io.say("Будут также созданы tea_5 (5 ГГц) и tea_2.4 (2,4 ГГц) с обычным интернетом без VPN. Пароль Wi-Fi общий при установке; сети можно перенастроить в панели.")
        wifi_mode = io.choose("Защита Wi-Fi", [("protected", "С паролем — от 8 до 63 символов"),
                                                ("open", "Без пароля — открытая сеть")])
        psk = setting("Новый пароль Wi-Fi (8–63 символа)", validators.validate_psk, secret=True) if wifi_mode == "protected" else ""
        root_password = setting("Новый пароль панели (8–128 символов)", validators.validate_root_password, secret=True)
        mode = io.choose("Аккаунт TeaVPN", [("unbound", "Без привязки — владелец подключит аккаунт позже"),
                                              ("existing", "Привязать к существующему аккаунту"), ("new", "Создать новый аккаунт и выбрать доступ"),
                                              ("manual", "Существующий VPN-профиль из админки (например TeaFather)"),
                                              ("telegram", "Мой аккаунт — вход через свой Telegram"),
                                              ("operator", "Аккаунт клиента — привязать как администратор")])
        state = {"version": 1, "router_id": router_id, "config": config, "account_mode": mode,
                 "phase": "configured", "email": "", "account_name": "", "subscription": "max_unpaid",
                 "operation_id": str(uuid.uuid4()), "complete": False, "created_at": datetime.now(timezone.utc).isoformat()}
        account_password = ""
        if mode == "operator":
            try:
                default_id = telegram_target()["telegram_id"]
            except StationError:
                default_id = ""
            while True:
                requested = io.ask("Telegram ID клиента — владельца аккаунта TeaVPN", default_id)
                try:
                    telegram_id(requested)
                    break
                except StationError:
                    io.say(ERRORS["TELEGRAM_ID_INVALID"])
            state.update(subscription="", telegram_id=requested, expected_user_id="", client_id="", expected_device_id="")
            io.say("Владелец роутера (клиент): Telegram ID " + requested + ".")
            io.say("Привязку подтвердит оператор своей учётной записью TeaVPN. Вход в Telegram клиента не требуется.")
        elif mode == "telegram":
            target = telegram_target()
            while True:
                requested = io.ask("Telegram ID владельца аккаунта TeaVPN", target["telegram_id"])
                try:
                    telegram_id(requested)
                    break
                except StationError:
                    io.say(ERRORS["TELEGRAM_ID_INVALID"])
            if requested != target["telegram_id"]:
                raise StationError("TELEGRAM_ACCOUNT_PIN_REQUIRED")
            state.update(subscription="", telegram_id=requested, expected_user_id=target["user_id"],
                         client_id=target["profile_id"], expected_device_id="")
            io.say("Будет привязан существующий аккаунт с Telegram ID " + requested + ". Подтвердите вход именно из этого Telegram; имя само по себе не подтверждает аккаунт.")
        elif mode == "manual":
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
        stages = {"factory": "заводская Xiaomi", "initial": "первый этап OpenWrt", "final": "TeaVPN"}
        if phase not in stages or not isinstance(fingerprint, str) or not re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", fingerprint):
            raise StationError("UNIT_SSH_FINGERPRINT_INVALID")
        digest = base64.b64decode(fingerprint[7:] + "=", validate=True)
        if len(digest) != 32 or base64.b64encode(digest).decode().rstrip("=") != fingerprint[7:]:
            raise StationError("UNIT_SSH_FINGERPRINT_INVALID")
        state = private.read_json(self.path)
        if state.get("router_id") != router_id:
            raise StationError("UNIT_IDENTITY_INVALID")
        context = factory.workspace_unit(self.home, state["config"], router_id)
        identity = context["unit"].get("factory_identity", {})
        if (identity.get("model") != "RD23" or identity.get("firmware_version") != "1.0.90"
                or not (identity.get("serial") or identity.get("mac"))):
            raise StationError("FACTORY_IDENTITY_REQUIRED")
        self.io.say("Роутер этого сеанса: Xiaomi AX3000T RD23, " + str(identity.get("serial") or identity["mac"]))
        self.io.say("Первое SSH-подключение: " + stages[phase] + ". Отпечаток: " + fingerprint)
        self.io.say("На наклейке SSH-отпечатка нет. После подтверждения сохраним этот ключ; следующие подключения будут проверяться автоматически.")
        answer = self.io.ask("Если подключены к своему роутеру, нажмите Enter. Для остановки введите СТОП")
        if answer not in ("", fingerprint):
            raise StationError("LOCAL_HOSTKEY_CONFIRMATION_MISSING")
        return fingerprint

    def confirm_install(self, router_id, phase, profile_id):
        """An explicit local Enter confirms only this already reviewed final write."""
        if phase != "final":
            return False
        state = private.read_json(self.path)
        if state.get("router_id") != router_id:
            raise StationError("UNIT_IDENTITY_INVALID")
        context = factory.workspace_unit(self.home, state["config"], router_id)
        if context["unit"].get("profile_id") != profile_id:
            raise StationError("UNIT_PROFILE_CONTEXT_REQUIRED")
        phrase = "INSTALL TEAVPN " + router_id
        self.io.say("Финальная запись TeaVPN: " + router_id + ", личный профиль " + profile_id + ". Питание не отключать.")
        answer = self.io.ask("Для записи нажмите Enter или введите " + phrase + ". Для отмены введите СТОП")
        return answer in ("", phrase)

    def reconnect(self, state, credentials, phase):
        if phase == "verify":
            self.io.say("Перед продолжением проверим именно этот роутер по его сохранённому ключу и личному профилю.")
        else:
            self.io.say("Роутер перезагружается. Подождите 3–5 минут; питание оставьте подключённым.")
        self.io.say("После появления сети выберите Wi-Fi «tea_5» (5 ГГц) или «tea_2.4» (2,4 ГГц). " +
                    ("Пароль вы задали; он также записан в " + str(self.card) if credentials["psk"] else "Это открытая сеть, пароль не нужен."))
        self.io.pause("Подключитесь к новой сети и дождитесь адреса компьютера 192.168.32.x")
        target = dict(state["config"]["targets"][state["router_id"]], ip="192.168.32.1")
        while True:
            try:
                network.audit(target)
                return
            except StationError as error:
                if error.code not in ("DIRECT_ISOLATED_LAN_REQUIRED", "LOCAL_NETWORK_INSPECTION_FAILED"):
                    raise
                self.io.say("Подключение пока не прошло проверку. Установка дальше не продолжается.")
                try:
                    details = network.diagnose(target)
                except StationError:
                    self.io.say("Не удалось прочитать текущий адрес и маршрут компьютера.")
                else:
                    addresses = ", ".join(value.split("/", 1)[0] for value in details["addresses"]) or "адрес ещё не получен"
                    self.io.say("Сейчас адрес компьютера на " + repr(details["interface"]) + ": " + addresses + ". Нужен адрес 192.168.32.x.")
                    if details["vpn_route"]:
                        self.io.say("Маршрут к роутеру идёт через VPN или туннель " + repr(details["route_interface"]) + ". Выключите VPN на компьютере.")
                    elif details["indirect_route"]:
                        self.io.say("Маршрут к роутеру сейчас не проходит напрямую через выбранное подключение.")
                if target.get("transport") == "wifi":
                    self.io.say("В меню Wi-Fi выберите «tea_5» или «tea_2.4» и дождитесь получения адреса 192.168.32.x. Сеть «" + credentials["ssid"] + "» использует другой адрес панели: 192.168.33.1.")
                else:
                    self.io.say("Подключите компьютер кабелем к LAN-порту нового роутера и дождитесь адреса 192.168.32.x.")
                if self.io.ask("Исправьте подключение и нажмите Enter для повторной проверки. Для выхода введите СТОП"):
                    raise StationError("NETWORK_RECONNECT_CANCELLED") from None

    def account_plan(self, state, credentials):
        mode = state["account_mode"]
        if mode == "telegram":
            method = self.io.choose("Как привязать аккаунт Telegram " + state["telegram_id"] + "?", [
                ("operator", "Как администратор — без доступа к Telegram клиента"),
                ("telegram", "Как владелец — подтвержу вход в свой Telegram")])
            if method == "operator":
                mode = state["account_mode"] = "operator"
                self.save(state)
        password = credentials["account_password"] if mode == "new" else self.io.secret("Пароль существующего аккаунта TeaVPN") if mode == "existing" else ""
        admin_username = admin_password = ""
        if mode in ("new", "manual"):
            self.io.say("Новый доступ выдаётся оператором TeaVPN. Платёж или покупка этим действием не создаются." if mode == "new" else
                        "Существующий VPN-профиль привязывает владелец админки TeaVPN. Аккаунт пользователя и покупка не создаются.")
            admin_username = self.io.ask("Логин администратора TeaVPN")
            admin_password = self.io.secret("Пароль администратора TeaVPN")
        fields = {}
        if mode in ("telegram", "operator"):
            fields = {"telegram_id": state.get("telegram_id", ""), "expected_user_id": state.get("expected_user_id", ""),
                      "expected_device_id": state.get("expected_device_id", "")}
            if mode == "telegram":
                self.io.say("Подтверждаем вход: Telegram ID " + fields["telegram_id"] + ". Нужен именно этот аккаунт Telegram; пароли не требуются.")
            else:
                self.io.say("Владелец роутера (клиент): Telegram ID " + fields["telegram_id"] + ".")
                self.io.say("Войдите в свой Telegram оператора с правами superadmin; его ID может отличаться от ID клиента. Вход в Telegram клиента не требуется.")
                method = self.io.choose("Вход администратора TeaVPN", [
                    ("telegram", "Через свой Telegram администратора"),
                    ("password", "По логину и паролю администратора")])
                fields["admin_auth"] = method
                if method == "password":
                    admin_username = self.io.ask("Логин администратора TeaVPN")
                    admin_password = self.io.secret("Пароль администратора TeaVPN")
        return AccountPlan(mode=mode, email=state["email"], name=state["account_name"], password=password,
                           subscription=state["subscription"], admin_username=admin_username, admin_password=admin_password,
                           operation_id=state["operation_id"], reason="Подготовка роутера " + state["router_id"],
                           profile_name=state.get("manual_profile_name", ""),
                           client_id=state.get("client_id", "") if mode in ("telegram", "operator") else state.get("manual_profile_id", ""), **fields).validate()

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

    def telegram_notify(self, challenge):
        # The login client validates the exact origin/path before notifying us.
        # Validate once more before handing a link to an external application.
        from .telegram_login import validate_verification_url
        if (not isinstance(challenge, dict) or not isinstance(challenge.get("user_code"), str)
                or not re.fullmatch(r"[A-F0-9]{4}-[A-F0-9]{4}", challenge["user_code"])):
            raise StationError("TELEGRAM_LOGIN_RESPONSE_INVALID")
        url = validate_verification_url(SITE_ORIGIN, challenge.get("verification_url"), challenge.get("request_id"))
        self.io.say("Подтвердите вход через Telegram в открывшемся браузере. Код этого запроса: " + challenge["user_code"])
        self.io.say("Если браузер не открылся, откройте: " + url)
        if hasattr(self.io, "open"):
            self.io.open(url)

    def operator_notify(self, challenge):
        self.io.say("Это вход ОПЕРАТОРА. Войдите в свой Telegram с правами superadmin; его ID может отличаться от ID владельца роутера (клиента). Вход в Telegram клиента не требуется.")
        self.telegram_notify(challenge)

    def remember_telegram_selection(self, state, selected):
        operator = state.get("account_mode") == "operator"
        if (not isinstance(selected, dict) or selected.get("telegram_id") != state.get("telegram_id")
                or ((state.get("expected_user_id") or not operator) and selected.get("user_id") != state.get("expected_user_id"))
                or not canonical_uuid(selected.get("user_id"))
                or not isinstance(selected.get("client_id"), str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}" if operator else r"[A-Za-z0-9_-]{1,100}", selected["client_id"])
                or (state.get("client_id") and state["client_id"] != selected["client_id"])
                or (selected.get("device_id") and not canonical_uuid(selected["device_id"]))
                or (state.get("expected_device_id") and selected.get("device_id")
                    and selected["device_id"] != state["expected_device_id"])):
            raise StationError("TELEGRAM_ACCOUNT_SELECTION_CHANGED")
        name = public_identity_text(selected.get("user_name", ""))
        username = selected.get("username") or ""
        if username and (not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,32}", username)):
            raise StationError("TELEGRAM_ACCOUNT_SELECTION_CHANGED")
        state.update(client_id=selected["client_id"], telegram_user_name=name, telegram_username=username,
                     expected_user_id=selected["user_id"])
        state["operator_selection_verified" if operator else "telegram_selection_verified"] = True
        if selected.get("device_id"):
            state["expected_device_id"] = selected["device_id"]
        self.save(state)
        if operator:
            self.io.say("Аккаунт клиента проверен: " + (name or selected["user_id"]) + "; Telegram ID " + state["telegram_id"] + ".")

    def telegram_completion(self, state, result):
        if (result.get("telegram_id") != state.get("telegram_id") or result.get("user_id") != state.get("expected_user_id")
                or result.get("client_id") != state.get("client_id") or not canonical_uuid(result.get("device_id"))
                or not state.get("operator_selection_verified" if state.get("account_mode") == "operator" else "telegram_selection_verified")
                or (state.get("expected_device_id") and result["device_id"] != state["expected_device_id"])):
            raise StationError("TELEGRAM_ACCOUNT_SELECTION_CHANGED")
        name = public_identity_text(result.get("user_name") or state.get("telegram_user_name", ""))
        username = result.get("username") or state.get("telegram_username", "")
        if username and (not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,32}", username)):
            raise StationError("TELEGRAM_ACCOUNT_SELECTION_CHANGED")
        # Persist only verified public identity and panel subscription fields.
        # A future response accidentally containing credentials cannot put them
        # into wizard.json or the owner's card.
        subscription = result.get("subscription") if isinstance(result.get("subscription"), dict) else {}
        for key in ("status", "label", "plan_code"):
            if key in subscription:
                public_identity_text(subscription[key], maximum=160)
        if subscription.get("expires_at") is not None:
            public_identity_text(subscription["expires_at"], maximum=64)
        safe = {key: result[key] for key in ("mode", "paired", "vpn_enabled", "telegram_id", "user_id", "client_id", "device_id")}
        safe.update(user_name=name, username=username,
                    subscription={key: subscription[key] for key in ("status", "label", "plan_code", "expires_at") if key in subscription})
        state["expected_device_id"] = safe["device_id"]
        return safe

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

    def management_setup(self, state, cloud, panel):
        from .management import connect
        operator = cloud
        if not cloud.admin_token:
            from .provisioning import CloudAccountClient
            # Keep the customer's temporary Telegram session intact for logout.
            operator = CloudAccountClient(cloud.origin)
            self.io.say("Подключаем удалённое обслуживание. Нужен вход оператора TeaVPN; учётная запись клиента не подходит.")
            operator.admin_login(self.io.ask("Логин администратора TeaVPN"), self.io.secret("Пароль администратора TeaVPN"))
        try:
            result = connect(operator, panel, state["router_id"])
        finally:
            if operator is not cloud:
                operator.admin_token = None
        state["management"] = result
        self.save(state)
        return result

    def run(self):
        factory.operator_terminal()
        if self.path.exists():
            state = private.read_json(self.path)
            if state.get("version") != 1:
                raise StationError("WIZARD_STATE_INVALID")
            credentials = private.read_json(self.home / "new-credentials.json")
            if state.get("complete") and state.get("management", {}).get("verified") is True:
                write_card(self.card, card_text(state, credentials, state.get("account_result", {})))
                self.io.say("Этот роутер уже подготовлен. Карточка: " + str(self.card))
                if hasattr(self.io, "reveal"):
                    self.io.reveal(self.card)
                return state
            if state.get("complete"):
                state.update(complete=False, phase="management_pending")
                self.save(state)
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
                self.io.say("2/6 Проверяем или включаем SSH. Прошивка на этом этапе ещё не записывается.")
                web_password = lambda: self.io.secret("ТЕКУЩИЙ пароль панели Xiaomi, заданный при заводской настройке")
                try:
                    unlocked = self.adapter.enable_ssh(self.home, config, router_id, web_password)
                except StationError as error:
                    if error.code == "LOCAL_INSTALLER_COMMAND_FAILED":
                        raise StationError("SSH_UNLOCK_FAILED") from None
                    raise
                web_password = None
                factory.trust(self.home, config, router_id, confirm_fingerprint=self.confirm_fingerprint)
                stock_password = unlocked.get("root_password")
                if not stock_password:
                    stock_password = self.io.secret("Текущий пароль root уже включённого SSH (после включения мастером: root)")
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
        if unit.get("final_attempt", {}).get("state") == "staging_failed":
            if not initial_reconnected:
                self.reconnect(state, credentials, "initial")
                initial_reconnected = True
            self.io.say("Предыдущая передача финального образа оборвалась до запуска записи. Проверяем промежуточную систему и временные файлы.")
            factory.recover_final_staging(context, connector=self.adapter.credential_connector(credentials["root_password"]))
            context = factory.plan(self.home, config, router_id)
            unit = context["unit"]
        if not unit.get("final_attempt"):
            if not initial_reconnected:
                self.reconnect(state, credentials, "initial")
            if not unit.get("initial_fingerprint"):
                factory.trust(self.home, config, router_id, initial=True, confirm_fingerprint=self.confirm_fingerprint)
            context = factory.plan(self.home, config, router_id)
            self._verify_initial(context, credentials["root_password"])
            self.io.say("6/6 Устанавливаем TeaVPN. Для финальной записи достаточно Enter в следующем приглашении.")
            factory.install(context, "final", connector=self.adapter.credential_connector(credentials["root_password"]),
                            confirm_install=self.confirm_install)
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
        if plan.mode in ("telegram", "operator"):
            options["telegram_notify"] = self.telegram_notify
            options["remember_selection"] = lambda selected: self.remember_telegram_selection(state, selected)
            if plan.mode == "operator":
                options["operator_notify"] = self.operator_notify
        options["management"] = lambda cloud, panel: self.management_setup(state, cloud, panel)
        result = self.finalize(plan, credentials["root_password"], **options)
        if state.get("management", {}).get("verified") is not True:
            raise StationError("MANAGEMENT_CHECK_PENDING")
        expected_pairing = plan.mode != "unbound"
        subscription = result.get("subscription") if isinstance(result, dict) else None
        expected_vpn = (expected_pairing and isinstance(subscription, dict)
                        and isinstance(subscription.get("status"), str)
                        and subscription["status"] in ACTIVE_SUBSCRIPTION_STATUSES)
        if (not isinstance(result, dict) or result.get("paired") is not expected_pairing
                or result.get("vpn_enabled") is not expected_vpn or result.get("mode") != plan.mode
                or (plan.mode in ("existing", "new") and result.get("email") != plan.email)
                or (plan.mode == "manual" and (result.get("profile_name") != plan.profile_name
                    or not state.get("manual_profile_id") or result.get("profile_id") != state["manual_profile_id"]
                    or result.get("source") != "existing_manual_profile"))):
            raise StationError("ACCOUNT_COMPLETION_NOT_CONFIRMED")
        if plan.mode in ("telegram", "operator"):
            result = self.telegram_completion(state, result)
        state.update(phase="complete", complete=True, account_result=result, completed_at=datetime.now(timezone.utc).isoformat())
        # A missing final card must not be recorded as a completed handoff.
        write_card(self.card, card_text(state, credentials, result))
        self.save(state)
        self.io.say("\nГотово: прошивка, персональный профиль и вход в панель подтверждены. " +
                    ("VPN включён для сети «" + credentials["ssid"] + "»." if result["vpn_enabled"] else
                     "Для обычного интернета подключайтесь к tea_5 или tea_2.4; VPN пока недоступен."))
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
