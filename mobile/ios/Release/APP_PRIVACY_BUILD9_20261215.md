# App Privacy — TeaVPN 0.5.0 (9), 15 декабря 2026 года

Подтверждён прежний консервативный список: **14 SELECT / 21 DO NOT SELECT**.
Все SELECT: **Linked to User YES, Tracking NO, App Functionality**;
**Analytics дополнительно только User ID**. Рекламные цели не выбираются.
Это подготовленные ответы; актуальная форма ASC независимо не прочитана и не изменялась.

Проверен окончательный IPA:
`mobile/ios/build/app-store/20261214-210852/export/TeaVPN.ipa`, SHA-256
`f792acef67345d00f1a0ece003b67571d824a34e289e3da62d53170eef1abe9b`.
В обоих bundles 0.5.0 (9); manifests побайтно совпадают с Build 8:
app — 14 collected types, tunnel — 6. App содержит UserDefaults CA92.1 и
SystemBootTime 35F9.1; tunnel — SystemBootTime 35F9.1. FileTimestamp не объявлен.

15.12 выполнена адресная проверка изменившихся серверных практик и bytes Build 9;
полный аудит неизменённых SDK и функций повторно не проводился.

## Ответы для App Store Connect

| Категория | Выбор | Purpose | Linked to User | Tracking | Основание |
| --- | --- | --- | --- | --- | --- |
| Name | SELECT | App Functionality | YES | NO | Имя существующего аккаунта и сведения выбранного входа; призовая доставка не запущена. |
| Email Address | SELECT | App Functionality | YES | NO | Email/password, OTP и Apple relay email; доставка OTP через Resend. |
| Phone Number | DO NOT SELECT | — | — | — | Build 9 не запрашивает номер; призы выключены. Телефон веб-плательщика относится к отдельному checkout. |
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
| Browsing History | SELECT | App Functionality | YES | NO | Ранее собранная связанная с VPN UID история остаётся; DNS-поставщики обрабатывают запросы. Новый собственный сбор остановлен 14.12.2026. |
| Search History | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| User ID | SELECT | App Functionality, Analytics | YES | NO | Account/guest/Apple/Telegram/VPN IDs; действующая админка считает users/profiles. |
| Device ID | SELECT | App Functionality | YES | NO | Installation ID/hash, идентификатор роутера, привязка устройства к сеансу. IDFA не используется. |
| Purchase History | SELECT | App Functionality | YES | NO | Существующие план, срок, квота и права доступа из account API; новых покупок в приложении нет. |
| Product Interaction | SELECT | App Functionality | YES | NO | Подтверждённые нажатия, задания, выбранные настройки и команды. |
| Advertising Data | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Other Usage Data | SELECT | App Functionality | YES | NO | VPN time/bytes, lease/heartbeat, начисление и расход бесплатного времени. |
| Crash Data | DO NOT SELECT | — | — | — | Собственная передача crash reports/SDK не обнаружена; локальные системные crash logs не приравниваются к сбору разработчиком. |
| Performance Data | DO NOT SELECT | — | — | — | Передача клиентских launch/hang/energy/memory/latency метрик не обнаружена. |
| Other Diagnostic Data | SELECT | App Functionality | YES | NO | Служебные статусы/ошибки и исторические API/nginx/Xray/router журналы, связанные с IP/UID; новая raw-запись nginx/Xray отключена. |
| Environment Scanning | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Hands | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Head | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Other Data Types | SELECT | App Functionality | YES | NO | Исходный IP и сетевые anti-abuse/HMAC признаки, не отнесённые к другой категории. |

Рекламные цели, Product Personalization и Other Purposes не отмечаются по
проверенным потокам. Псевдоним, guest ID и хеш не делают данные анонимными.
Само наличие внешнего поставщика не означает Tracking; применён критерий Apple
о связывании с чужими данными для рекламы/измерения рекламы или data brokers.
Внешняя поддержка консервативно включена, без заявления optional exception.
Не переносить телефон/адрес/платёжные реквизиты отдельного веб-checkout в iOS
без фактического потока их сбора приложением. Prize claims=0, league/rules=false.

**Browsing History пока остаётся SELECT:** 14.12.2026 новый сбор через собственные
Xray/API collectors остановлен на обоих API и всех десяти VPN-узлах; ip-api.com и
внешний reverse DNS удалены из анализа. Но старые связанные записи сохраняются,
условия обработки DNS остаются, embedded manifests Build 9 не менялись. Текущее
наблюдение не является основанием самостоятельно снимать категорию в ASC.
Пересмотр возможен только после отдельной проверки полного потока и удаления
остаточных данных. Категория сама по себе не легализует избыточный сбор.

## Остановка нового сбора и прежние данные

На обоих API guards default-off; counts/max dates истории совпадают с контрольным
снимком 14.12: client_domains 34 580, xray_activity 15 581, dns_logs/dns_queries 0.
На всех 10 VPN-узлах Xray loglevel/access/error none, dnsLog false; ip-api и
reverse lookup в активном parser отсутствуют. 15.12 дополнительно закрыто
наследуемое журналирование nginx main/stream на 11 хостах. До этого исправления
LV2 сохранял отдельные ошибки соединений с client IP: прежнее безусловное
утверждение о полном отключении nginx error log 14.12 было слишком широким.
Старые файлы, история и backup не удалялись.

**Browsing History сохраняется SELECT как консервативное раскрытие остаточных
данных и непроверенной полной цепочки DNS-получателей.** Это не утверждение,
что TeaVPN продолжает собственный новый сбор истории. По определению Apple
реальное обслуживание запроса без последующего хранения само по себе не является
collection. Сам факт обработки DNS в реальном времени не служит достаточным
основанием для категории. Оставшаяся старая история не доказывает текущую новую
передачу; снять category только по остановке собственных collectors нельзя без
подтверждения всей цепочки получателей и решения об остаточных связанных данных.
Не выдавать эту консервативную рекомендацию за отдельное решение Apple о labels
для исторических данных.

Прекращение нового сбора не означает no-logs, а удаление аккаунта не стирает
все старые сетевые записи/архивы. Проверенные guest и registered DELETE теперь
дают 200 и удаляют перечисленные игровые записи; в неизменённом Build 9 нет
отдельной доступной гостю кнопки удаления. Эта серверная корректировка не меняет
категории собираемых данных для действующих пользователей.

Встроенный экран `2026-12-10.3` всё ещё говорит о текущем сохранении и
сопоставлении доменов. Это остаётся расхождением с production. Нельзя исправить
его одной новой policy или ответами ASC; требуется следующий build с новым
текстом и версией согласия.

Источник критериев: [Apple App Privacy](https://developer.apple.com/app-store/app-privacy-details/).
Receipts: `artifacts/build9-handoff-20261215/build9-verification.json`,
`privacy-live.json`, `deletion-production.json`, `nginx-acceptance.json`.
