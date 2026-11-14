# PINNED_RU: операционный статус выпуска 14.11.2026

Этот отчёт описывает подписанный Android-выпуск, физическое обновление AX3000T,
проверки клиентов и действующий мониторинг. Он дополняет
[приёмку ядра и постоянных шлюзов](PINNED_RU_COMPLETION_2026-11-14.md).
Результаты ниже разделены на подтверждённые и ожидающие фактической проверки.
Массовая миграция пользователей и отзыв существующих ключей не выполнялись.

Исходное дополнение к ТЗ разделяло приёмку: реализовать этап 1, подготовить
основу этапов 2/3. Маршрутизация всех 50 обязательных доменов относится к
первому этапу и не переносится на будущее. Центральный browser worker уже
развёрнут, но подтверждённые публичные каталожные сценарии всех сервисов,
дополнительные платформы и массовый rollout не объявляются завершёнными.
Контур инвесторского показа описан в [отдельном сценарии](INVESTOR_DEMO_2026-11-14.md).

## Опубликованный Android

Официальный APK 0.2.4, versionCode 6, package `app.teavpn.android` опубликован
на обоих HTTPS-хостах. Проверено полное скачивание всех **139 650 257 байт**:

- [TeaVPN-Android-0.2.4.apk](https://teavpn.cc/downloads/apps/20261114/TeaVPN-Android-0.2.4.apk).
- SHA256 APK: `3a6e24d84266c4fdfbeb712e4b1fd88e5fd3ee5730aeae796ab1a60156e4931e`.
- SHA256 сертификата: `2f10e06c88a0c2aeeb56930c65ed22e96c7bfd5330afe9716a569e3705dfb16b`.

Сборка подписана RSA4096, `debuggable=false`; выравнивание native-библиотек
16 KiB проверено для четырёх ABI. На API35 emulator прошли семь проверок
подписанного release-приложения. Неверный сертификат и отсутствие необходимого
флага кандидата отклоняются release gate. Приёмка на физическом Android-телефоне
этим результатом не подтверждается.

Прежняя demo-сборка использовала `app.teavpn.android.demo` и другой сертификат.
Официальное приложение устанавливается отдельно и требует входа заново;
незаметного обновления demo на release нет. Страница приложений опубликована
на обоих web-хостах с новым APK и объяснением установки официального приложения.

Ключ и пароль вынесены из репозитория в локальное хранилище
`~/.config/teavpn/android-release`. Существует дополнительная копия на том же
Mac. Это **не резервная копия на другом устройстве**; независимый off-device
backup ключа остаётся необходимым операционным действием. RuStore APK и Play AAB
собраны и подписаны, но публикация в магазинах этим отчётом не подтверждается;
Play App Signing ещё не настроен.

Receipts находятся в ignored-каталогах `artifacts/android-official-release-20261114/`
и `artifacts/pinned-ru-followup-20261114/apps-public-https-proof.json`.
Контракт сертификата: [android-signing-lock.json](../mobile/android/docs/native/android-signing-lock.json).

## Физический AX3000T

Пользователь разрешил прошивку Xiaomi AX3000T RD23. Обновление выполнено
с сохранением настроек и предварительно проверенными резервными копиями вне
роутера. После перезагрузки подтверждены OpenWrt 25.12.6, kernel 6.12.112,
runtime 0.2.0 и Strict preflight. Затем установлен узкий проверенный hotfix
runtime **0.2.1** из
[`4172e4c`](https://github.com/nikolasVO/teavpn/commit/4172e4c): три файла,
точный CAS, резервная копия и restart собственного сервиса. Он сохраняет
буквальное назначение вложенного TLS-соединения: legacy sniffing выбирает
маршрут с `routeOnly=true`, не подменяя адрес его SNI. Strict FakeDNS-настройки
с восстановлением домена не изменены. Все 32 защищённых записи, native core,
настройки и ключи сохранены; новый фактический PID Xray и применённая конфигурация
проверены. После hotfix основной VPN снова подключился без ошибки; последующая
read-only сверка подтвердила выбранную на устройстве Германию и состояние
`connected=true`, `last_error=null`. Пользовательский выбор страны сохраняется.

| Проверка | Подтверждённый результат |
| --- | --- |
| SHA256 sysupgrade-образа | `c99ec9c36e21be2517b8ab09336b904452d8ad7b65e8df2fda60eb3b73b428d9` |
| SHA256 установленного native core | `f4cd119a271d7d618771c053e36ee9320e590540df1722989993a2b8fe85c8ef` |
| Сохранённые критические файлы | 26 точных совпадений |
| Установленный overlay | 47 live-файлов и один проверенный ROM-файл |
| Сеть и доступ | PPPoE WAN, LAN, обе радиосети, сохранённый SSH pin |
| UI / исходящий TLS | HTTP 200 / HTTP 200 |
| Firewall | Таблицы `fw4` и `teavpn` присутствуют |
| Persistent allocator | Не пересоздавался |

Одноразовый migration hook присутствует в ROM и уже потреблён в live overlay.
Временные scratch-пути после прошивки отсутствуют. Этот результат доказывает
установку, сохранение настроек и работоспособность сети. Свежий Strict-профиль
с реальным подписанным API binding и учётом на этом устройстве проверяется
отдельным пилотом ниже.

Ignored backup и отчёты: `artifacts/router-strict-flash-20261114/`, включая
`summary.json`, `postflash-final.json`, конфигурационный и полный state backup.
Пароли WAN, Wi-Fi, приватные ключи и содержимое архивов в Git не включены.

### Комплект Mac для текущего устройства

Прежний `investor-mac/TeaVPN-Update-Mac.zip` содержал старый runtime и два
target других устройств. Для текущего AX3000T он не подходит. Новый приватный
комплект:
`routers/firmware/artifacts/investor-current-mac-20261114/TeaVPN-Current-RD23-Mac.zip`,
309 739 байт, SHA256
`8f6a04701616a5e7098fba553e315798f580d9162ce1fec86cd749c368dc8e04`.
Исходники комплекта и тесты закреплены в
[`3fe4a0b`](https://github.com/nikolasVO/teavpn/commit/3fe4a0b).

Он проверяет уже установленный runtime и при необходимости подключает только
management. Перезаписи runtime/core, перепрошивки или downgrade в нём нет.
Фактический `--check` на устройстве прошёл: 40 публичных runtime-файлов,
native Xray, metadata, policy anchor и один потреблённый hook в ROM совпали;
защищённые файлы, PID/start ticks и постоянное состояние сохранились.
SSH fingerprint проверен до аутентификации, own staging удалён. HTTP-запросов
управления, изменений облака и записи runtime при этом было ноль.

Идентификация явно использует paired device ID, проверенный SSH pin и реальный
MAC. Физический serial на этой модели не доступен и не выдумывается. Вариант
образа `python_probe` соответствует исходному canonical image: native Xray
обязателен, отсутствие опциональных `teavpnd`/`native.json` проверяется явно.
Для образа `native_teavpnd` оба бинарника и metadata остаются обязательными.
Отсутствующий файл не превращается в автоматический пропуск проверки.

У текущего роутера management уже активен. Read-only сверка подтвердила
единственную inventory-запись и точное совпадение agent/router/token hash;
последний контакт свежий, ошибки нет. Новые inventory, enrollment-коды
и повторная регистрация для него не создавались. Receipt:
`routers/firmware/artifacts/investor-current-mac-20261114/private/actual-check.json`.

## API, web и отдельные шлюзы

Изменения Android/прошивки закреплены коммитом
[`4c9649f`](https://github.com/nikolasVO/teavpn/commit/4c9649f).
Backend service monitor и exact-IP overlay — коммитом
[`10bb850`](https://github.com/nikolasVO/teavpn/commit/10bb850).
Этот первый API-релиз активирован на primary и standby: существующие 250 маршрутов,
health, readiness и авторизация прошли deployment gate на обоих хостах.
Затем на обоих хостах активирован
[`71f6718`](https://github.com/nikolasVO/teavpn/commit/71f6718): deployment gate
проверил 261 путь, включая 98 API Python-файлов, два JSON и четыре web-файла.

Независимый read-only smoke первого релиза на каждом API проверил шесть анонимных
GET → 401 и шесть GET настоящего действующего superadmin→200. Все ответы имеют
`Cache-Control: no-store`. Каталог содержит 50 сервисов, без выдуманных VERIFIED.
Четыре публичных инфраструктурных web-файла получены через HTTPS и совпали
с опубликованными SHA256. JWT создавался только в удалённой памяти на 120 секунд;
новые администраторы и записи в БД не создавались.

Действующего support-аккаунта в production нет. Поэтому production-матрица
support read 200 / write 403 не выдаётся за выполненную. HTTP-тесты исходного API
проверяют её на disposable БД; production отдельно отклоняет JWT существующего
superadmin с подменённой ролью support, возвращая 401/no-store после live DB check.
Тот же независимый smoke повторён на `71f6718` на обоих API: все 12 GET-проверок
на каждом хосте прошли, SHA исходных API-файлов и четырёх публичных HTTPS assets
совпали. Первый receipt сохранён отдельно как `production-api-readonly-10bb850.json`;
`production-api-readonly.json` содержит последнюю проверку.

Постоянная отдельная инфраструктура RU3/RU4 и защищённые выбранные DE/NL/PL
выходы уже приняты предыдущим сетевым и биллинговым прогоном. Подробности,
результаты RU failover/BLOCK и majority→ACK находятся в предыдущем отчёте.
Новые 21 root-helper файла установлены на всех семи узлах после свежего полного
CAS и чтения gateway state под shared lock; legacy конфигурации, PID и ключи
сохранены. Два controller broker перезапущены, sockets готовы. Два выделенных
Strict gateway unit перезапущены: реальная проверка подтвердила compiled/applied
generation, cgroup, inode и native SHA; legacy процессы остались прежними.
Финальная поставка `71f6718` также принята на всех семи узлах: 21 файл на каждом,
полный CAS сохранён. Новая проверка рабочего профиля подтвердила, что marker
Strict сохраняется центральным sync, а его UUID не появляется в legacy
TLS/REALITY/Hysteria/AWG. Root-owned монотонный owner floor запрещает downgrade
при исчезновении marker. Изменения старых пользовательских ключей не требовались.

Read-only receipts: `artifacts/pinned-ru-monitor-20261114/backend/production-api-readonly.json`.
Приватные материалы deployment остаются в ignored `artifacts/pinned-ru-followup-20261114/`.

Финальная независимая read-only сверка подтвердила 21 helper × 7 узлов,
два действующих API с обычной HTTPS-проверкой health/ready, неизменные PID/start
ticks legacy Xray и готовые поколения отдельных gateway. Worker совпал
с окончательным исходным `71f6718`, включая `RuntimeDirectoryPreserve=yes`;
старая freeze-запись его unit предшествовала этому исправлению и не используется
как финальный эталон. Mongo heartbeat свежий, свободный global lease,
оставшихся namespace и ownership marker нет.

Байтовый hash двух legacy routing JSON за время сверки изменился штатным
`ru-fallback-auto`: у одного правила стало шесть доменов вместо одного,
точно по текущей root-policy. Семантическая сверка резервной и действующей
конфигурации подтвердила неизменность inbound/outbound и 225 credential rows;
свежие Strict UUID отсутствуют во всех legacy credentials. Это изменение
фонового правила не выдаётся за побайтовую неизменность всей конфигурации.
Receipt: `artifacts/pinned-ru-followup-20261114/browser-worker/final-semantic-readonly.json`.

## Публичный Strict-вход через HTTPS

Первый свежий пилот выявил транспортный таймаут до VLESS/FakeDNS: TCP к
RU3:9443 устанавливался, но TLS из клиентской сети не завершался. Те же TLS
проверки с RU3, RU4 и DE прошли с обычной проверкой сертификата. Отрицательные
результаты сохранены; они не выдаются за неисправность восстановления домена.

Исправление закреплено коммитом
[`22952e8`](https://github.com/nikolasVO/teavpn/commit/22952e8).
На RU3 установлен отдельный XHTTP-вход через существующий HTTPS frontend:
`193.106.175.39:443`, TLS SNI `teavpn.cc`, путь
`/api/teavpn-pinned-ru/stream/`, mode `packet-up`. Nginx передаёт только этот путь
в отдельный native core на `127.0.0.1:18082`. Доступность и принадлежность
loopback listener проверены по PID, inode и kernel socket table. TLS и hostname
verification клиента сохраняются. Внутренний RU4 TLS:9443 не менялся.

Перед установкой profiles были равны нулю; native и Nginx candidate validation,
полные base/nginx CAS, резервные копии, durable stop, restart только собственного
unit и проверка нового поколения прошли. Старые legacy config/PID, HAProxy
и существующий mobile listener сохранены; Nginx применён graceful reload.
Опубликованный APK не пересобирался. Отдельная проверка из него получила
HTTP 200 от production `/api/health` с обычным Android trust store.
Receipts: ignored `artifacts/signed-client-pilot-20261114/private-https/`.

Дополнительная проверка выявила независимую особенность окружения Mac:
уже работающий системный VPN направлял RU3-соединение через `utun225` и менял
его назначение по SNI. Контраст двух собственных TLS-соединений подтвердил
причину: обычное соединение давало 404, а привязанное к `en0` через Darwin
`IP_BOUND_IF` — 400 с `X-Padding` от нужного XHTTP listener. Системный VPN,
его настройки и глобальные маршруты не менялись.

Для host native fixture интерфейс указан только в приватной локальной
конфигурации; подписанный API route остаётся переносимым, без `en0`.
Для собственных Android AVD используется отдельный временный loopback CONNECT
broker с привязанными к `en0` upstream sockets и списком разрешённых TeaVPN
узлов TCP443. Он не завершает TLS и не читает HTTPS payload. Контроль через
него подтвердил обычную TLS-проверку RU3, production API 200 и отказ для
постороннего назначения. Фактический native FakeIP→домен→RU3→Ozon TLS-запрос
завершился HTTP 307 с ненулевыми Stats именно свежего профиля; это доказывает
маршрут и восстановление домена, но не доступность публичного каталога.

Свежий signed-APK прогон отдельно подтвердил безопасную обработку старого
Java DNS-кэша: сохранённый реальный IP control-plane hostname без действующего
FakeIP-контекста вышел через RU3 как UNKNOWN. Для доказательства выбранного
зарубежного выхода тест делает новый запрос через настоящий managed DNS
туннеля и соединяется с полученным FakeIP, сохраняя TLS hostname verification.
Нативный TUN, системные always-on/lockdown и применённая версия политики
проверяются по фактическому состоянию приложения и Android.

### Фактический прогон подписанного APK

Неизменённый опубликованный APK прошёл полный instrumentation-прогон на
собственном API35 AVD: **JUnit OK, 1 test, 91,327 с**. Проверены настоящий
email/password login через production HTTPS API, подписанная политика,
фактическая applied version, native core/TUN и включённые системные always-on
и lockdown. Свежий DNS-запрос выполнен через управляемый DNS; DNS- и TCP-сокеты
теста привязаны к настоящему VPN `Network`, как в production probe.

Контролируемый endpoint подтвердил выбранный DE egress `45.129.242.244`.
Ozon вернул TLS-проверенный HTTP 302 через обязательный маршрут. Это проверка
маршрута и TLS-ответа, а не подтверждение работы публичного каталога.
Authenticated heartbeat вернул полный HTTP 200 с 17-байтным body. Тест удерживал
сессию для штатного сборщика не менее 60 с и остановил собственное ядро в finally.

Пилот использовал отдельные свежие неплатящие user/profile/grant без заказов.
После отключения выдачи gateway-профиль и credential удалены узко, с проверкой
старого credential и одновременно действующего положительного TLS-контроля.
Обычный сборщик сохранил финальную durable Stats generation с majority concern;
read-only проверка подтвердила customer usage, daily и RU3 node floors,
исключение RU4 infrastructure и удаление receipt обычным ACK. Ручных Mongo
записей байтов, operator stats/reset и прямого ACK не было. Только после этого
закрыты собственные DB fixture-записи. Existing customer/paid mutations: 0.

Receipts: `artifacts/signed-client-pilot-20261114/android-summary.json`,
`actual-android-pilot.txt`, `private-accounting/android/verified.json`
и `private-db/android/retire.json`. Исходник проверки:
[OfficialGatewayPilotTest.kt](../mobile/android/app/src/androidTest/java/app/teavpn/android/vpn/OfficialGatewayPilotTest.kt).

### Фактический прогон физического роутера

На обновлённом AX3000T прошёл отдельный managed-connection пилот с новым
неплатящим профилем. Устройство само получило конфигурацию через настоящий
authenticated HTTPS router API, проверило production policy anchor и собрало
её установленным runtime 0.2.1. Выполнялся фактически установленный native core
с SHA `f4cd119a…`, без замены бинарника.

Managed FakeDNS → точный DE egress и Ozon TLS HTTP 302 подтверждены. Подписанная
версия отмечена applied. После настоящего restart отдельного native процесса
адрес сохранился, старый FakeIP до нового DNS-запроса блокировался. Удаление
checkpoint собственного временного allocator привело к отказу запуска без
автоматического пересоздания; сохранённый policy floor не откатился.

Пилот использовал аутентифицированный loopback SOCKS/DNS и собственный временный
state directory. Это **не проверка нового Strict-перехвата всей домашней LAN**.
Сетевой firewall/forwarding/SIGKILL тест реального роутера описан в предыдущем
отчёте отдельно. В новом прогоне LAN interception, текущая fleet-привязка,
32 защищённых файла, постоянные пути и основной процесс TeaVPN не изменились;
собственный native процесс и временный каталог удалены в finally.
Receipt: `artifacts/signed-client-pilot-20261114/router-summary.json`.

Выдача fresh-профиля затем отключена; отдельный gateway выполнил durable stop
и узко удалил собственный профиль/credential. Штатный сборщик подтвердил
финальные счётчики одной process generation в majority Mongo snapshot,
customer usage, daily и RU3 node floors; RU4 infrastructure не списывалась
пользователю. Read-only наблюдение увидело удаление receipt обычным ACK через
13 опросов, около 24 с. Operator stats/reset, прямой ACK и ручная запись байтов
не выполнялись. Scoped DB retirement подтвердил fresh-only, existing modified 0,
paid orders 0. В финале RU3 customer profiles/credentials 0, RU4 infrastructure
profile 1. Receipts: `private-accounting/openwrt/verified.json`
и `private-db/openwrt/retire.json` в том же ignored-каталоге.

### Пользовательский проход Android

На отдельном собственном API35 AVD выполнен настоящий вход подготовленного
аккаунта через email/password UI. На экране получены бессрочная подписка,
один активный профиль и безлимитный трафик. Затем через публичные touch/swipe
действия выбрана DE, нажата кнопка подключения и принято системное VPN-разрешение.
Экран показал «VPN ВКЛЮЧЕН»; Android dumpsys независимо подтвердил VPN transport
и настоящий TeaVpnService. Кнопка отключения вернула приложение в OFF.
Для показа сохранена только новая собственная сессия; независимая majority
сверка подтвердила её владельца и неизменность существующей подписки/профиля.

Этот проход подтверждён ручными ADB touch-действиями и состоянием ОС,
**не успешным JUnit UI-тестом**. Попытки нового UI-автотеста останавливались
на accessibility/scroll/перекрытии нижней навигацией и сохранены как отрицательные
receipts. Непрошедший UI-harness исключён из исходников выпуска и оставлен
в ignored forensic-каталоге. Успешный Strict instrumentation-тест выше имеет
отдельный JUnit PASS. APK в обоих случаях тот же опубликованный подписанный файл.

Receipts и изображения: `artifacts/signed-client-pilot-20261114/investor-ui-summary.json`,
`investor-manual-connected.png`, `investor-live-home.png`.
Для текущего Mac подготовлен `START-INVESTOR-DEMO.command` в том же каталоге:
отдельный сохранённый AVD, проверка SHA установленного APK, ограниченный
сетевой мост и открытие приложения. На небольшом экране кнопка подключения
расположена ниже — до неё нужно прокрутить страницу.

Повторное открытие GUI выявило ранний неуспешный запрос аккаунта после холодной
загрузки AVD; реальная кнопка «Обновить» восстановила данные без нового входа.
Read-only DB check подтвердил действительность прежней сессии. В локальный
launcher добавлено ограниченное ожидание сети/DNS перед открытием приложения;
при новой загрузке он перезапускает только собственный процесс приложения,
если VPN service отсутствует, сохраняя userdata и сессию. Новый фактический
cold-start прошёл без ручного обновления: snapshot загружен, DE выбран,
кнопка подключения доступна, VPN OFF. Тестовый instrumentation package удалён
только с этого AVD. Существующий системный VPN Mac не изменён. Receipt:
`artifacts/signed-client-pilot-20261114/investor-gui-ready.json` и PNG рядом.

### Обнаруженная граница TLS-закрытия

Первоначальный тест ошибочно читал heartbeat до EOF, хотя полный ответ уже
закончился по `Content-Length`. Дополнительное чтение получало Conscrypt
`BAD_RECORD_MAC/BAD_DECRYPT`. Исправлен именно HTTP parser теста: один корректный
Content-Length, ограниченный размер, проверка полного body, отклонение
дублирующего Content-Length и сочетания Transfer-Encoding/Content-Length,
ограниченная обработка промежуточных ответов. TLS-ошибка или EOF до конца body
по-прежнему завершают проверку ошибкой. Отдельный framing-тест прошёл.
Close-delimited echo требует чистого EOF; Ozon проверяется только до окончания
TLS-проверенных заголовков. Исключения TLS не подавляются.

[RFC 9112, §9.8](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.8)
различает полный HTTP-ответ и ожидание TLS closure alert. Однако BAD_RECORD_MAC
не объявляется обычным отсутствием close_notify. Причина наблюдаемой ошибки
закрытия **не установлена**: direct-en0 GET health завершился чистым TLS EOF,
а неавторизованный POST heartbeat дал полный 401 и SSLEOFError; через отдельный
native SOCKS маршрут тот же POST дал полный 401 и OpenSSL record-layer error.
Следовательно, результат не позволяет приписать причину только Android TUN.

Отдельный Go overlay-тест фактического TCP-компонента проверил четыре размера
downlink, последнюю порцию непрозрачных байтов, задержанный ACK, повтор FIN и точные байты;
обычный и race-прогоны прошли. Он не доказывает корректность TLS shutdown.
Опубликованный APK и закреплённые native binaries не менялись на основании
неподтверждённой гипотезы. Полный прикладной ответ подтверждён, чистое закрытие
каждого TLS POST не гарантируется; отрицательные forensic receipts сохранены
в `direct-closure-control.json`, `private-cloud/android/attempt-4/`
и `private-tcp-audit/` того же ignored-каталога.

## Центральный browser monitor

Дорогостоящие проверки вынесены из API в отдельный root-supervisor и Chromium
в одноразовом namespace без внешнего интерфейса/маршрута. Renderer и CONNECT
adapter работают разными непривилегированными пользователями; брокер с отдельной
SSH identity проверяет HTTPS443, разрешённые домены, все DNS-ответы и точный IP
соединения. Пользовательские cookies, ключи и история браузера не используются.
Вход, покупки, POST-действия и обход CAPTCHA не входят в сценарий.

В production установлен собственный HTTPS IP-observation endpoint. Он возвращает
socket peer Nginx, игнорирует forwarded-заголовки, имеет no-store и действующий
rate limit. Worker требует точный конечный URL этого endpoint и совпадение
полученного IP с разрешённым egress перед классификацией сервиса.

Период по умолчанию — 30 минут, global parallelism 1. Для service/IP denial нужны
первое подозрение и ещё два независимых подтверждения с интервалом не менее 60 с,
проверенный сценарий, точный egress и сопоставимый работающий контроль.
CAPTCHA, 429, auth, голый 403, неопределённый HTTP 200 и отказ всех точек не
превращаются автоматически в доказательство VPN-блокировки. Нет residential
control — не заявляется residential-доказательство и снижается уверенность.

Успех свежий 8 ч, затем STALE_AVAILABLE; после 24 ч создаётся предупреждение.
Неизвестность или устаревший успех сами по себе не запрещают здоровый RU.
Подтверждённый отказ исключает только конкретную service/exact-IP связку на TTL;
ручной запрет действует до ручного снятия. Node health 15/3/3 остаётся отдельным.
Revision и полный digest-bound overlay публикуются атомарно; root controller
читает их из доверенной БД, API не передаёт произвольный route payload.

Изолированный Chromium fixture прошёл 12 сценариев, включая отказ, challenge,
auth, timeout, SSRF/redirect/subresource guard и cleanup. Отдельная реальная
Mongo replica проверила восемь queue/lease/CAS/IP/environment случаев; тестовая
БД и собственный контейнер удалены. В Linux fixture настоящий native core
прошёл три поколения: no-op сохранил PID, denial закрыл прежний процесс за 0,246 с,
сохранил ненулевую durable Stats receipt, другой сервис продолжил работу,
снятие ограничения восстановило сценарий. Это изолированный callback fixture,
а не измерение production systemd SLA или публичного geo/TLS-маршрута.

Все 50 начальных профилей честно `UNVERIFIED`. Ozon и Wildberries включены для
безопасных попыток каталожного сценария; это не означает подтверждённую работу
их каталогов с каждого выхода. AUTO_RU начинается с observe. Enforce отклоняется
без необходимого подписанного дополнительного правила и applied receipts.
Зависимость ресурса страницы остаётся CANDIDATE: она не становится обязательной
от одного наблюдения и требует доказательства и подписанной политики.

Production worker принят под фактическими systemd limits: unit active/enabled,
рестартов 0. Обычная очередь сохранила шесть результатов и шесть health-записей
с majority read concern; во всех шести проверках подтверждён точный observed IP.
Все результаты остаются `UNVERIFIED`, публичный каталожный сценарий не объявлен
проверенным. Опубликованная и применённая revision совпали: 5/5, ошибок публикации
нет. AUTO_RU остаётся observe, candidate-маршрутов применено 0. После завершения
работ namespace не осталось; idle memory около 32,7 MB. Legacy конфигурации
и процессы четырёх проверенных узлов сохранились.
Receipts: `artifacts/pinned-ru-followup-20261114/browser-worker/final-browser-summary.json`
и `normal-worker-majority-proof.json` в том же ignored-каталоге.
Подробности: [SERVICE_BROWSER_MONITOR.md](SERVICE_BROWSER_MONITOR.md).

## Текущая приёмка и внешние границы

| Область | Статус на момент этой записи |
| --- | --- |
| Подписанный website APK и обе HTTPS-копии | PASS |
| Физическая прошивка AX3000T и восстановленная сеть | PASS |
| Два новых API и инфраструктурный web sidecar | PASS |
| Root-helper files 21×7 | PASS; controllers 2/2 и dedicated gateways 2/2 после restart готовы |
| Backend monitor/overlay/policy | 68 focused tests PASS; real Mongo 8 PASS; Linux core fixture PASS |
| Chromium isolation/classification fixture | 12 сценариев PASS; production worker active/enabled; 6 обычных majority-durable результатов, exact IP 6/6, VERIFIED 0 |
| Полный backend regression после исправления HTTPS-входа | 1164 passed, 22 skipped, 0 failures |
| Полные router runtime/build suites после нового Mac-комплекта | 817 passed, 7 skipped, 855 subtests passed; skips — локально отсутствующий ucode, target fixtures сформированы |
| Frontend | 8 инфраструктурных browser tests, 495 Apps/visual assertions PASS |
| Свежий неплатящий signed-APK pilot | PASS: настоящий API, signed policy, native TUN/OS lockdown, managed DNS/DE, TLS; normal majority accounting → обычный ACK → scoped DB retirement |
| Свежий неплатящий physical-router pilot | PASS: actual API/signature/native/FakeDNS/TLS/restart/fail-closed; normal majority accounting → обычный ACK → scoped DB retirement |
| Пользовательский Android UI | PASS: actual login, подписка/профиль, DE, OS consent, native VPN connected → UI disconnect; ручной ADB/OS проход, не JUnit UI PASS |
| Повторный запуск подготовленного GUI | PASS: cold boot, прежняя сессия, данные загружены без ручного refresh, Connect enabled, VPN OFF |
| Внешний backup Android signing key | PENDING; имеющаяся копия на том же Mac |
| RuStore/Google Play publication | Не выполнялась |
| Массовая миграция/отзыв старых ключей | Не выполнялись |

Оба свежих неплатящих пилота завершены с проверенным retirement собственных
профилей и возвратом к нулю customer Strict profiles. Уже выданные legacy
конфигурации автоматически не превращались в Strict: массовый rollout требует
отдельной миграции совместимых клиентов. В финальной production-сверке enabled
Strict enrollments — 0, поскольку оба одноразовых пилота закрыты. Это статус
rollout, а не выключение обязательного seed внутри Strict-конфигурации.
Рабочий домашний LAN-профиль текущего AX3000T сохраняет свой прежний режим.
Физический Android-телефон остаётся отдельной границей
совместимости; emulator и реальный OpenWrt не заменяют такую проверку.

Протокольные ограничения persistent FakeDNS/foreign h2/h3/ECH, правила защиты
при отключённом VPN и порядок безопасного монотонного восстановления сохраняются
из [операционного руководства](PINNED_RU_STRICT.md) и документации ядра.
