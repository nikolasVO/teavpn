# PINNED_RU_STRICT: завершение реализации и приёмка

Дата: 14 ноября 2026 года (Europe/Moscow). Этот документ продолжает
[первоначальный отчёт](PINNED_RU_STRICT_REPORT.md): прежние результаты
`4 failures / 25 setup errors` исправлены, ограничения stock FakeDNS закрыты
собственным проверенным расширением. Старый отчёт сохраняет историю первого
выпуска и не описывает текущее состояние кода.

## Маршрут и поддерживаемая конфигурация

Обязательный домен: управляемый TUN/bridge → восстановленный FakeDNS-домен
в VLESS → отдельный процесс RU gateway → измеренный разрешённый RU3 либо
защищённый VLESS к разрешённому RU4; при отсутствии обоих — BLOCK.
Неизвестное публичное назначение также использует RU/BLOCK. Синтетический IP
без действующего сопоставления и IPv6 блокируются. Локальный доступ роутера
ограничен его TCP 22/80/443. Сохранённые пользовательские WAN-исключения
не применяются к Strict.

В `pinned_ru_split` достоверный прочий домен использует выбранную зарубежную
страну. Foreign HTTP/2, HTTP/3, ECH, UDP и неоднозначные соединения блокируются.
Это заметное ограничение совместимости браузеров и приложений: автоматическое
понижение протокола не гарантируется. Интерфейсы Android и роутера показывают
ограничение. Обязательные домены могут использовать эти протоколы через RU.
Для менее ограниченного по протоколам режима `all_public_ru_safe` весь публичный
трафик остаётся RU/BLOCK. Область маршрутизации входит в подписанный binding;
неподписанные поля не могут разрешить исключение из native guard.

Гарантия относится к управляемому соединению. Она не означает расшифровку
произвольного вложенного прокси, domain fronting или всех последующих HTTP
запросов в TLS. Разбор границы, RFC и воспроизводимые проверки находятся в
[документации ядра](../shared/network/persistent-fakedns/README.md).

Каждое дополнение обязательного списка участвует в routing и Mongo assignment.
Подтверждённая зависимость должна входить в подписанный список. Неизвестная
зависимость и конфликт групп отклоняются. Прежний признак
`verified_foreign_domains` не заменяет проверенный persistent domain context.

## Версии и файлы

| Компонент | Проверенный кандидат | Граница проверки |
| --- | --- | --- |
| Android | 0.2.4, versionCode 6; Xray 26.10.31 с `teavpn-persistent-fakedns-v1` | API 35 emulator, настоящие VpnService/TUN/always-on/lockdown; физические телефоны не проверялись |
| Роутер | runtime 0.2.0; AX3000T RD23 / OpenWrt 25.12.6; Xray 26.10.21 с тем же расширением | Физический роутер, отдельные network namespaces; действующая сеть и прошивка сохранены |
| Gateway | Отдельный процесс Xray 26.10.31 с расширением | Реальные RU3/RU4/DE, отдельные порты, настоящие TLS-VLESS и StatsService |
| MongoDB | Существующий replica set 7.0.35 | Настоящие majority transactions и CAS в новой одноразовой БД |

Все четыре capabilities обязательны: `pinned-ru-strict-v1`,
`fakedns-vless-domain-v1`, `no-public-bypass-v1`, `persistent-fakedns-v1`.
Минимальные версии политики: client 6, router 0.2.0, schema 1.
Номер версии и client report не являются аттестацией модифицированного клиента.

Исходники и SHA закреплены в
[core-lock.json](../shared/network/persistent-fakedns/core-lock.json).
Генерируемые AAR/APK/firmware и приватные материалы исключены из Git.
Новый AAR собирается из закреплённых исходников и устанавливается командой
`mobile/android/scripts/fetch-phone-core.py --from-build ...`; stock AAR
не проходит новый SHA/capability gate. Подробности:
[Android](../mobile/android/docs/native/PERSISTENT_FAKEDNS.md),
[сборка роутера](../routers/firmware/build/STRICT_CORE.md).

Native allocator использует неизменяемый append-only журнал и checkpoint.
Новый домен получает новый адрес; LRU и повторного использования адресов нет.
Перед ответом DNS журнал и checkpoint синхронизируются на диск. Отсутствие,
повреждение, переполнение или откат allocator не исправляются очисткой.
После перезапуска старый FakeIP блокируется до нового DNS запроса; тот же
домен получает прежний адрес. Срок activity lease — 600 секунд, DNS TTL — 1 с.
Флаг первоначальной инициализации сохраняется отдельно до создания каталога.

