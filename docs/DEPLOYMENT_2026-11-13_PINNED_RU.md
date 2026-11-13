# Проверка и выпуск серверного кода, 13.11.2026

> Это сведения о первом выпуске. Дальнейшие исправления и результаты находятся
> в [отчёте завершения 14.11.2026](PINNED_RU_COMPLETION_2026-11-14.md).

Выполнено по отдельной инструкции владельца «проверь и залей всё на гит и
сервера». Все текущие изменения рабочей копии сохранены в каноническом
`https://github.com/nikolasVO/teavpn.git`, ветка `main`.

Код: `e783923f9aac33bc00e9e76216a8a23c0aa3f7cf`, затем
`2c331a9aea477c9e850b69296e3d9b474596b815`. Второй commit — точная версия
опубликованного серверного кода и сайта. Следующий commit добавляет только
этот отчёт и актуализирует результаты приёмки.

## Что исправлено при повторном review

- Strict роутера больше не создаёт captive-portal WAN garden и не направляет
  клиентский DNS в системный dnsmasq. Локальная HTTP-панель остаётся доступна.
- Android сохраняет strict-версии и reset metadata при ошибках core/tunnel/
  access и продолжает отправлять актуальный heartbeat; статус переходит в
  `verified_not_applied`, `protection_required` либо `rejected`.
- Compiler отклоняет совмещение strict и legacy в одном Xray-процессе:
  общий DNS resolver не позволяет гарантировать независимую политику DNS.
  Требуются dedicated process и фактическая проверка его inbounds.
- DNS infrastructure assignment больше не зависит от последнего пользователя
  в цикле компиляции.
- Новый checked deployer сохраняет фактический live release, дополнительные
  API-модули, прежние SPA/assets и конфигурацию; поддерживает отдельно
  проверенный admin-router sidecar. Старые deployer с выведенными адресами
  и доменом не запускались.

## Где опубликовано

| Узел | Активный релиз API |
|---|---|
| LV standby `62.192.174.21` | `/opt/teavpn/releases/3.1.0-checked-api-20261113T200257Z-58b52b04` |
| RU primary `193.106.175.36` | `/opt/teavpn/releases/3.1.0-checked-api-20261113T200321Z-dfa5bccc` |

На обоих хостах опубликованы 97 API-файлов и три собранных файла
`/admin/routers/`. Кандидаты прошли проверки на loopback: health, readiness,
сохранение существующих HTTP paths/methods и 401/no-store для закрытых API.
Переключение выполнено через атомарный symlink и restart `vpntea-backend`.
Environment, nginx, systemd units и manifest опубликованных VPN-транспортов
сохранены, их хеши проверялись до и после переключения.

Основной сайт на обоих хостах:
`/var/www/teavpn-terminal/releases/checked-2c331a9aea477c9e850b69296e3d9b474596b815`.
Сохранены старые assets для открытых браузерных сессий; текущий symlink
переключён атомарно. HTTPS с действительной TLS-проверкой подтвердил точные
SHA256 index, JS и CSS, а затем готовность API. С рабочей станции также
проверены `https://teavpn.cc/` и `/api/ready`.

На семи серверах — primary, standby, RU3 `193.106.175.39`, RU4
`193.106.175.37`, NL2 `144.31.24.103`, DE2 `45.129.242.244`, PL
`191.101.184.78` — обновлены `node_control.py`, `relay_routing.py`, добавлены
пакет `pinned_ru` и одноразовый `pinned_ru_monitor.py`.
Прочие установленные проверенные helpers уже совпадали с исходниками.
Сохранены приватные копии предыдущих файлов; установка выполнена под
блокировками контроллера и узла. SHA256 Xray config, role и client manifest
и PID Xray до/после совпали. Xray на пяти VPN-узлах остался активен,
на двух API-хостах — штатно не запущен. Маршруты и VPN-сессии не сбрасывались.

## Результаты проверки

- Свежий backup `20261113T195322Z`: `restore_verified=true`,
  `offsite_verified=true`, backup unit завершился успешно.
- Оба HTTPS API готовы. Фоновые задачи имеют ровно один действующий lease:
  LV — leader, RU primary — follower.
- По двум существующим тестовым аккаунтам на обоих API проверено 16 экспортов:
  обычная подписка, `/happ`, `/mobile`, `/full-config`. Сохранены меню и
  количества VLESS-маршрутов `[18,6,6,6]`; full config содержит 18.
