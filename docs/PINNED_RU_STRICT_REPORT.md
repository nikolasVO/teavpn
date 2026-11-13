# PINNED_RU_STRICT: локальная реализация и проверка, 13.11.2026

> Исторический отчёт первого выпуска. Продолжение реализации, исправление
> test failures, persistent FakeDNS, аппаратная и серверная приёмка описаны в
> [актуальном отчёте 14.11.2026](PINNED_RU_COMPLETION_2026-11-14.md).

Доступная часть этапа 1 реализована. **Полная приёмка этапа 1
не пройдена; production-ready статус strict не присвоен.** Первоначальная
локальная приёмка не изменяла production. Затем по отдельной инструкции
владельца код отправлен в Git и опубликован на серверах с выключенным strict:
[отчёт выпуска](DEPLOYMENT_2026-11-13_PINNED_RU.md).
Реальные роутеры, APK/OTA и действующие ключи не изменялись.
Этапы 2 и 3 не реализованы; все 50 браузерных профилей имеют UNVERIFIED.

Исходный commit: `b5e3ef17c57fadfa1d6330b8329f915d1b8b206e`.
До работы уже существовали многочисленные незакоммиченные изменения.
Архитектурные решения записаны до реализации в
[PINNED_RU_STRICT.md](PINNED_RU_STRICT.md). Перечень ниже относится к этой
задаче, а не ко всему `git diff` рабочей копии.

## Реальная схема и блокер split routing

Для явно подключённого strict-профиля:

```text
Android TUN / управляемый bridge OpenWrt
  → FakeDNS metadata → VLESS с доменным назначением
  → выделенный strict inbound на RU-входе
  → разрешённый измеренный локальный RU-egress
    либо защищённый VLESS к разрешённому резервному RU-egress
    либо BLOCK
```

Сейчас это **весь публичный трафик**, включая достоверные неприкреплённые
домены. Область называется `all_public_ru_safe` и показана в интерфейсе.
Обычные профили без enrollment продолжают использовать существующую схему.
Локальный `freedom` разрешён только на RU-сервере; клиентского публичного
WAN bypass в strict нет. Пользовательские исключения роутера сохранены,
но не применяются. Локальный доступ ограничен адресом самого роутера и
TCP 22/80/443; DNS обрабатывается раньше локальных исключений. IPv6 в strict
блокируется. UDP разрешается только через выход с явно подтверждённой
поддержкой; иначе блокируется.