## Выполненные проверки

- Финальный backend: 1044 passed, 16 skipped, без failures и setup errors;
  установлен настоящий проверяемый Xray. Из skips 14 относятся к отдельным
  Linux/root runtime-тестам, которые выполняются на сервере.
- Две оставшиеся build-specific проверки дополнительно прошли с точным
  upstream Xray 26.3.27: live routing update без обрыва TCP/обхода в пустом
  окне rules и внутренний DNS через authenticated relay exit. Отчёт:
  `backend-legacy-26.3.27-final.xml`, 2 passed.
- На Linux от root отдельно прошли 15/15 runtime/accounting regressions:
  настоящий PID/start/argv и владелец StatsService listener, отказ при занятом
  чужом порте без остановки чужого процесса, readiness после fork/exec,
  SH/EX lock race, immutable spool, ACK/checksum/bounded batches.
- После финальных изменений monitor отдельный набор: 70 passed, 16 skipped.
  Десять новых проверок покрывают cadence, SIGTERM во время reconcile,
  общий Mongo deadline, зависшие DNS/core и cleanup orphan. Настоящий Linux
  deadline smoke завершил зависшие DNS/core за 1,013/1,003 с при лимите 1 с,
  сохранив чужой процесс и удалив собственный scratch.
- Дополнительные 26 проверок probe/infra protocols прошли после устранения
  обхода SOCKS через `NO_PROXY` и `~/.curlrc`: curl запускается с `--disable`
  и явным пустым `noproxy`. Настоящий blackhole outbound остаётся недоступным
  даже при такой конфигурации окружения; TLS/allowlist/deadline не ослаблены.
- Полный router/build набор: 785 passed, 855 subtests, 7 skips из-за отсутствия
  локального ucode. TypeScript/Vite firmware UI собран.
- Android: 72 JVM; 6 native instrumentation; ещё 3 smoke после добавления
  действующего публичного policy anchor. Четыре ABI включены, ELF PT_LOAD
  выровнены на 16 KiB; выполнение native проверялось на x86_64 API 35.
- Отдельный обычный Android UID имел доступ к HTTP fixture до lockdown,
  потерял доступ при guard, после принудительной смерти VPN-процесса и после
  повторного запуска VPN-приложения. Fixture получил ноль guarded-запросов.
  После явного снятия системного lockdown доступ восстановился.
- Настоящий Mongo replica set: 11 проверок, 60 запусков транзакций, 56 majority
  commits и 4 abort при конкурентной проверке. Подтверждены rollback после
  реальных записей, crash после majority commit, replay, несколько ingresses,
  шесть процессов CAS, sticky TTL и точечный service/IP deny. Dedicated
  current/drained/drained-only: 300 → 600 → 650 → 680, повторы не списываются
  дважды. Одноразовая БД удалена; production database не выбиралась.
- Физический AX3000T: 8/8. Сначала доказан обычный выход fixture по IPv4,
  IPv6 и к private address; затем проверены FakeDNS всех 50 корней, настоящий
  encrypted VLESS TCP/UDP443, UNKNOWN, конфликт Host, stale FakeIP,
  запрет IPv6/private bypass и узкий локальный доступ. Настоящий SIGKILL Xray
  сохранил nft guard, persistent FakeIP пережил restart, kernel lease истёк
  с работающим core. Временный veth соответствовал точному kernel ABI;
  зависимости извлечены через проверяемый официальный APK index без изменения
  системного package database. Все namespace/module/temp files удалены,
  конфигурация, интерфейсы, firewall и PID действующей TeaVPN сохранены.
- Полный sysupgrade-образ AX3000T собран: 25 006 368 байт,
  SHA-256 `c99ec9c36e21be2517b8ab09336b904452d8ad7b65e8df2fda60eb3b73b428d9`.
  Все 48 файлов проверены по manifest непосредственно внутри squashfs.
  Физический AX3000T выполнил `sysupgrade -T` с кодом 0; временные файлы
  удалены, сеть, настройки и PID TeaVPN сохранены. Запись flash не выполнялась.
