# Native privacy / Required Reason APIs — текущий Build12 и история

## Проверка18.12.2026: точный Build12

IPA SHA-256 `34ea67383b387d0dfb9e9d8d214fc29ec4e1477014d077eb514c2fb5d7b21b79`;
174 pinned shipping source/resource hashes совпали. Release preflight прошёл
все10 проверок входных файлов, включая обе native checksum locks и entitlements.
Это не runtime PASS и не подтверждение декларации. В конечном app12 найдены
`stat/fstat/lstat`, в tunnel12 также `fstatat`; прежние SHA manifests/числа
категорий в исторических разделах ниже не переносятся на12.

Дополнительно проверены конкретные исходные пути:

| Источник | Что установлено | Граница вывода |
| --- | --- | --- |
| Go1.27.3 `os/file_unix.go`, `newFile` | Для iOS вызов `fstat` читает `Mode & S_IFMT`, чтобы не добавлять обычные файлы/каталоги в kqueue | Этот caller не читает timestamps; не характеризует остальные Go callers |
| Go1.27.3 `net/conf.go`, `goosPrefersCgo` | iOS по умолчанию предпочитает cgo resolver | Это не доказывает отсутствие явного Go resolver в зависимостях или всех других файловых ветвей |
| Точный iOS OpenSSL `ssl/ssl_init.c` и builder | `SSL_CTX_new_ex` приводит к инициализации SSL; автоматическая загрузка конфигурации не отключена флагом сборки | Фактическое чтение файла и последующий include/stat зависят от существования/содержимого конфигурации. Это не доказанная runtime-трасса iPhone |
| OpenSSL `providers/implementations/rands/seeding/rand_unix.c` | В fallback к entropy-device `fstat` используется для идентичности device/inode; эти проверки не читают timestamps | При целевом iOS deployment>=17 доступен Apple RNG; не утверждаем, что каждый fallback исполнился или что SDK не содержит других file paths |
| `bridge.c`, `credentials` | CA/cert/key загружаются из памяти; builtin provider и проверка peer certificate сохранены | Само по себе не отключает OpenSSL config auto-load и прочие transitive paths |

Статический импорт `fstat` не является доказательством чтения времени файла или
отправки такого времени на сервер. Но полный перечень активных callers/purposes
и допустимая Required Reason декларация для12 пока **не установлены**. Поэтому
FileTimestamp не отмечен закрытым. Не подставлены C617.1/0A2A.1 и не изменены
stat results, RNG или проверка сертификатов ради прохождения формы.

Подготовлен отдельный [вопрос Apple о descriptor checks](FILE_TIMESTAMP_REVIEW_REQUEST_EN.md).
Отправка владельцем и ответ не подтверждены. Повторный физический smoke текущей12
владелец исключил из обязательных действий; это не является privacy exemption.
Если потребуется изменение native библиотеки/manifest, оно требует нового
проверенного архива; уже загруженный12 таким текстом не исправляется.

Локальный receipt: `artifacts/build12-20261218/remaining-plan-checks.json`
(ignored; без credentials). Shipping bytes этой работой не менялись.

## Исторический аудит Build7/8

> 11.12.2026: клиент и native libraries в этой итерации не менялись; проверяется
> тот же подписанный Build 8. Повторно сверены актуальные разрешённые причины
> Apple. FileTimestamp остаётся OPEN: static imports не доказывают конкретный
> runtime path, а подтверждения допустимого purpose для всех активных Go/OpenSSL
> callers пока нет. Новый reason в manifest не подставлялся. Build 9 не создавался.
> Итог восстановления: [RELEASE_RECOVERY_20261211.md](RELEASE_RECOVERY_20261211.md).


Проверены исходники, закреплённые библиотеки и **итоговые executable** подписанного
архива `20261210-035957`, не только неиспользуемые symbols в `.a`.
Receipt: `artifacts/release-blockers-20261210/native-audit.json`.
Технический аудит выполнен; соответствие File Timestamp требованиям **не закрыто**.

| Target | Встроенная библиотека | Импорты конечного executable | Текущий manifest |
| --- | --- | --- | --- |
| TeaVPN.app | TeaGOST/OpenSSL, системные frameworks | stat, fstat, lstat, sysctlbyname | CA92.1 UserDefaults; 35F9.1 SystemBootTime |
| PacketTunnel.appex | libXray/Go и TeaGOST/OpenSSL | stat, fstat, fstatat, lstat, mach_absolute_time, sysctl/sysctlbyname | Те же CA92.1 / 35F9.1 |

Manifest есть в обоих bundles, SHA-256 обоих:
`403c429ffb4044f68dbef0e94d712d1746cfe32ce2587c6512f6ede2c428034b`.
Tracking=false, tracking domains пусты; 16 collected types соответствуют текущей
privacy таблице. FileTimestamp category отсутствует. `sysctl` сам по себе не
означает измерение boot time/диска: нужно проверять конкретный selector и цель.