- Admin-router HTML и оба fingerprinted assets проверены по HTTPS и SHA256.
- Авторизованный canary с основного API: **18/18 public-ingress маршрутов**.
  На LV: **18/18 management-overlay маршрутов**, его штатный путь проверки.
  В каждом наборе: 6 REALITY, 6 XHTTP/TLS, 6 REALITY/max; проверены literal-IP
  и доменный запросы, наблюдаемые выходные IP соответствуют текущему allowlist.
- Дополнительная public-ingress проверка с LV сначала дала 10/18, остальные
  — timeout curl 28. Это отдельное наблюдаемое ограничение пути LV → public RU;
  его нельзя заменять утверждением о 18/18 public с LV. Штатные LV overlay
  и primary public проверки завершились успешно. Конфиги VPN не менялись.
- В БД: `strict_enrolled_clients=0`, `enabled_strict_enrollments=0`,
  `policy_reports=0`. Подписанты и trust anchors не выпускались, автоматический
  монитор strict не включался.
- Локально после review: **69 Android JVM**, **29 checked-deploy tests**,
  **107 router/portal tests +71 subtests** прошли; 2 ucode теста пропущены.
  До узких исправлений весь router/build набор дал 780 passed и 855 subtests.
  Real Xray 26.10.21 и 26.10.31 повторно дали по 2 passed с отдельными
  strict/legacy процессами. Frontend contracts: 37 passed; production frontend
  build и admin sidecar build прошли.
- Финальный полный backend: **988 passed, 4 failed, 25 setup errors,
  5 skipped**. Оставшиеся расхождения старых canonical-template/UUID/patch
  fixtures описаны в [отчёте этапа 1](PINNED_RU_STRICT_REPORT.md).
  Полный набор не объявляется зелёным.

Закреплённые host keys использованы из существующего приватного inventory;
проверка SSH/TLS не отключалась. Секреты, файлы открытых аккаунтов и
генерируемые artifacts исключены из Git. Перед commit выполнена проверка
изменённых файлов на приватные ключи и токены; совпадения относились к
явным тестовым fixtures.

## Границы выпуска

**PINNED_RU_STRICT не включён пользователям.** В серверы опубликован код,
готовый к дальнейшей проверке, а не гарантия полной strict-маршрутизации.
Сохраняются блокеры FakeDNS reuse/coalescing, отдельного strict process,
аппаратного firewall, Android system lockdown, Mongo crash/accounting
integration и измерения ≤60s. География новых RU-egress не утверждается.

Android/iOS/router исходники отправлены в Git. Опубликованные APK и OTA
не заменялись; реальные устройства не прошивались. Никакие старые ключи
не отзывались. Серверный rollback не является разрешением откатывать
будущий активированный strict-профиль на несовместимую сборку.

## Откат опубликованного выпуска

Метаданные API и hashes предыдущего релиза на каждом хосте:
`/var/backups/teavpn/checked-api-deployments/<TAG>.json` (root-only).
Исполняемый checked deployer находится по пути:

```text
/root/teavpn-migration-stage/checked-api-2c331a9aea477c9e850b69296e3d9b474596b815/deploy_checked_api_release.py
```

На нужном хосте, root:

```sh
python3 /root/teavpn-migration-stage/checked-api-2c331a9aea477c9e850b69296e3d9b474596b815/deploy_checked_api_release.py rollback <TAG>
```

Скрипт проверяет target/previous, атомарно возвращает symlink, перезапускает
API и повторяет readiness/auth/schema. Mongo не восстанавливается из backup.
На primary предыдущий API — исходный `3.1.0-ru-ha-20261113`; на standby
последний rollback возвращает первый проверенный API-релиз `e783923`,
предыдущий для него — также `3.1.0-ru-ha-20261113`. Метаданные обоих шагов
сохранены. При откате до общего прежнего релиза standby нужно откатывать
два шага последовательно, проверяя readiness после каждого.

Предыдущий сайт на обоих хостах:
`/var/www/teavpn-terminal/releases/ru-ha-20261113`.
Static metadata:
`/var/backups/teavpn/checked-static-deployments/2c331a9aea477c9e850b69296e3d9b474596b815.json`.
Откат — атомарное переключение `current` на этот каталог с последующей
проверкой HTTPS; nginx reload не требуется, конфигурация не изменялась.

Предыдущие root helpers и список отсутствовавших файлов:
`/var/backups/teavpn/node-helper-releases/2c331a9aea477c9e850b69296e3d9b474596b815/`.
Восстанавливать по `release.json` под теми же controller/node locks,
проверяя текущие hashes и не изменяя Xray config/role/client manifest.
Не запускать старые bootstrap/deploy scripts с выведенными IP/domain.

Обезличенные машинные результаты и приватные operational scripts сохранены
локально в ignored `artifacts/pinned-ru-stage1-20261113/deploy/`.
