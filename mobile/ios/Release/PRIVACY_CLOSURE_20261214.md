# Privacy closure — production и Build 8, 14 декабря 2026 года

После дополнительного разрешения владельца выполнены только серверные изменения
для прекращения лишнего сбора. Эта работа заменяет статус раннего аудита того же
дня. iOS 0.5.0 (8), коммерческие условия, юридические и банковские сведения не
менялись. Политика подготовлена к согласованию; публикации и отправки Review нет.

## Что соответствует production

| Положение новой политики | Проверенное состояние |
| --- | --- |
| Новый сбор Xray-истории отключён | Все 10 VPN-узлов: access/error none, loglevel none, dnsLog false; проверены конфигурации работающих процессов, включая дополнительные процессы |
| Сборщики/приём/обычный просмотр истории закрыты | Primary переведён на default-off privacy guards; Standby уже имел guards. Остальные активные API-файлы, включая account/commerce, сохранены из текущего production |
| ip-api.com / внешний reverse DNS анализа отключены | В активном parser обоих API удалены вызовы, helper domains возвращает disabled до чтения файлов; hardener не включает журналы повторно |
| Новые raw nginx-журналы отключены | 11 хостов, включая Primary и все VPN: access_log off, error_log /dev/null emerg; nginx -t и reload успешны. Uvicorn access logging уже отключён на обоих API |
| Ранее собранная история остаётся | client_domains 34 580, xray_activity 15 581; старые файлы и backup не удалялись. Собственные счётчики времени/трафика, anti-abuse и operational journals продолжаются |
| Удаление неполное | Точный auth snapshot с тем же SHA, что оба действующих API, проверен реальным HTTP-потоком на изолированной локальной Mongo replica set: registered DELETE 200, login очищен/сеанс отозван, но связанные игровые записи и profile fields остаются. Guest DELETE 401; guest профиль сохраняется |
| Конечные сроки части данных не установлены | Реальная инвентаризация: 38 коллекций, TTL у 8, у 30 нет TTL. Старый 90-дневный domain cleanup был внутри остановленного collector и больше не действует |
| Поставщики проверены не полностью | Действующие технические получатели и опубликованные условия проверены; тариф Resend, принятые DPA, договорные VPS entities/реселлеры и provider snapshots не подтверждены |

Отключение nginx error/access уменьшает и диагностические журналы: при разборе
сбоев опираться на health, canary и системные служебные события. Старые журналы
не обнулялись. Общее обещание no-logs не даётся, DNS продолжает работать через
внешние резолверы. Конфигурационное и временное наблюдение не доказывает отсутствие
сбора навсегда или на стороне поставщиков.

## Изменения, проверка и возврат

Primary active: `3.1.0-checked-api-20261214T202012Z-1cec52c1`.
Payload manifest SHA-256: `c7f5d14d450c082bbef635b0dfa58297f10a087317cafa39d954845414ad7dc1`.
История-only overlay из фактической текущей базы, без изменения league/auth/commerce.
Candidate и active: health/ready pass, 301 прежний путь сохранён, 3 auth guards pass.
49 профильных regression tests прошли. Mongo перед переключением: 3/3 health 1,
Primary/2 Secondary. Проверена последняя резервная копия, checksum,
restore/offsite verification; восстановление рабочей БД не выполнялось.

KG1/KG2 получили только privacy helper/logging changes, с проверкой сохранения
остальных функций AST и сравнения config без log. На остальных восьми VPN
privacy helpers/logging уже действовали. Снимки root-only:
`/var/backups/teavpn/helper-privacy/`, `/var/backups/teavpn/privacy-node/`.
Исходные nginx-файлы: `/var/backups/teavpn/nginx-privacy/`.
API state/rollback: `/var/backups/teavpn/privacy-history-20261214` и checked
release deployer. Возврат старых collector/logging настроек возобновил бы сбор;
его нельзя представлять как нейтральный privacy rollback.

Приватные receipts и исходники команд: `artifacts/privacy-closure-20261214/`.
Рабочие клиентские аккаунты ради проверки удаления не удалялись; тестовая Mongo
и контейнер были отдельными и очищены. Действующий пароль ревьюера не менялся.