## Изменения кандидата Build 8 и уточнение границ

Экспортированный 0.5.0 (8) проверен по executable обоих targets: тот же список
чувствительных imports, приведённый для Build 7 в таблице выше. SHA/count новых
manifests и подписи — `artifacts/privacy-remediation-20261210/build8-verification.json`.
IPA SHA: `198750a477e835325113e574543666d15621f531a2f361fca59848996df366fe`.

Обе manifest теперь отдельные: app — 14 collected types, UserDefaults CA92.1,
SystemBootTime 35F9.1; tunnel — 6 collected types, только SystemBootTime 35F9.1.
Phone Number/Physical Address сняты после подтверждения владельца об отсутствии
выдачи и изменения client disclosure. User ID Analytics только в app; остальные
purpose F. Не переносить SHA/count Build 7 на новую сборку.

**FileTimestamp по-прежнему не закрыт; причина не подставлена.** Библиотеки не
пересобирались, native bytes сохраняют прежние статические пути. Новая Swift
сборка сама по себе их не устраняет. SDK manifest/упаковка остаются открытыми.

Повторно получены точные Go 1.27.3 sources и официальный JSON Apple с 17 reasons:
`artifacts/privacy-remediation-20261210/native-review/sources.json` и
`approved-reasons-extract.json`. FileTimestamp: DDA9.1, C617.1, 3B52.1, 0A2A.1;
SystemBootTime: 35F9.1, 8FFB.1, 3D61.1. Остальные причины не назначаются по
одному совпадению имени API.

Уточнения к прежним статическим находкам ниже:

- iOS в `net/conf.go` предпочитает cgo resolver; по умолчанию нельзя утверждать,
  что именно pure-Go ветвь читает `/etc/resolv.conf` на iPhone. Она обнаружена
  статически; исполнение конкретной ветви требует трассировки/caller audit.
- `time/zoneinfo_unix.go` исключает iOS build tag; `/etc/localtime` из этого
  файла нельзя использовать как доказательство поведения iOS-бинарника.
- `os/file_unix.go:newFile(kindOpenFile)` для iOS вызывает fstat для типа файла
  и polling. Это отдельная цель от чтения mtime. Наличие импорта не доказывает
  передачу timestamps или автоматическую применимость C617.1.
- Swift передаёт LibXray config в памяти без log/file/cert/geo assets; это
  сужает активные пути, но не закрывает transitive Go/OpenSSL callers.
- LibXray SetDNS/resolver.go для desktop/Android не доказывает PreferGo=true
  в iOS. OpenSSL config auto-load не исключён текущими build flags.

Для завершения: доказуемый call-site/runtime audit на устройстве и SDK purpose
либо воспроизводимое устранение лишних native paths; если подходящего разрешённого
reason нет, запрос разъяснения Apple/нового reason. Внешние запросы не отправлены.

## Go / libXray

arm64 libXray SHA-256 `6e18c78eb4eb50dd45eca739809f00a4e1760391cbb2c2eed3c6c0116df84e66`
совпадает с core-lock. Единственная отдельная строка toolchain version —
**go1.27.3**. Локальный старый source cache содержит Go 1.27.4, поэтому для
этого аудита отдельно загружены и захешированы файлы **go1.27.3**, не выдана
соседняя версия за исходники бинарника. libXray go.mod закрепляет Xray-core
`a4a3dff5b20c2faae567b742c172c7b95e75c083`; полный lock см. ENCRYPTION_REVIEW.

Конкретные пути в Go 1.27.3:

- `net/dnsconfig_unix.go`, `dnsReadConfig`: открывает resolver config, вызывает
  `file.Stat()` и читает `ModTime()`. `net/dnsclient_unix.go` повторно проверяет
  mtime для обновления resolver cache. Это системный `/etc/resolv.conf`.
- `net/hosts.go`, `readHosts` → `net/parse.go`, `stat`: размер и mtime системного
  hosts file используются для cache invalidation.
- `os/stat_darwin.go`, `fillFileStatFromSys`: переносит `Mtimespec` в `modTime`.
  Следовательно, нельзя утверждать, что любой Go stat читает только тип файла.
- `runtime/sys_darwin_arm64.s`, `nanotime_trampoline`: вызывает
  `mach_absolute_time`; таймеры/scheduler/network deadlines используют monotonic
  elapsed time. Swift lease deadlines и tap intervals также используют uptime.

Это статически найденные реализации и imports, **не новая runtime-трасса всех
ветвей на iPhone**. Например, cgo resolver может обходить Go resolver на части
сетевых путей; это не доказывает удаление соответствующих APIs из executable.
Отправки raw boot time/mtime серверу в Swift transport контрактах не найдено.
Go runtime и все transitive paths дополнительно требуют проверки поставщика;
наличие supported reason у таймеров не оправдывает произвольное другое применение.

