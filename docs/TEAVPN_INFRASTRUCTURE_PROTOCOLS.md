# TeaVPN: протоколы, операционные инструменты и границы проверки

Дата проверки: 9 ноября 2026 года. Все действия разработки выполнены локально.
Ни один действующий сервер, интерфейс, ключ, подписка или прошивка этими
инструментами автоматически не изменён.

## Поддержка протоколов

| Протокол | API/compiler | TeaVPN Android | TeaVPN OpenWrt | TeaVPN iOS | Внешний клиент |
|---|---|---|---|---|---|
| VLESS + XHTTP + TLS | Да, включая существующие canonical tags | Существующий Xray core | Существующий Xray core | Выдача заблокирована: нет подтверждённого packet-tunnel core | Xray-совместимый |
| VLESS + REALITY / Vision | Да, переиспользован существующий протокол | Требуется проверка версии встроенного Xray | Требуется проверка версии пакета Xray | Заблокировано | Xray-совместимый |
| AmneziaWG 3.1 | Валидатор, генератор peer/config, encrypted vault, root peer helper, импорт runtime evidence | Заблокировано: в TeaVPN нет AWG core | Заблокировано в TeaVPN engine: требуется отдельная реализация и аппаратное испытание | Заблокировано | Отдельный экспорт `awg` после provisioning/runtime receipt |

XHTTP с `alpn: ["h2"]` использует существующий XHTTP/TLS поверх TCP.
Дополнительный фиктивный «TCP fallback protocol» не добавлялся. HTTP/3/UDP для
этого профиля не включается. Поддержка DPI-obfuscation не доказывает доступность
первой точки в сети со строгим allowlist.

AmneziaWG 3.1 действительно существует. Проверены upstream-поля
`HeaderProtectionKey`, `ContentPaddingAddition`, timers, `RandomTrailers` и
`DisableCookies`. Старые параметры AWG 1.x/2.x не переименованы в 3.1.
Header Protection требует S1–S4 не менее 12; ключ шифруется в vault.
Готовые сигнатуры CPS из случайных публикаций не подставляются.