## Что требует дальнейших изменений перед заявлением полной готовности

Полное удаление зарегистрированных/гостевых данных; обоснованные конечные сроки
и исполняемая очистка прежней истории/копий; проверка конкретных договоров/DPA;
согласование встроенного disclosure Build 8 с остановкой сбора; FileTimestamp и
экспортная классификация GOST. Изменение policy само по себе этого не решает.
[Отдельный перечень блокеров App Review](APP_REVIEW_BLOCKERS_20261214.md).

Веб-редакция описывает актуальные ограничения для действующих пользователей:
[полный текст версии 2](PRIVACY_POLICY_APPROVAL_20261214.md). Она не обещает
полного удаления, подтверждённой одинаковой защиты всех получателей или no-logs.
Условия хранения по группам: [поставщики и retention](PRIVACY_SUPPLIERS_RETENTION_20261214.md).

## Доступность, VPN и материалы

Публичный login ревьюера 200 после rollout, active Apple App Review до 08.06.2027;
6 country configs и 6 HTTPS/DNS data-plane probes успешны, admin 403, созданный
тестовый сеанс отозван. Canary 36/36. У PL обнаружен DE3 exit при effective PL в
API: успешный HTTPS не подтверждает правильную страну. Пробы не заменяют
физический QA GOST-туннеля из загруженного TestFlight Build 8.

Страница https://teavpn.cc/legal/privacy открыта через внешний LV2 egress в новом
браузерном контексте без авторизации: HTTP 200, пока прежняя редакция 24.11.2026.
Новая редакция проверена локальной подстановкой только index/нового JS в реальный
публичный интерфейс: все абзацы отрендерены, mobile overflow нет; полные тексты
оферты и возвратов имеют те же SHA до/после. Это предпросмотр, не публикация.
После согласования — drift check обоих хостов, последовательное размещение,
public HTTPS и браузерная проверка без входа.

[Криптографическое сравнение Build 7/8](BUILD8_ENCRYPTION_COMPARISON_20261214.md):
PacketTunnel совпадает до code-signature block, все 43 секции идентичны; IPA целиком
различаются. Неизменность crypto подтверждена, автоматическое подтверждение
standard-only «варианта 2» для GOST не дано.

Скриншоты disclosure Build 8 (3 размера) готовы:
`artifacts/build8-handoff-20261214/TeaVPN-Build8-Data-and-VPN-20261214.zip`.
Это Release simulator app с проверенными строками/manifest IPA; фактическое VPN
подключение iPhone скриншоты не доказывают.
[Review Notes](REVIEW_NOTES.md) обновлены с известными ограничениями.
Приватные поля входа: `artifacts/app-review-20261210/APP_REVIEW_FIELDS.private.txt`.

По Xcode «Could not attach»: устройство позднее показало работающую TeaVPN
0.5.0 (8), pid 5215. Это подтверждает запуск, не причину исходного сбоя и не VPN.
Для запуска без debugger: Product → Scheme → Edit Scheme → Run → Info → снять
Debug executable. Загруженный IPA для этого не меняется. При повторном падении
нужны свежие crash/device logs, одной формулировки диалога недостаточно.

## Результат контрольного наблюдения

Три снимка 14.12.2026 20:24:09–20:44:23 UTC (23:24–23:44 МСК), более двух
10-минутных интервалов прежнего collector. На обоих API не изменились counts и
максимальные даты first/last/updated/timestamp старой истории: client_domains
34 580, xray_activity 15 581, dns_logs/dns_queries 0. На всех 11 хостах набор
файлов Xray/nginx, размеры и mtime совпали во всех снимках. Accepted-destination
строк в проверенных свежих unit journals нет. Все 10 Xray active; helpers
возвращают domains disabled, hardeners принудительно сохраняют logging none.
Последний canary 20:44:06 UTC: 36/36 up. Receipt:
`artifacts/privacy-closure-20261214/acceptance.json`.

Это ограниченное наблюдение после переключения; суточный мониторинг не выполнен,
долговременное отсутствие сбора и обработка внешними поставщиками им не доказаны.