**Воспроизводимый блокер:** штатная FakeDNS-таблица Xray конечна и находится
в памяти. После перезапуска и LRU-вытеснения старый FakeIP может соответствовать
другому имени. Тест использует `/30`, poolSize=2 и 20 новых имён, без внешних
запросов. На обоих проверенных ядрах старый адрес назначается повторно.
Увеличение пула уменьшает вероятность, но не доказывает безопасность.
При наличии новой записи старый адрес невозможно надёжно отличить от
текущего только штатными данными FakeDNS. Поэтому compiler отвергает
`verified_foreign_domains`, а не разрешает foreign по операторской отметке.
FakeIP без записи блокируется. При ошибочном восстановлении имени публичный
выход всё равно остаётся RU/BLOCK; корректность конечного имени этим не
гарантируется. HTTP/2 coalescing и HTTP/3 требуют отдельного решения перед
включением split. [Документация FakeDNS](https://xtls.github.io/ru/config/fakedns.html).

Sniffing gateway отключён. Клиент восстанавливает только FakeDNS metadata;
TLS/HTTP/QUIC sniffing не подменяет доверенное назначение. Произвольный DoH
не считается исключённым; потеря домена даёт UNKNOWN → RU/BLOCK.
HTTPS/SVCB и остальные не-IP DNS-запросы отбрасываются, IPv6 не выпускается.
Полная совместимость DNS/CNAME/HTTPS/SVCB на приложениях ещё не принята.

Дополнительная проверка перед публикацией нашла общий DNS-контекст Xray:
изменять его tag в одном процессе с legacy нельзя без влияния на обычные
профили. Теперь compiler требует `dedicated_process=true` и проверяет
фактические inbounds: только strict VLESS и ограниченный loopback stats API.
Shared-core схема отклоняется. DNS infrastructure assignment выбирается
отдельно от пользователей. Обычные профили продолжают работать в прежнем
процессе; provisioning отдельного strict процесса ещё не выполнен.

При повторном review также закрыты strict captive-portal WAN garden и
пересылка клиентского DNS в системный dnsmasq роутера. Локальная HTTP-панель
сохранена. Android после core/tunnel/access ошибки сохраняет strict-метаданные
и отправляет `verified_not_applied`, не оставляя прежний applied на backend.
Новые regression-проверки: 69 Android JVM, 107 router/portal tests и 71
subtests (2 ucode skips), 50 backend policy/deployment tests; все прошли.
Real-core 26.10.31 повторно проверен на отдельных strict/legacy процессах.

## Что реализовано

- Неизменяемый обязательный seed из исходных 50 корней, IDNA-нормализация
  и граница DNS-метки; backend, Android и router проверяют одинаковый набор.
- Раздельные разрешение узла, доступность узла и состояние service–egress.
  Возраст успешного результата не блокирует маршрут. Подтверждённый deny
  относится к конкретному сервису и текущему выходному IP.
- Основной и резервный RU, UNKNOWN → RU/BLOCK, отсутствие foreign fallback.
  Локальный RU выбирается первым; исправное закрепление сохраняется при
  истечении 24 часов и смене входа. Ключ — subscription + service group.
- Mongo CAS для общих назначений; root-owned локальный manifest используется
  как доверенный кэш при недоступности Mongo. Реальная отказоустойчивость
  Mongo и конкурентное выполнение на нескольких входах ещё не измерены.
- Отдельная RSA/SHA-256 подпись точных байтов глобальной политики, привязка
  выдачи к endpoint/порту/credential/country, локальный antirollback и
  сохранение последней доверенной политики. Переназначение транспорта не
  изменяет digest глобальной политики. JWT и VLESS-ключи не служат ключами
  подписи политики. Доверенные ключи владельца пока не установлены.
- Явный enrollment, совместимые capability/version gates, проверка gateway
  receipt. Ошибка enrolled-профиля не выдаёт legacy-конфиг. Старые сторонние
  экспорты для enrolled-профиля отклоняются. Уже сохранённые прежние ключи
  не отозваны и не считаются мигрированными этой API-проверкой.
- Раздельные published, received, applied и reset timestamp. Отчёт клиента
  хранится как `client_report`, `guarantee_verified=false`; сам номер версии
  не даёт аттестации и не защищает от модифицированного клиента.
- Изменение strict gateway выполняется полным валидированным restart,
  чтобы завершить старые соединения. Приложение не повторяет POST/платежи.
  Router guard сохраняется при остановке Xray. Android требует фактических
  always-on и lockdown, проверяет их повторно и показывает их состояние.
- Root-only монитор узлов с точным измерением выходного IP: начальные
  timeout=3s, failure_threshold=3; период запуска 15s должен обеспечить
  внешний scheduler. Скрипт одноразовый, timer не установлен. `--apply`
  использует общие Mongo-назначения либо доверенный локальный кэш.
  Применение до 10s и полный результат до 60s пока не измерены.
- Аддитивные индексы enrollment/assignment/policy/report при старте backend.
  Миграция production-БД не выполнялась. Отдельный validator recovery
  охватывает шесть компонентов; router OTA дополнительно проверяет contract
  и hashes критических runtime-файлов до установки и отката.

## Изменённые файлы

Новые backend-файлы в `production/api/services/pinned_ru/`:
`__init__.py`, `seed.json`, `policy.py`, `signing.py`, `compiler.py`,
`delivery.py`, `assignments.py`, `recovery.py`.

Интеграция backend: `production/api/server.py`,
`production/api/services/mobile_account.py`, `router_devices.py`,
`subscriptions.py`, `relay_routing.py`, `production/api/routes/router_devices.py`.
Существующий collector не заменён: strict email сохраняет owner UUID prefix,
а защищённый межсерверный транзит обязан быть infrastructure/non-billable.

Стенд и deployment helpers: `deploy/teavpn/pinned_ru_monitor.py`,
`prepare_pinned_ru_stage1.py`, `infra_verify.py`, `node_control.py`,
`prepare_country_menu_release.py` (сохранение enrollment guard в patcher).

Android, относительно `mobile/android/app/src/`:
`main/assets/pinned-ru-seed.json`, `main/assets/pinned-ru-keys.json`,
`main/java/app/teavpn/android/vpn/{PinnedRuPolicy,PinnedRuStore,PhoneVpnConfig,PhoneVpnManager,TeaVpnService}.kt`,
`main/java/app/teavpn/android/data/NativeAccountApi.kt`,
`main/java/app/teavpn/android/ui/screens/VpnScreens.kt`,
`test/java/app/teavpn/android/vpn/PinnedRuPolicyTest.kt`,
`androidTest/java/app/teavpn/android/vpn/NativeCoreLoadTest.kt`.
Существующий `ManagedVpnFailureTest` использован для проверки guard.

Router, относительно `routers/firmware/`:
`package/files/usr/lib/teavpn/{pinned_ru.py,pinned_ru_domains.txt,core.py,engine.py,worker.py,state.uc}`,
`package/files/usr/libexec/teavpn-ota/updater.py`,
`package/files/lib/upgrade/keep.d/teavpn`,
`build/{build.py,runtime_release.py,release-lock.json}`,
`ui/src/{App.tsx,api.ts}`, `tests/test_pinned_ru.py`.

Backend-тесты: `production/tests/test_pinned_ru_{policy,delivery,accounting,xray_runtime}.py`.
Документы: этот отчёт и `docs/PINNED_RU_STRICT.md`.

## Версии и границы поддержки

| Компонент | Что проверено | Ограничение |
|---|---|---|
| Backend | Python 3.11.17, локальные pytest | Production Mongo и runtime не проверены |
| Android | 0.2.3 / code 5, websiteDebug; API 35 x86_64 emulator | Физическое устройство, системный lockdown и release-подпись не приняты |
| Android варианты | website, googlePlay, rustore debug APK собраны | Instrumentation выполнена только для website |
| Android native core | libXray 26.10.31, фактически загружен на эмуляторе | Другие AAR не проверены |
| Router build lock | OpenWrt 25.12.6, xray-core 26.10.21-r1, runtime 0.1.0 | Это lock/порог кандидата, а не принятая аппаратная сборка |
| Xray host fixtures | Официальные macOS x86_64 26.10.21 и 26.10.31 | Не заменяют OpenWrt/TUN hardware checks |
| Policy | schema 1; candidate minimum Android 5 / router 0.1.0 | Номера сами по себе не дают гарантии |

Strict Android требует API 29+ для проверки `isLockdownEnabled`; реально
испытан API 35. iOS, сторонние клиенты и demo UI поддержки strict не получили.
Суффикс Android applicationId `.demo` — существующий website flavor; это не
утверждение поддержки отдельного демонстрационного клиента.

AAR SHA256:
`4c90532f61ff8363e7fcf52e064ff1aa66d065e06afbadc0ea4c6acf384c452f`.
Xray source: `a4a3dff5b20c2faae567b742c172c7b95e75c083`;
libXray source: `7fe8528063e54343af8ba9a37431afc56000de21`.
Seed file SHA256:
`ab13a349064108873a9bc3fe733b7eb32e1dd0429c1bf8cc31e6db9cf912d1f4`.
Website debug APK первоначального instrumentation-прогона SHA256:
`ef5f9aa24a3975065ae8996df04c421ea3bcda0bcdb12f4757d63e12ddd93109`.

## Выполненные проверки

| Проверка | Результат |
|---|---|
| Целевые backend, delivery, policy, accounting, relay, mobile/router API, country release | 130 passed |
| Android JVM, весь websiteDebug набор после review | 69 passed |
| Android native instrumentation, APK до повторного review | 2 passed: native version/load и FakeDNS UDP |
| Android managed-core failure / сохранение TUN | 1 passed на APK до review; endpoint GUARDED_REQUESTS=0 |
| Router runtime + build | 780 passed, 855 subtests passed, 7 skipped |
| Router UI | TypeScript + Vite build passed |
| Real Xray 26.10.21 | 2 passed, финальная версия TCP/UDP fixtures |
| Real Xray 26.10.31 | 2 passed, включая TCP/UDP fixtures |
| Полный backend набор после review | 988 passed, 4 failed, 25 errors, 5 skipped |

Real-core fixture поднимает TLS/VLESS client → gateway → RU_A/RU_B,
отдельный исправный FOREIGN endpoint и обычный legacy-профиль. Контролируемые
endpoint возвращают идентификатор выхода и наблюдаемый source IP `127.0.0.1`.
Проверены FakeDNS-домен с конфликтующим HTTP Host, UNKNOWN IP, устаревший
FakeIP без записи, UDP/443 echo, RU_A → RU_B → BLOCK и продолжение работы
legacy foreign. Счётчик обращений на FOREIGN не увеличивается от strict
запросов, включая отказ обоих RU. Получены реальные user uplink/downlink
счётчики Xray API. **Это не pcap-доказательство отсутствия любых пакетов и
не доказательство географии**: все процессы/выходы изолированы на loopback.
Тестовые approval IP в unit fixtures не считаются реальными RU-адресами.

Учёт проверен существующим `collect_traffic`: local RU, remote RU, foreign,
non-billable transit, повтор snapshot, новый process generation, смена входа,
перезапуск collector с состоянием из БД. Проверены ожидаемые точные суммы.
Эта часть использует in-memory DB; отдельный CAS assignment использует
mongomock. Долговечность/транзакции настоящего Mongo этим не доказаны.

Android instrumentation выполнена на отдельном созданном для задачи API35
AVD. После ошибки настоящего native core TUN остаётся активен с IPv4/IPv6
default routes и DNS; fresh/default/VPN-bound probes, ошибочное обновление
и stale START не открывают доступ к контрольному endpoint. После явного
disconnect endpoint снова доступен, его GUARDED_REQUESTS=0. Тест использует
managed kill-switch, а не подписанный strict enrollment и не системный
lockdown. Это не проверка смерти процесса. Созданный AVD и host fixture
остановлены по завершении; существующий пользовательский AVD не изменялся.
Последующий узкий patch статусов проверен 69 JVM-тестами; instrumentation
после него повторно не запускалась, новый APK не публиковался.

Полный backend сейчас не зелёный. 17 setup errors и 3 failures относятся
к ожидаемым старыми тестами canonical tags, отсутствующим в текущем
RU3/RU4 template; 1 failure — к прежнему ожиданию неизменённого UUID против
текущего country-scoped UUID. Ещё 8 setup errors — к точному текстовому
anchor `country=country` в infrastructure release fixture против текущего
`country=None if format == 'mobile' else country`. Эти различия существовали
в рабочей копии до данной реализации; старый template и UUID не восстановлены
ради зелёного результата. JUnit и полный лог сохранены в ignored artifacts.

Доступные внешние smoke: GET без авторизации, cookies, перехода по redirect
и сохранения тела: `ozon.ru` → 307, remote `185.73.193.68`, TLS verify=0;
`wildberries.ru` → 307, remote `185.62.202.2`, TLS verify=0. Это запросы
с рабочей станции, **не через одобренный RU-egress**; они не подтверждают
работоспособность каталога и не меняют UNVERIFIED.

## Невыполненные проверки и ограничения

- Настоящий Mongo replica set: Docker daemon недоступен. Нет доказательства
  commit/dedup при crash, write failure и восстановлении БД; платящий пилот
  до этой проверки запрещён планом приёмки.
- Физический OpenWrt: отсутствует разрешённый тестовый стенд. Не измерены
  boot/reboot, nft/forwarding, flow offload, реальный WAN/IPv6 pcap и память.
  Preflight отклоняет неподходящую версию и обнаруженный flowtable, но это
  не заменяет проверку аппаратного ускорения. Добавлен openssl-util в lock;
  установка пакета на реальном устройстве не выполнялась.
- Семь native ucode тестов пропущены: интерпретатора ucode нет на macOS.
  Fixtures для целевого устройства сформированы существующими тестами.
- Android: retained TUN при ошибке native core проверен; уничтожение процесса,
  always-on/lockdown, Wi-Fi↔mobile и reboot на реальном устройстве ещё нет.
  Нельзя обещать защиту после отключения системного lockdown владельцем.
- Нет проверенного foreign split с устойчивой доменной provenance; ECH,
  shared CDN, HTTP/2 coalescing, реальный QUIC/HTTP3, внешний DoH/DoT и CNAME
  в приложениях не прошли полную совместимость. UDP echo не является QUIC.
- Нет измерения отказ → новое успешное соединение ≤60s с настоящим scheduler,
  доставкой и reset открытых TCP/QUIC. Изолированный test перезапускает core,
  но не подтверждает поведение долгоживущей HTTP/2/QUIC сессии на устройстве.
- Нет реальных измерений одобренных RU IP. Не выпущены signing key, trust
  anchor build, enrollment и recovery build. `validate_recovery` проверяет
  контракт; он не доказывает работоспособность всех rollback pipelines.
- Полный control-plane outage на реальных клиентах не испытан; локальный
  antirollback/cache и отклонение испорченной/пониженной политики проверены
  модульно. Production write concern и восстановление политики не проверены.

## Воспроизведение и подготовка изолированного стенда

Из корня репозитория, без изменения production:

```sh
.venv/bin/python -m pytest -q production/tests/test_pinned_ru_policy.py production/tests/test_pinned_ru_delivery.py production/tests/test_pinned_ru_accounting.py
XRAY_TEST_BINARY="$PWD/artifacts/pinned-ru-stage1-20261113/tools/26.10.21/xray" .venv/bin/python -m pytest -q production/tests/test_pinned_ru_xray_runtime.py
XRAY_TEST_BINARY="$PWD/artifacts/pinned-ru-stage1-20261113/tools/26.10.31/xray" .venv/bin/python -m pytest -q production/tests/test_pinned_ru_xray_runtime.py
.venv/bin/python -m pytest -q routers/firmware/tests routers/firmware/build
npm --prefix routers/firmware/ui run build
.venv/bin/python deploy/teavpn/prepare_pinned_ru_stage1.py --output artifacts/pinned-ru-stage1-20261113/review-new
```

Финальная локальная подготовка уже лежит в
`artifacts/pinned-ru-stage1-20261113/prepared-final/`: backend package, router
runtime/contract, policy template и пустые trust anchors. Отчёт подготовки
содержит `production_ready=false`, `activated=false`,
`strict_split_supported=false`. Секретов владельца там нет. Каталог и APK
исключены `.gitignore`; их не добавлять в Git.

Для проверки кандидата с одобренными тестовыми данными (пути — placeholders,
готового production manifest здесь нет):

```sh
.venv/bin/python deploy/teavpn/prepare_pinned_ru_stage1.py --output artifacts/pinned-ru-reviewed --public-key /secure/reviewed-policy-public.pem --key-id reviewed-key --snapshot /secure/test-gateway-current.json --manifest /secure/test-strict-manifest.json --xray /path/to/pinned/xray
/path/to/pinned/xray run -test -config artifacts/pinned-ru-reviewed/gateway-candidate.json
```

Compiler требует отдельный уже подготовленный inbound и явный approved
egress receipt, не придумывает transport secrets. `--public-key` добавляет
только публичные anchors; Android затем пересобирается с подготовленными
assets. Backend подписывает ключом из root/private файла:
`TEAVPN_PINNED_RU_SIGNING_KEY_FILE`, `TEAVPN_PINNED_RU_KEY_ID`.

На отдельном подготовленном тестовом gateway, с установленным backend package
в `PYTHONPATH`, root-only role/manifest и существующими operator credentials:

```sh
PYTHONPATH=/opt/teavpn/api python3 /opt/teavpn/deploy/pinned_ru_monitor.py --role /etc/teavpn/relay-role.json
PYTHONPATH=/opt/teavpn/api python3 /opt/teavpn/deploy/pinned_ru_monitor.py --role /etc/teavpn/relay-role.json --coordinate
PYTHONPATH=/opt/teavpn/api python3 /opt/teavpn/deploy/pinned_ru_monitor.py --role /etc/teavpn/relay-role.json --apply
```

Первая команда не применяет routing. `--apply` изменяет gateway; здесь она
**не выполнялась**. До неё нужны независимый guard, управляемый тестовый
endpoint, backup текущего совместимого состояния и проверенный root manifest.
Scheduler 15s устанавливается только на этом стенде после ручного прогона;
измеряются timestamp отказа, NODE_DOWN, применения/reset и нового endpoint
ответа. Не переносить эти команды на production как готовую инструкцию релиза.

Android локально собирается из `mobile/android` с JDK17 и Android SDK:

```sh
./gradlew :app:testWebsiteDebugUnitTest :app:assembleWebsiteDebug :app:assembleWebsiteDebugAndroidTest :app:assembleGooglePlayDebug :app:assembleRustoreDebug
adb -s emulator-5580 shell am instrument -w -e class app.teavpn.android.vpn.NativeCoreLoadTest app.teavpn.android.demo.test/androidx.test.runner.AndroidJUnitRunner
```

Managed guard test дополнительно требует отдельного emulator AVD, разрешения
VPN только на нём и loopback fixture `mobile/android/scripts/managed-guard-fixture.py`.
Его opt-in: `-e managedVpnFailureE2e true -e class app.teavpn.android.vpn.ManagedVpnFailureTest`.
Эта фикстура не содержит аккаунтов и не подключается к внешнему VPN.

## План пилота и безопасного отката

1. На изолированном стенде подтвердить исходящие RU IP, основные/резервные
   узлы и UDP. Явно согласовать ограничение all-public-RU; foreign split
   остаётся заблокированным до устранения FakeDNS/coalescing блокеров.
2. Проверить настоящие Mongo-транзакции, повтор/перезапуск учёта, смену входа
   и однократное списание; настроить и испытать подтверждение записи политики.
3. Выпустить подписанные тестовые policy/Android/router сборки с trust anchor.
   Проверить API35 и выбранное физическое устройство с always-on+lockdown,
   OpenWrt с отключённым offload, packet capture, reboot и отказ control plane.
4. Измерить ≤60s, обновление при открытых TCP/QUIC, отзыв RU IP и отказ обоих
   RU при здоровом FOREIGN. Проверить отсутствие WAN/foreign на интерфейсах,
   а не только содержимое конфигурации или ответ endpoint.
5. Подготовить проверенную recovery-сборку и набор из backend/compiler/
   android/router/database/active_rules, seed digest и совместимой schema.
   Несовместимый target отклонять. Router OTA проверяет runtime hashes;
   возврат к legacy routing для сохранения доступности недопустим.
6. После отдельного разрешения владельца подключить малую неплатящую пилотную
   группу. Старые ключи и конфиги инвентаризировать; после обновления клиента
   и подтверждения guard отдельно согласовать их отключение и сброс сессий.
   API gate сам по себе не закрывает старые сохранённые соединения.
7. Безопасный rollback политики — новая монотонная версия с прежним безопасным
   RU/BLOCK содержимым. Не снижать локальный floor, не удалять enrollment
   marker и не открывать bypass. При отсутствии совместимого recovery держать
   BLOCK и сохранять узкий локальный доступ для восстановления.

До закрытия перечисленных проверок этот результат является проверяемым
локальным кандидатом и безопасной ограниченной реализацией, а не приёмкой
полной маршрутизации или разрешением на production/paying pilot.