Источники: [описание AWG 3.1](https://docs.amnezia.org/documentation/amnezia-wg/),
[upstream parser параметров](https://github.com/amnezia-vpn/amneziawg-tools/blob/master/src/config.c),
[версия tools](https://github.com/amnezia-vpn/amneziawg-tools/blob/master/src/version.h),
[документация XHTTP](https://github.com/XTLS/Xray-core/discussions/4113).

## Фиксированный выход RU relay

`infra_control.py prepare` создаёт отдельный UUID первого соединения и отдельный
UUID транзита для конкретного VPN profile и route digest. На входном узле
root-only manifest добавляет клиента с отдельным email и правило
`routing.rules.user -> конкретный outbound`. На зарубежном узле отдельный UUID
транзита закрепляется на `freedom`.

Приоритет: существующий API route, блокировка приватных адресов, фиксированные
user rules, прежние routing rules. Legacy balancers сохраняются. Старые UUID,
inbounds и outbounds не удаляются. Переадресация отдельных назначенных профилей
не меняет общий российский bridge для старых клиентов.

`node_control.candidate` при наличии root manifest повторно применяет overlay
после обычного sync. Без этого обычная синхронизация затёрла бы новые UUID.
Каждый новый UUID зависит от активного legacy owner UUID: disable, expiration и
quota исключают его вместе с routing rule и outbound. Сроки проверяет прежний
локальный expiry timer. Prefix email сам по себе не является авторизацией.

Шифруются оба соединения по отдельности. Российский Xray завершает первый
туннель и знает адрес конечного назначения. Скрытие назначения от российского
узла требует дополнительного сквозного туннеля до зарубежного выхода и
клиентской поддержки. Такой режим здесь не заявлен и не включён; его затраты
CPU, MTU и памяти не измерены.

## Изоляция операционных инструментов

Новые helpers устанавливаются только оператором в `/usr/local/lib/teavpn/`
рядом с `node_control.py` и `harden_xray.py`:

- `infra_bindings.py`: чистая проверка и применение additive overlays.
- `infra_node_control.py`: stdin JSON `validate/install/revoke`, общий lock,
  сверка SHA256 существующей конфигурации, `xray run -test`, private backup,
  атомарная замена и возврат при неудачном restart.
- `infra_control.py`: подготовка encrypted credentials и private node plans;
  подготовка планов отзыва без утверждения, что уже скачанные ключи отозваны.
- `infra_verify.py`: изолированный настоящий Xray, SOCKS с аутентификацией,
  HTTPS probe на root-approved endpoint, сверка измеренного egress IP.
- `infra_monitor.py`: opt-in диагностика, E2E-проверки и импорт root node metrics.
- `infra_awg_control.py`: добавление/удаление peer на **уже существующем**
  выделенном интерфейсе `awg-tea*`; не устанавливает пакеты и не меняет firewall.
- `infra_awg_attest.py`: импорт свежих, проверенных root оператором результатов
  внешнего AWG-клиента. Не подменяет отсутствующее аппаратное испытание.

API не получает sudo-доступ к этим программам. Они не исполняют произвольные
команды, не находят новые серверы и не меняют серверы у провайдера.
Пути Mongo credentials, probe allowlist и node state фиксированы. Root files
должны быть regular files, принадлежать root и иметь права 0600.

`VPN_INFRA_SECRET_KEY` — отдельный base64-ключ AES-256-GCM, ровно 32 байта.
JWT secret не используется для шифрования. Production API получает этот ключ
из защищённого окружения service manager. Root helpers также могут читать
`/etc/teavpn/infra-secret.key`. Контекст AAD привязывает ключи к route/profile/
digest, а параметры AWG к `awg:{server_id}:parameters`.
В админке и audit log сохраняются ссылки и redacted данные, не ключи.

Private operator plans и экспериментальный AWG `.conf` содержат необходимые
runtime credentials: права 0600, каталог 0700, не отправлять в git или чат,
удалять после применения и завершения проверки. PSK в AWG helper передаётся
через pipe и не попадает в argv или persistent peer metadata.

## Порядок provisioning Xray

1. Применить additive миграцию; выключатель `TEAVPN_ROUTING_POLICIES` оставить
   `false`. Создать в админке серверы и тестовый маршрут. Для новых endpoints
   указать реальные TLS/SNI/REALITY параметры.
2. На целевых узлах установить helpers и patch normal `node_control.py`.
   Сохранить root-only snapshots существующих конфигураций и актуальные
   `clients.json`. Не заменять их примером из документации.
3. На управляющей машине запустить `infra_control.py prepare ROUTE_ID PROFILE_ID
   --output-dir PRIVATE_DIR --entry-config ENTRY_SNAPSHOT
   --entry-inbound-tag EXISTING_TAG`. Для RU relay также передать
   `--exit-config EXIT_SNAPSHOT --exit-inbound-tag EXISTING_TAG`.
   Статус credentials пока `pending`; выдача клиентам запрещена.
4. Проверить соответствие каждого private plan нужному серверу. Передать JSON
   через stdin root helper сначала на exit, затем на entry.
   Сначала action `validate`, затем `install`. Helper отклонит устаревший hash.
5. В root-only `/etc/teavpn/infra-probes.json` указать для route ID объект
   `{"url":"https://CONTROLLED_HOST/ip","expected_egress_ips":["ACTUAL_EXIT_IP"]}`.
   Endpoint должен возвращать только фактический IP соединения, максимум 1 KiB.
   URL должен быть HTTPS/443 без credentials/query/redirect, DNS — public-only.
6. `infra_verify.py ROUTE_ID PROFILE_ID` создаёт verified receipts только после
   настоящего authenticated VPN transit и совпадения egress. Изменение route
   revision/node revision во время проверки отменяет receipt. Длительность
   probe хранится отдельно; она не выдаётся за RTT.
7. Активировать маршрут и назначить небольшой тестовой группе. Включить flag
   только после проверки нужных платформ. Страна — единственный выбор клиента.

Readiness действительна максимум час; профильные credentials — максимум 24
часа и не дольше подписки. Периодическая E2E-проверка обновляет readiness, пока
credentials действительны. Для более длительного пилота оператор должен
выполнить отзыв/перевыпуск. Эта консервативная граница не меняет сроки legacy
UUID и подписок.

## AmneziaWG и Xiaomi AX3000T

Upstream OpenWrt содержит профиль AX3000T MediaTek MT7981b. Совпадение торгового
названия не является подтверждением аппаратной ревизии конкретного роутера.
В [официальной инструкции Amnezia для OpenWrt](https://docs.amnezia.org/documentation/instructions/openwrt-os-awg/)
на момент проверки указаны пакеты 3.1 для 24.10.8 и 25.12.5; для другой версии
необходимо проверить актуальный build list и kernel ABI. Нельзя устанавливать
случайный `kmod` другой сборки или переименовывать `.apk` в `.ipk`.
[Определение устройства OpenWrt](https://github.com/openwrt/openwrt/blob/main/target/linux/mediatek/image/filogic.mk).

Перед испытанием нужны точная hardware revision, `/etc/openwrt_release`,
`uname -r`, architecture/package manager, свободные RAM/flash, соответствующий
3.1 kernel/userspace package и отдельный тестовый интерфейс. Throughput,
packet loss, CPU, RAM, MTU и стабильность проверить на физическом устройстве:
длительная TCP/UDP нагрузка, DNS и IPv6, отказ WAN/tunnel, reconnect, reboot,
отзыв peer и expiration. Эти измерения локальными unit tests не заменены.

`infra_awg_control` требует root-only `/etc/teavpn/infra-awg-node.json` с
`interface`, `protocol_version: "3.1"`, точным `kernel_release`,
`firewall_verified_until` и `isolated: true`. Проверяет реальные `awg --version`
и `awg showconf`; ключ Header Protection должен совпадать с подготовленными
параметрами. Peer получает только выделенные host IP, существующие peers не
заменяются. Entitlement sync снимает истёкшие или отозванные peers.

`infra_control prepare` для AWG требует `--awg-address CIDR --awg-dns IP` и
создаёт private server plan и **экспериментальный** client config.
Публичный API не выдаёт pending credential. После теста совместимого внешнего
клиента `infra_awg_attest.py` требует exact config hash, peer public key,
свежие handshake/observation timestamps, измеренный approved egress и
положительные проверки kill switch/DNS/IPv6/kernel. Receipt разрешает только
`third_party` с форматом `awg`. Запись root-reviewed evidence не означает, что
TeaVPN Android/iOS/OpenWrt научились запускать AWG.

## Мониторинг и диагностика

`infra_monitor.timer/service` поставляются выключенными. Для отдельного
пилотного запуска нужны `/etc/teavpn/infra-monitor.env` и
`VPN_INFRA_MONITOR_ENABLED=true`. `VPN_INFRA_E2E_MONITOR_ENABLED=true`
дополнительно включает реальные E2E checks подготовленных профилей.
Без root probe allowlist route не объявляется healthy.

First-hop DNS/TCP/TLS results не перезаписывают route health. REALITY требует
authenticated probe; обычный TLS к camouflage site ничего не доказывает.
UDP send для AWG не считается handshake. Измерения server и client имеют
разные `scope`/`source`; анонимный client report требует явного согласия и
не управляет failover. SSRF защищён public-only DNS answers и pin TCP/TLS IP.

`infra_node_control` action `metrics` читает `/proc`: RAM, CPU ticks и counters.
Сетевые counters выдаются только для интерфейсов из root-only
`/etc/teavpn/infra-metrics-interfaces.json` (например, фактический WAN interface).
Без явного выбора значения null: bridge/tunnel counters не складываются в
якобы реальную утилизацию WAN. `infra_monitor --import-metrics PRIVATE_JSON
--server-id REGISTRY_ID` вычисляет CPU/rates по двум измерениям одной boot
generation; reset/reboot не превращается в отрицательную нагрузку.
Количество VPN connections и packet loss остаются null без инструмента.

Выдача конфигураций и число её получателей показываются отдельно от активных
соединений. URL назначения и payload пользовательского трафика эта новая
система не собирает.

## Отзыв и откат

Отключение feature flag возвращает legacy issuing path, но **не отзывает**
ранее скачанный UUID и не удаляет peer на узле. `infra_control revoke` отключает
дальнейшую выдачу credential и готовит private node revoke plans из прежнего
plan directory и свежих config snapshots. После этого оператор применяет
планы соответствующим helpers. Пока удаление на узле не завершено, cached key
может действовать до серверного expiration. Вывод CLI прямо сообщает этот
промежуточный статус.

Root helper сохраняет предыдущие config/manifest и восстанавливает их при
неудачном запуске Xray. Root restart marker даёт expiry timer повторить restart
после остановки процесса между записью config и перезапуском службы. AWG peer
metadata записывается до kernel install, чтобы такой сбой не оставлял
неучтённый peer без expiration. Ошибка очистки AWG сообщается отдельно и не
блокирует отзыв истёкших legacy Xray identities.
При откате приложения не удалять additive collections
и не восстанавливать всю БД поверх свежих платежей. Перед откатом старого
node helper отозвать новые bindings; старые пользователи используют прежние
UUID и прежний balancer. Массовый отзыв legacy UUID требует отдельной
согласованной ротации, иначе старые сторонние клиенты потеряют доступ.

## Проверено локально

- 15 unit/integration checks: XHTTP/H2 и REALITY compilation, AWG 3.1 parameters,
  блокировка неподдерживаемых engines, AES-GCM context/tampering/key absence,
  разрешённые fallback/backoff/hysteresis, отсутствие poisoning от pending
  provisioning, consent/SSRF, fixed-exit overlay и entitlement revoke,
  AWG external evidence/runtime gates, validate-only и rollback root helper.
- Настоящий официальный Xray 26.11.9 Darwin x64: `run -test` прошёл для
  XHTTP/H2 и REALITY/Vision. SHA256 release archive проверен по upstream digest:
  `488963e676e06f5e48547f9dd38116aaca8de4234959b4272ae8f284e658dfd0`.
- Настоящая локальная цепочка из пяти Xray процессов: managed client → entry →
  TLS/XHTTP-H2 exit A, параллельно legacy client → прежний balancer → exit B.
  После остановки A managed request завершился ошибкой, хотя B остался рабочим;
  legacy request продолжил работать. Контролируемые loopback backends
  обозначают два выхода; географию и production reachability этот тест не
  утверждает. Команда: `XRAY_TEST_BINARY=... pytest
  production/tests/test_vpn_infrastructure_xray_runtime.py`.

Не проверено: действующие production endpoints, встроенные версии core на
физических Android/OpenWrt, настоящий AWG kernel/interface, AX3000T throughput
и RAM, операторы мобильной связи и строгие сетевые allowlists. Эти зависимости
нужны до активации соответствующего маршрута, а не после выдачи конфигурации.
