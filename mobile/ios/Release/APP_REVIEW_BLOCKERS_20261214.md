# TeaVPN 0.5.0 (8): отдельный список блокеров App Review

Обновлено 14 декабря 2026 года после разрешённых серверных privacy-изменений.
Build 8 загружен, 14 категорий App Privacy настроены — по подтверждению владельца.
Review не отправлялся. Тарифы, монетизация, юридические и банковские сведения
не менялись. Перечень отделён от пользовательской политики: описание реальной
обработки не выдаётся за сертификат соответствия Apple.

| Блокер | Доказательство / что осталось |
| --- | --- |
| Полное удаление зарегистрированного аккаунта | Точный production-код проверен на изолированной локальной Mongo replica set: DELETE=200/deleted=true, login-поля очищены и сеанс отозван, но events/batches/tap_sessions/risks/notifications/awards и связанные поля профиля остаются. Финансовая необходимость этих игровых записей не доказана |
| Удаление гостевых данных | Реальный HTTP-поток того же snapshot: guest создаётся, DELETE с guest token возвращает 401, профиль остаётся. В Build 8 нет гостевой кнопки удаления. Срок JWT/выход/переустановка не заменяют удаление |
| Retention и старые копии | У 30 из 38 проверенных коллекций нет TTL. После остановки collector его прежняя очистка доменов через 90 дней больше не работает. Для остаточных данных, backup и восстановления нужны обоснованные пределы и исполняемая процедура, без утверждения «всё служебное обязательно» |
| Полная проверка поставщиков | Публичные условия Apple/Telegram/Resend/DNS/Hetzner/Evoxt/IQHost/OVH проверены; ASN не доказывает договорную entity. Конкретный тариф Resend, принятые DPA/реселлеры и provider snapshots не подтверждены. Нельзя обещать одинаковую защиту только по публичному шаблону |
| Required Reason API / FileTimestamp | В native Go/OpenSSL callers остаётся незакрытый purpose. CA92.1/35F9.1 в manifests не закрывают FileTimestamp; произвольный reason не добавлен |
| Экран Build 8 vs актуальное поведение | Экран всё ещё говорит о сохранении и серверном сопоставлении доменов. После остановки нового сбора это требует согласования текста/повторной проверки; публикация policy не меняет встроенные bytes. Третьи DNS-получатели не перечислены на самом экране явно |
| Экспортная классификация | Компоненты Build 7/8 не изменились, tunnel executable совпадает до code signature. Но прежняя standard-only/ГОСТ classification остаётся открытой; неизменность bytes не подтверждает автоматически корректность «варианта 2» или exemption |
| Страна PL | HTTPS/DNS пробы работают, но PL дал IP узла DE3, а API preferred/effective сообщает PL. Нельзя представлять это подтверждённым правильным польским выходом |
| Физическая проверка TestFlight Build 8 | Серверные пробы не заменяют реальный iPhone: VPN/DNS/IPv6, Wi-Fi↔LTE, фон, reconnect/expiry. Свежие privacy screenshots — симуляторные, не доказательство туннеля на iPhone |
| Издатель и территории | Текущие Organization/права издателя, территории и необходимые разрешения не подтверждены этим техническим аудитом; сведения юридического лица не менялись |
| Публичная policy | Подготовлена новая фактическая редакция для действующих пользователей; пока не согласована и не опубликована. Текущая доступная страница остаётся прежней до разрешения владельца |

## Что уже исправлено на сервере

- Удалены ip-api.com и внешний reverse DNS из активного анализа истории обоих API.
- На Primary закрыты collectors/ingest/history views и profiling с default-off
  privacy guard; Standby сохраняет такие же guards.
- На KG1/KG2 закрыт domains helper и logging hardener; Xray log-only changes
  довели конфигурацию logging none до всех десяти VPN-узлов.
- Новые raw nginx access/error logs отключены на 11 хостах; Uvicorn access
  logging на обоих API отключён. Старые файлы/данные/ключи не удалялись.
- Проверены candidate/active API health/readiness, 301 существующий маршрут,
  три auth guards, сохранение остальных исходников/прав/квот; VPN-пробы 36/36.

Эти исправления закрывают конкретные механизмы нового сбора, но не удаляют
старые данные и не означают общего no-logs или разрешения Apple на любые
передачи. Контроль после двух интервалов collector завершён: counts/max timestamps
истории и размеры/mtime файлов не изменились на всех 11 хостах; canary 36/36.
Подробности: [privacy closure](PRIVACY_CLOSURE_20261214.md).

## Готовые материалы

- [Криптографическое сравнение](BUILD8_ENCRYPTION_COMPARISON_20261214.md).
- [App Privacy — 14 категорий](APP_PRIVACY_FINAL_20261214.md).
- [Поставщики и реальные сроки](PRIVACY_SUPPLIERS_RETENTION_20261214.md).
- [Актуальные Review Notes](REVIEW_NOTES.md).
- Скриншоты Build 8: `artifacts/build8-handoff-20261214/TeaVPN-Build8-Data-and-VPN-20261214.zip`.
- Пароль ревьюера действующий и не менялся; хранится только в ignored/private
  `artifacts/app-review-20261210/APP_REVIEW_FIELDS.private.txt`.

Официальные критерии: [Apple 5.1.1/5.4](https://developer.apple.com/app-store/review/guidelines/),
[удаление, включая guest](https://developer.apple.com/help/app-review/guideline-reference/5-1-1-account-deletion),
[Required Reason APIs](https://developer.apple.com/documentation/bundleresources/describing-use-of-required-reason-api).
