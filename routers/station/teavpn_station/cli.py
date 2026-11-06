"""Human-invoked portable station setup; credentials enter through hidden prompts."""
import argparse
import getpass
import json
from pathlib import Path
import sys
import time

from . import StationError
from . import private, readiness
from .agent import Agent
from .client import FleetClient


def setup(home):
    print("TeaVPN Station — настройка этого компьютера")
    config_path = home / "config.json"
    config = private.read_json(config_path) if config_path.exists() else {
        "version": 1, "fleet_origin": "https://vpntea.store", "targets": {},
        "platform": "windows" if sys.platform == "win32" else "macos", "name": "TeaVPN Station"}
    name = input("Название станции [TeaVPN Station]: ").strip()
    if name:
        config["name"] = name
    print("Добавьте только конкретный подключённый роутер. Пустой ID завершает ввод.")
    while True:
        router_id = input("ID роутера из центральной панели: ").strip()
        if not router_id:
            break
        readiness.identifier(router_id)
        target = {"ip": input("Локальный IPv4 роутера: ").strip(),
                  "interface": input("Физический интерфейс (en0 / Ethernet): ").strip(),
                  "transport": input("ethernet или wifi [ethernet]: ").strip() or "ethernet",
                  "isolation_id": input("Уникальное имя изолированного места (например bench-1): ").strip()}
        if router_id in config["targets"]:
            raise StationError("LOCAL_TARGET_ALREADY_CONFIGURED")
        config["targets"][router_id] = target
        readiness.local_targets(config)
    FleetClient(config["fleet_origin"])
    private.write_json(config_path, config)
    agent = Agent(home, config)
    if not config.get("agent_token"):
        if not sys.stdin.isatty():
            raise StationError("LOCAL_ENROLLMENT_TERMINAL_REQUIRED")
        code = getpass.getpass("Код подключения станции из центра (ввод скрыт): ")
        agent.enroll(code)
    print("Станция подключена. Пароли роутеров в центр не передаются.")
    agent.write_view()
    return config


def main(argv=None):
    if sys.version_info < (3, 10):
        print("Нужен Python 3.10 или новее.", file=sys.stderr)
        return 2
    command_args = list(sys.argv[1:] if argv is None else argv)
    if command_args and command_args[0] == "install":
        from .wizard import main as installer_main
        return installer_main(command_args[1:])
    if command_args and command_args[0] == "factory":
        from .factory import main as factory_main
        return factory_main(command_args[1:])
    parser = argparse.ArgumentParser(description="Локальная TeaVPN Station: проверка и подготовка, без автоматической прошивки.")
    parser.add_argument("command", nargs="?", choices=("start", "setup", "status", "inspect", "prepare"), default="start")
    parser.add_argument("--home", type=Path, help="Local private station folder; no secrets on command line")
    parser.add_argument("--router-id", help="Explicit inventory ID for a local read-only inspection")
    parser.add_argument("--once", action="store_true", help="One heartbeat/claim/report cycle")
    args = parser.parse_args(argv)
    try:
        home = private.directory(args.home or private.default_home())
        if args.command == "setup" or not (home / "config.json").exists():
            config = setup(home)
            if args.command == "setup":
                return 0
        else:
            config = private.read_json(home / "config.json")
        agent = Agent(home, config)
        if args.command == "status":
            view = agent.write_view()
            print("Локальная страница состояния: " + str(view))
            print("Роутеров в локальном списке: " + str(len(readiness.local_targets(config))))
            print("Возможности: inspect, prepare. Автоматическая запись прошивки: выключена.")
            return 0
        if args.command in ("inspect", "prepare"):
            if not args.router_id:
                raise StationError("EXPLICIT_ROUTER_ID_REQUIRED")
            result = readiness.inspect(home, config, args.router_id, prepare=args.command == "prepare")
            print(json.dumps(result, ensure_ascii=False, indent=2))
            agent.write_view()
            return 0
        if not config.get("agent_token"):
            raise StationError("STATION_ENROLLMENT_REQUIRED")
        agent.write_view()
        print("Станция работает. Только исходящий HTTPS; удалённая консоль и автоматическая прошивка выключены. Ctrl+C — остановить.")
        while True:
            try:
                print("Цикл: " + agent.cycle(), flush=True)
            except StationError as exc:
                print("Ожидаем соединение: " + exc.code, flush=True)
            if args.once:
                return 0
            time.sleep(30)
    except KeyboardInterrupt:
        print("Станция остановлена.")
        return 0
    except (EOFError, OSError):
        print("LOCAL_SETUP_FAILED", file=sys.stderr)
        return 2
    except StationError as exc:
        print(exc.code, file=sys.stderr)
        return 2
