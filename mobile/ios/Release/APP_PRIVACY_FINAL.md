# App Privacy — TeaVPN 0.5.0, следующий кандидат

17.12: конкурсы удалены из текущего iOS source; анкета Age Ratings описана в [инструкции публикации](APP_STORE_PUBLISH_GUIDE_RU.md). Ниже сохранены фактические данные; новое сохранение ASC не выполнялось.

Подготовленные точные ответы для всех 35 категорий. Сохранённая форма ASC прочитана 15.12.2026: 14 категорий и purposes
совпадали с таблицей; это не новое чтение декларации. Позже17.12 владелец сообщил об изменении настроек, без независимого readback. Скриншот TestFlight показал uploads9/8/7. Локальный подписанный кандидат12 подготовлен; этой работой не загружался.
14 SELECT / 21 DO NOT SELECT; linked YES/tracking NO для всех SELECT,
App Functionality; Analytics дополнительно только User ID.
Изменение disclosure и guest deletion UI не прекращает серверный сбор
account/game/time/byte данных и не удаляет старую историю/backup.

| Категория | Выбор | Purpose | Linked to User | Tracking | Основание |
| --- | --- | --- | --- | --- | --- |
| Name | SELECT | App Functionality | YES | NO | Имя существующего аккаунта и сведения выбранного входа. |
| Email Address | SELECT | App Functionality | YES | NO | Email/password, OTP и Apple relay email; доставка OTP через Resend. |
| Phone Number | DO NOT SELECT | — | — | — | Текущий iOS source не запрашивает номер. Телефон веб-плательщика относится к отдельному checkout. |
| Physical Address | DO NOT SELECT | — | — | — | В iOS нет действующего запроса адреса/доставки. |
| Other User Contact Info | SELECT | App Functionality | YES | NO | Telegram username и предоставленный контакт поддержки. |
| Health | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Fitness | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Payment Info | DO NOT SELECT | — | — | — | В iOS нет checkout/StoreKit/ввода карты или способа оплаты; отдельная веб-оплата не выдаётся за сбор из iOS. |
| Credit Info | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Other Financial Info | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Precise Location | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Coarse Location | DO NOT SELECT | — | — | — | Выбранная страна выхода не является местоположением пользователя; IP назначения не равен IP пользователя. |
| Sensitive Info | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Contacts | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Emails or Text Messages | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Photos or Videos | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Audio Data | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Gameplay Content | SELECT | App Functionality | YES | NO | Прогресс TEA BREW, кружки, серии, задания и награды. |
| Customer Support | SELECT | App Functionality | YES | NO | Обращения через открываемую приложением Telegram-поддержку. |
| Other User Content | SELECT | App Functionality | YES | NO | Nickname и явно введённые доменные исключения роутера. |
| Browsing History | SELECT | App Functionality | YES | NO | 15.12 удалены 50 161 records из live Mongo, проверены 3 реплики. Связанные старые файлы/backup и DNS-provider scope остаются; retired scope не закрыт. |
| Search History | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| User ID | SELECT | App Functionality, Analytics | YES | NO | Account/guest/Apple/Telegram/VPN IDs; действующая админка считает users/profiles. |
| Device ID | SELECT | App Functionality | YES | NO | Installation ID/hash, идентификатор роутера, привязка устройства к сеансу. IDFA не используется. |
| Purchase History | SELECT | App Functionality | YES | NO | Существующие план, срок, квота и права доступа из account API; новых покупок в приложении нет. |
| Product Interaction | SELECT | App Functionality | YES | NO | Подтверждённые нажатия, задания, выбранные настройки и команды. |
| Advertising Data | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Other Usage Data | SELECT | App Functionality | YES | NO | VPN time/bytes, lease/heartbeat, начисление и расход бесплатного времени. |
| Crash Data | DO NOT SELECT | — | — | — | Собственная передача crash reports/SDK не обнаружена; локальные системные crash logs не приравниваются к сбору разработчиком. |
| Performance Data | DO NOT SELECT | — | — | — | Передача клиентских launch/hang/energy/memory/latency метрик не обнаружена. |
| Other Diagnostic Data | SELECT | App Functionality | YES | NO | Служебные статусы/ошибки и исторические API/nginx/Xray/router журналы, связанные с IP/UID; новая raw-запись nginx/Xray отключена на текущих проверенных узлах; прочие retired hosts полностью не проверены. |
| Environment Scanning | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Hands | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Head | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Other Data Types | SELECT | App Functionality | YES | NO | Исходный IP и сетевые anti-abuse/HMAC признаки, не отнесённые к другой категории. |


В финальном app manifest 14 типов, в PacketTunnel 6, без tracking. Набор
сохранён: Browsing History не снимается на основании остановки отдельных
collectors. Целевые Mongo collections пусты после approved purge; связанные файлы/backup,
DNS и retired-server scope не закрыты. Псевдоним или HMAC не равен анонимности. Временная маршрутизация
без последующего хранения сама по себе не является collection по определению
Apple; это не основание объявлять всю внешнюю DNS-цепочку проверенной.

Подписанный Build 11 содержит disclosure 2026-12-16.1; новые исходники — 2026-12-17.1. Они описывают действующее production, а не
будущую очистку, DNS-миграцию или новые сроки. На retired NL2 новая raw-запись Xray/Nginx также отключена; отсутствие новой
истории на всех retired-хостах не подтверждено. Сторонний SDK рекламы/analytics/
crash-upload не добавлялся. Required Reason API/FileTimestamp и экспорт ГОСТ
остаются отдельными незакрытыми требованиями: причины/исключения не придуманы.

Критерии: https://developer.apple.com/app-store/app-privacy-details/.
Подписи, точный IPA SHA, manifests и тесты: APP_REVIEW_VPN_EVIDENCE.md.