Primary source: [Go 1.27.3 DNS config](https://github.com/golang/go/blob/go1.27.3/src/net/dnsconfig_unix.go),
[hosts](https://github.com/golang/go/blob/go1.27.3/src/net/hosts.go),
[Darwin runtime](https://github.com/golang/go/blob/go1.27.3/src/runtime/sys_darwin_arm64.s).

## OpenSSL / GOST в обоих targets

TeaGOST device archive SHA-256:
`196e66a53f2777576eb69425664f46785fb89cac75dc68711673d6ebdcbc62d8`.
Pinned source/build receipt совпадают с builder и bridge. Configure использует
`no-shared no-tests no-module no-dso`; **no-autoload-config не задан**.
Наличие статического provider не доказывает отсутствия всех file API paths.

В точном OpenSSL source tree `artifacts/gost-bridge/ios-arm64/openssl/`:
`crypto/conf/conf_def.c` stat для include; `crypto/x509/by_dir.c` stat/lstat
certificate paths; randfile и seed-device code fstat; file-store stat.
`crypto/armcap.c` sysctlbyname определяет возможности CPU. Это не геолокация
или доказанное fingerprinting. Bridge загружает CA/cert/key из памяти и builtin
GOST provider, но окончательно исключить config auto-load/прочие file paths
одним просмотром bridge нельзя. Нужны linker/call-site audit + runtime trace
на устройстве либо воспроизводимая сборка с исключением неподходящих ветвей.
Нельзя менять fstat result/подставлять фиктивные timestamps ради анкеты.

## Решение по каждому Required Reason category

| Category | Рекомендация | Подтверждение / незакрытая граница |
| --- | --- | --- |
| UserDefaults | CA92.1 сохраняется для собственного app storage | Settings, consent, account preferences; в Build 8 extension имеет отдельный manifest и не объявляет UserDefaults без использования |
| SystemBootTime | 35F9.1 соответствует измерению интервалов/таймеров | Swift deadlines/Brew/polling и Go monotonic timers. Не отправлять raw uptime/boot time; проверить прочие native callers перед окончательным approval |
| FileTimestamp | **Не добавлять произвольный reason**; release blocker обоих targets | В конечных binaries есть stat APIs; системные resolver/config paths не являются app/group container. C617.1 это не покрывает; DDA9.1 не подходит, даты не показываются; 3B52.1 нет user-selected files; SDK-wrapper 0A2A.1 не подходит для собственных внутренних runtime проверок |
| DiskSpace | Новое основание не назначено | Проверенные sensitive imports не содержат statfs/fstatfs. Это ограниченный static scan, не гарантия всех Objective-C/framework paths |
| ActiveKeyboards | Новое основание не требуется по найденным исходникам | Сбор списка включённых клавиатур не найден |

Для закрытия FileTimestamp: запросить у libXray/TeaGOST maintainer точный SDK
manifest и supported purpose; если применимого reason нет, получить письменное
разъяснение Apple/запрос нового reason либо пересобрать библиотеки с безопасным
устранением соответствующих call paths. Затем checksum locks, offline tests,
physical VPN/DNS regression и **новый signed build**, поскольку native bytes
изменятся. Пока этого нет, build 7 нельзя объявить privacy-manifest-ready.
По требованиям Apple SDK должен декларировать собственные причины, не полагаться
лишь на manifest приложения; упаковку статических SDK также следует завершить
в воспроизводимом builder, а не правкой Vendor вручную.

[Apple Required Reason API](https://developer.apple.com/documentation/bundleresources/describing-use-of-required-reason-api),
[список категорий/оснований](https://developer.apple.com/documentation/bundleresources/app-privacy-configuration/nsprivacyaccessedapitypes/nsprivacyaccessedapitype),
[запрос нового reason](https://developer.apple.com/contact/request/privacy-manifest-reason/).
Внешние обращения этой работой не отправлялись.

## Повторная сверка 11.12.2026

[Официальные причины Apple](https://developer.apple.com/documentation/bundleresources/app-privacy-configuration/nsprivacyaccessedapitypes/nsprivacyaccessedapitypereasons?language=objc)
по-прежнему ограничивают C617.1 контейнерами приложения/группы/CloudKit, а 0A2A.1 —
SDK wrapper по вызову приложения. Их нельзя назначить только по наличию stat.
Системные пути и фактическую достижимость нужно доказать для закреплённых bytes,
не по README последней версии libXray. Официальное подтверждение иной причины
для этих TeaVPN binaries этой проверкой не получено.

Для закрытия остаётся одно из двух доказуемых решений: трассировка нужных
callers на устройстве + соответствующий разрешённый purpose/SDK manifest либо
воспроизводимое устранение лишних native paths с повторным VPN/DNS QA. Новых
разрешений Apple/ответа поставщика не выдумано; внешние запросы не отправлялись.
