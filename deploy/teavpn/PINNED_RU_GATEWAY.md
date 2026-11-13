Dedicated gateway monitor — инструкция оператора, 14 ноября 2026.

`pinned_ru_gateway.py --serve` постоянно проверяет отдельный strict runtime.
Он читает root descriptor `/etc/teavpn/pinned-ru-runtime.json`, актуальный
private clients manifest и проверенные manifest/base config. Descriptor,
enrollment и unit не устанавливаются этой командой. Legacy Xray service,
пользовательские UUID и foreign default она не меняет.

Unit `teavpn-pinned-ru-gateway.service` предназначен для подготовленных RU
gateway nodes. На пяти проверенных VPN nodes `/usr/bin/python3` уже содержит
PyYAML; Mongo operator credentials и API venv отсутствуют. Probe, runtime,
compiler и policy используют стандартную библиотеку, а существующий
`node_control` требует PyYAML. PyMongo импортируется только при наличии
`/etc/teavpn/mongo-operator.json`. Отсутствующий PyMongo либо отсутствующий
`pymongo.timeout` приводят к явному fail-closed error; библиотека не ставится
автоматически. Для общей координации нужен PyMongo >=4.2 с CSOT.

На двух API controllers Mongo credentials существуют, а PyMongo доступен в
имеющемся `/opt/teavpn/venv-3.1.0/bin/python`. Если после отдельной проверки
gateway размещается на API host, override должен использовать этот interpreter:

```ini
[Service]
ExecStart=
ExecStart=/opt/teavpn/venv-3.1.0/bin/python /usr/local/lib/teavpn/pinned_ru_gateway.py --serve
```

До установки unit проверяются executable `/usr/local/bin/xray`, `/usr/bin/curl`,
системные TLS CA, root ownership/modes descriptor и runtime directory,
закреплённый SHA native binary, ожидаемые listener ports и policy/egress
allowlist. Пример проверки зависимостей без enrollment и сетевых запросов:

```sh
/usr/bin/python3 -I -B -c 'import sys; sys.path.insert(0,"/usr/local/lib/teavpn"); import yaml,node_control,pinned_ru_gateway,pinned_ru_probe,pinned_ru.compiler,pinned_ru.policy'
# Только на host с operator credentials; использовать выбранный interpreter:
/opt/teavpn/venv-3.1.0/bin/python -I -B -c 'import pymongo; assert callable(pymongo.timeout)'
systemd-analyze verify /path/to/reviewed/teavpn-pinned-ru-gateway.service
```

Каждая итерация начинается по monotonic clock. Следующий запуск планируется
через 15 секунд от её начала; при превышении периода начинается сразу после
завершения предыдущей, без параллельного исполнения. Clients перечитываются
внутри gateway lock, поэтому expiry/revocation не теряются из-за старого
аргумента health loop. Все Mongo updates profiles×groups имеют один общий
CSOT budget 3 секунды. Ошибка Mongo использует только доверенный локальный
cache; compiler повторно проверяет assignment и актуальное состояние узлов.

Standalone `pinned_ru_probe.py` сохраняет HTTPS-only target на порту 443,
проверку всего DNS answer на public addresses, pinned connect address,
TLS certificate verification и точное совпадение measured exit с allowlist.
Credentials передаются на stdin и в private scratch files. Весь probe,
включая DNS, native config test, startup и curl, исполняется в собственной
process group с общим timeout. Default timeout — 3 секунды, затем допускается
не более секунды ограниченного TERM/KILL cleanup. Parent удаляет только свой
0700 scratch и завершает всю свою process group даже при нормальном выходе
worker. API package для этой проверки не требуется.

SIGTERM/SIGINT выставляют stopping flag: текущая reconcile заканчивает
транзакцию, затем `finally` закрывает только dedicated runtime по проверенной
PID identity. Сигнал не прерывает промежуток между Popen и durable process
receipt. Unit предоставляет 60 секунд для завершения итерации и controlled
counter drain; `KillMode=mixed` остаётся аварийным ограничением собственной
cgroup. Принудительное завершение и traffic после последнего counter query
могут создать accounting gap; lossless accounting и физический SLA этим
template не заявляются.

Текущее состояние записывается в runtime `status.json` и
`/run/teavpn-pinned-ru-gateway-status.json`. Ошибки дополнительно сохраняются
в runtime `monitor-gap.json` и `/run/teavpn-pinned-ru-gateway-gap.json`.
Gap содержит последнюю ошибку для operator review и сохраняется после
восстановления; readiness определяется свежим status. Сообщения содержат тип
ошибки и время, без конфигураций и credentials. При потере descriptor loop
закрывает последний доверенный runtime directory и повторяет проверку;
невалидный новый path никогда не используется для остановки чужого процесса.

Установка/enable/start выполняются отдельным operator действием после
проверки descriptor, dependency preflight и dedicated canary. Проверенное
состояние установленных RU3/RU4 и результаты внедрения приведены в
[отчёте о завершении](../../docs/PINNED_RU_COMPLETION_2026-11-14.md).