- Реальный серверный пилот: выходные IP `193.106.175.39` и `193.106.175.37`
  измерены как RU, `45.129.242.244` — DE; warp off. Все 50 корней и поддомен
  дали RU3 на контролируемом TLS endpoint; foreign — DE. Health timeout 3 с,
  три отказа с периодом 15 с: переключение RU3 → RU4 за 49,47 с, отказ обоих
  RU → BLOCK за 50,27 с, здоровый DE продолжал работать. Это измерение данного
  тестового сценария, не универсальный SLA произвольной нагрузки.
  Исключение ephemeral owner закрыло прежний UUID. Временные процессы, CA,
  UUID, порты и firewall rules удалены; legacy PID и SHA сохранены.
- Повторный пилот на финальном runtime: штатный restart сохранил cumulative
  receipt 26 786/182 368 байт, новый процесс получил отдельную generation
  525/3 516 байт. Повторный ACK идемпотентен; старый ACK не удаляет новую
  квитанцию. Остановленный core продолжает отдавать неподтверждённые поколения.
  Временные материалы удалены на всех трёх серверах, legacy не изменён.

Сетевые fixtures используют контролируемые назначения. Успешная маршрутизация
50 имён не означает проверки покупок, входа или API всех реальных сервисов.
Все 50 браузерных профилей по-прежнему UNVERIFIED; это этапы 2/3.

Машинные результаты: ignored `artifacts/pinned-ru-stage1-20261113/`, файлы
`backend-release-final.xml`, `router-release-final.xml`, `router-hardware-result.json`,
`mongo-integration-result.json`, `android-v6-process-death.json`,
`pilot-20261114-3/report.json`,
`pilot-20261114-final-accounting/report.json`,
`completion-deploy/router-image-sysupgrade-test.json`.
В интеграционных отчётах записаны точные SHA проверенных исходников.

## Серверная интеграция и учёт

`pinned_ru_runtime.py` контролирует только собственный процесс: проверенные
binary SHA, конфигурация и private state directory; старый `xray.service`
не затрагивается. `pinned_ru_gateway.py` компилирует разрешённых активных
владельцев, общие Mongo assignments либо доверенный локальный кэш и выполняет
полный restart при изменении правил. Обычный entitlement sync также обновляет
отдельный Strict процесс, чтобы истечение подписки/квоты не оставляло UUID.

Descriptor `/etc/teavpn/pinned-ru-runtime.json` — root-only 0600; он указывает
на private runtime directory, binary/SHA, loopback StatsService, manifest,
base config и `accounting=ingress` либо `infrastructure`. Без descriptor
дополнительный процесс и статистика не активируются. Foreground-монитор
`pinned_ru_gateway.py --serve` выполняет health reconciliation каждые 15 с;
шаблон `teavpn-pinned-ru-gateway.service` запускает его отдельным unit после
подготовки descriptor. Обычный shared-core relay-role для этого использовать
нельзя. Шаблон не включается автоматически на действующих узлах.
Probe имеет общий трёхсекундный budget для DNS, запуска core и HTTPS;
добавочное завершение своей process group ограничено одной секундой.
Координация всех Mongo assignments ограничена общим CSOT 3 с. SIGTERM
завершает текущую транзакцию manager и закрывает собственный core; systemd
оставляет 60 с до аварийного завершения своей cgroup. Инструкция:
[PINNED_RU_GATEWAY.md](../deploy/teavpn/PINNED_RU_GATEWAY.md).

Collector использует независимые `node-PINNED:process-generation` snapshots.
User email сохраняет owner UUID prefix; транзит infrastructure не списывается
повторно. Перед штатным stop сохраняется durable cumulative receipt, который
переигрывается идемпотентно. Root controller подтверждает удаление receipt
только после Mongo snapshot с достаточными timestamp и счётчиками.
Смерть процесса до чтения счётчиков и последние байты между snapshot/SIGTERM
не объявляются lossless: это граница polling модели. Ошибка drain сохраняется
как accounting gap, а закрытие отозванного маршрута имеет приоритет.

Отдельный RSA-3072 policy signer активирован на двух API-хостах; приватный ключ
хранится вне Git, на сервере принадлежит API user с правами 0600. Публичный
anchor `teavpn-policy-20261113` встроен в Android и router candidate. Это ключ
подписи политики, он не заменяет APK signing identity.

API-код `4c77cd9e42b867457cc5c341d33853daa7417fca` установлен проверяемым
deployer на обоих хостах:

| Хост | Активный API release |
| --- | --- |
| RU primary `193.106.175.36` | `3.1.0-checked-api-20261113T213533Z-057af367` |
| LV standby `62.192.174.21` | `3.1.0-checked-api-20261113T213511Z-8c04c013` |

После переключения: HTTPS ready 2/2, существующие exports 16/16,
настоящая подпись/verify от непривилегированного `teavpn-api` 2/2;
публичный anchor SHA совпал. В replica set один активный background lease.
Strict enrollment/profile остаётся 0: новые пользовательские профили
и массовая миграция этим выпуском автоматически не создаются.
Service-identity canary: RU public 18/18; LV overlay сначала 17/18 из-за
одного timeout, отдельный повтор только этого маршрута прошёл обе проверки
literal-IP и DNS/exit IP. Первоначальный результат и retry сохранены в
`completion-deploy/final-api-smoke.json`; конфигурации и Mongo receipts
при проверке не менялись.

Root helper bundle включает также совместимые `harden_xray.py` и
`infra_bindings.py`: зависимость от `prepare_routing_api` нельзя оставлять
на старой версии одного из узлов. Проверка подготовленного комплекта до
замены файлов и проверка импортов после неё дополняют CAS и rollback.
Файлы устанавливаются с root-only резервной копией; операция не включает
descriptor/unit, enrollment или перезапуск действующего Xray.

Первый actual probe обнаружил непригодный для этих RU-хостов IP-echo:
`api.ipify.org` вернул обоим чужой `46.17.102.31`, тогда как независимый
TLS Cloudflare trace подтвердил ожидаемые адреса и RU. Неверный IP не добавлен
в allowlist. Проверка через `https://checkip.amazonaws.com/` дала точные
`193.106.175.39` и `193.106.175.37` за 376/462 мс с тем же TLS и лимитом 3 с.
Отрицательный ipify результат сохранён отдельно от успешного AWS receipt.

## Выпуск, включение и восстановление

Проверенные клиенты и серверный код готовы для контролируемого включения.
Массовая миграция старых пользователей не выполнена. Уже сохранённые legacy
конфигурации и открытые сессии не становятся Strict от изменения API.
API-запрет старого экспорта не отзывает сохранённый ключ.

Порядок переключения конкретного профиля:

1. Установить подписанный совместимый клиент; на Android включить always-on
   и системную блокировку без VPN. На роутере нужен проверенный core, публичные
   anchors, OpenSSL, отключённый flow offload и сохраняемый allocator.
2. Подготовить отдельный gateway, утверждённые измеренные egress IP, монитор
   и shared assignments. Проверить изоляцию DNS от legacy и реальный маршрут.
3. Применить config, завершить старые соединения, проверить StatsService и
   независимую generation; записать operator-verified receipt с digest политики,
   applied version, reset timestamp и `domain_context=persistent-fakedns-v1`.
4. Включить enrollment конкретного профиля. Отдельно и явно согласовать отзыв
   всех его прежних VLESS/HY2/других транспортов на всех ingresses, проверить
   уже сохранённые конфиги и открытые сессии. Не отзывать ключи всех пользователей.
5. Проверить received/applied/reset/protection status, подписку и одноразовый
   учёт. При сбое сохранять guard/RU/BLOCK; не выдавать legacy fallback.

Откат содержимого политики выпускается новой возрастающей policy version.
Allocator нельзя откатывать или пересоздавать с тем же пулом. Recovery обязан
сохранять floor, enrollment, anchor и journal/checkpoint; несовместимый runtime
не считается безопасным восстановлением. Архив staged overlay не является
образом для прошивки. Для активного enrollment нельзя откатывать backend
либо клиент до версии без соответствующих Strict gates.

Для финального Android выпуска остаётся ключ подписи владельца. Обнаруженная
публичная 0.2.3 имеет package `app.teavpn.android.demo` и Android Debug
certificate; release-кандидат имеет `app.teavpn.android`. Эти package нельзя
незаметно заменить друг другом. Новая production signing identity не создавалась.
Подготовлены unsigned website/RuStore APK и Play AAB, опубликованный APK не
заменялся. Владелец запрошен о локальном пути release keystore.

Реальные устройства не перепрошивались, пользовательские ключи не отзывались.
Полный выпуск и включение пользователям нельзя называть завершёнными до
решения подписи/установки и проверки миграции конкретных пилотных устройств.
