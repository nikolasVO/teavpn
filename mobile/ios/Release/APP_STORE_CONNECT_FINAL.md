# TeaVPN 0.5.0 (7) — App Store Connect

Подготовлено 10 декабря 2026 года. **DRAFT / НЕ ГОТОВО К ОТПРАВКЕ.**
Поля ниже подготовлены локально; карточка Connect не изменялась. Upload,
App Review и публикация не выполнялись. Production privacy fixes ещё не
развёрнуты, поэтому Browsing History сейчас YES. Не копировать в Apple этот
статусный текст/внутренние отчёты вместе с публичными описаниями.

## Метаданные ru-RU — готовы к переносу после закрытия блокеров

| Поле | Значение |
| --- | --- |
| Name (до 30 символов) | TeaVPN |
| Subtitle (до 30) | VPN и управление роутером |
| Primary language | Russian |
| Category | Utilities / Утилиты |
| Support URL | https://teavpn.cc/help |
| Privacy Policy URL | https://teavpn.cc/legal/privacy |
| Privacy Choices URL, если заполняется | https://teavpn.cc/legal/privacy |
| Marketing URL, необязательно | https://teavpn.cc |
| Version | 0.5.0 |
| Build | 7 — локальный кандидат; уникальность в Connect ещё не сверена |

Promotional Text (до 170):

```text
Подключайтесь к VPN на iPhone и iPad, зарабатывайте бесплатное время в TEA BREW и управляйте совместимым домашним роутером из одного приложения.
```

Description (до 4000):

```text
TeaVPN объединяет VPN для iPhone и iPad, бесплатное время в TEA BREW и управление совместимыми домашними роутерами.

VPN НА ВАШЕМ УСТРОЙСТВЕ
Подключайтесь к доступным VPN-серверам, выбирайте страну и следите за состоянием соединения. Для существующего доступа войдите в свой аккаунт. Доступные страны, срок и объём трафика зависят от ваших прав доступа.

TEA BREW
Заваривайте цифровой чай касаниями и получайте бесплатные секунды VPN после подтверждения сервером. Начать можно без регистрации. Бесплатное подключение использует режим «Авто» через Кыргызстан. Начисление и расходование времени регулируются действующими условиями режима.

ДОМАШНИЙ РОУТЕР
Управляйте совместимым роутером, привязанным к вашему аккаунту: включайте VPN, выбирайте страну и настраивайте исключения. Для этой функции нужен совместимый роутер. Доступ на телефоне и доступ на роутере предоставляются отдельно.

АККАУНТ
Доступен вход через Apple, email и Telegram. Управляйте профилем и устройствами в настройках. Удаление аккаунта доступно в разделе профиля и требует подтверждения.

Перед началом работы ознакомьтесь с информацией об обработке данных и разрешите создание VPN-конфигурации iOS. Доступность соединения зависит от сети, серверов и условий вашего доступа.

Политика конфиденциальности: https://teavpn.cc/legal/privacy
Поддержка: https://teavpn.cc/help
Условия использования: https://teavpn.cc/legal/terms
```

Keywords (до 100 символов, через запятые):

```text
впн,роутер,интернет,подключение,туннель,сеть,чай,brew
```

В этих текстах нет обещания отсутствия журналов/анонимности, неограниченного
бесплатного доступа, цены или предложения внешней покупки. Публичный policy
URL ранее подтверждён рендером без авторизации; новый iOS-раздел в source
ещё не опубликован. После deployment повторить проверку содержимого.

## App Privacy — текущее production, не целевое состояние

Does this app collect data? **YES**. Tracking **NO**; сторонней рекламы,
IDFA и cross-app advertising attribution не найдено. Для **каждого YES**:
Data Linked to You **YES**, Used for Tracking **NO**. Цели: F = App Functionality,
A = Analytics. Advertising / Developer Marketing / Product Personalization /
Other Purposes в проверенных активных flows не назначаются.
Для NO дополнительные linked/purpose вопросы не заполняются.

Полная таблица ниже сформирована из фактического APP_PRIVACY_AUDIT.md.
Name/Phone/Address/Other Contact включены по поставляемому функционалу prize
claim; live league/rules выключены и claims=0. Включение этого flow требует
отдельного допуска; это не подтверждение фактического сбора адресов сейчас.

| Категория Apple | YES/NO | Данные, место и срок хранения | Цель | Получатели / доказательство |
| --- | --- | --- | --- | --- |
| Name | YES | Имя существующего аккаунта в `users`; при призе имя получателя в зашифрованном `brew_prize_claims`. До удаления; общего TTL нет | F | Данные выбранного входа/существующего аккаунта; оператор выдачи приза. E1/E3 |
| Email Address | YES | Обычный/Apple relay email в `users`, запрос кода; аккаунт до удаления, запросы с TTL | F | Resend для OTP, Apple для выбранного входа. E1/E2 |
| Phone Number | YES | Не требуется для VPN/входа; предусмотрен в зашифрованной призовой заявке. TTL не установлен | F | Оператор и согласованный перевозчик при реальной выдаче; фактический перевозчик не подтверждён. E3 |
| Physical Address | YES | Только адрес доставки утверждённого приза, `brew_prize_claims`, шифрование; TTL не установлен | F | Как для Phone Number. E3 |
| Other User Contact Info | YES | Telegram handle/идентификатор выбранного контакта и обращения в поддержку; `users`, переписка оператора. Фиксированный срок переписки не подтверждён | F | Telegram/поддержка; E1/E4. Handle также относится к User ID |
| Health | NO | HealthKit и медицинского сбора нет | — | E0 |
| Fitness | NO | Датчиков активности/фитнес-сбора нет | — | E0 |
| Payment Info | NO | iOS не принимает способ оплаты, карту/банковские реквизиты, не вызывает checkout. Платёжные данные сайта рассматриваются отдельно | — | E5; не путать с покупками/подпиской ниже |
| Credit Info | NO | Кредитных данных в потоках приложения нет | — | E0/E5 |
| Other Financial Info | NO | Доходы, активы, долги не собираются приложением | — | E0/E5 |
| Precise Location | NO | Нет разрешения/запросов геопозиции и координат | — | E0 |
| Coarse Location | NO | IP обрабатывается для сети/защиты; извлечения местоположения пользователя не обнаружено. Выбранная страна VPN — настройка выхода | — | E0/E7; если добавить GeoIP, пересмотреть |
| Sensitive Info | NO | Биометрические/политические/медицинские данные не запрашиваются | — | E0 |
| Contacts | NO | Адресная книга/социальный граф не читаются | — | E0 |
| Emails or Text Messages | NO | Нет чтения почтового ящика/SMS или мессенджера; OTP для входа — credential. Обращения учтены в Customer Support | — | E0/E2/E4 |
| Photos or Videos | NO | Нет камеры, библиотеки фото и отправки медиа | — | E0 |
| Audio Data | NO | Нет микрофона/записи звука | — | E0 |
| Gameplay Content | YES | Чашки, достижения, прогресс, баллы, профиль TEA BREW в Mongo `brew_*`; общего TTL нет | F | Собственный API/хостинг, E6 |
| Customer Support | YES | Пользовательские обращения по открываемому из приложения каналу поддержки, переписка Telegram/оператора. Срок и отдельные экспорты оператором не подтверждены | F | Telegram и сотрудники поддержки. E4. Отдельная ссылка вне приложения не доказывает NO |
| Other User Content | YES | Введённые доменные исключения маршрутизации и nickname; Mongo/настройки роутера, до изменения/удаления, без общего TTL | F | API/привязанный роутер. E6/E8; это не автоматическая история сайтов |
| Browsing History | YES | Посещённые домены + VPN UID, обращения/назначения в Xray; `client_domains`, `xray_activity`, файлы узлов | F | Собственный сборщик, хостинг; DNS-резолверы получают запросы. E9. Очистка `client_domains` по `last_seen > 90 дней` выполняется сборщиком; у `xray_activity` TTL нет |
| Search History | NO | Поиск в интерфейсе локальный, отправки/истории запросов поиска нет | — | E0/E8 |
| User ID | YES | Account/guest ID, Apple sub, Telegram ID/handle, VPN UUID, referral ID; Mongo/Keychain; общий TTL аккаунта отсутствует | F, A | Выбранный вход Apple/Telegram, собственный API/узлы. E1/E2/E6 |
| Device ID | YES | Installation UUID, его HMAC/хеш, ID сеанса, router ID. Keychain/UserDefaults/Mongo | F, A | Собственный API/привязанный роутер; E1/E6/E8. Нет IDFA |
| Purchases / Purchase History | YES | Существующий план, срок, квота, оплаченный/grant доступ и история оснований прав в общей БД; срок финансового хранения документально не установлен | F | API/Mongo; новые платежи из iOS не инициируются. E5 |
| Product Interaction | YES | Подтверждённые тапы, задания, команды роутера, согласия; Mongo `brew_*`/router audit; общего TTL нет | F, A | Собственный API/хостинг; E6/E8 |
| Advertising Data | NO | Рекламных показов/SDK/IDFA нет | — | E0 |
| Other Usage Data | YES | Время VPN, heartbeat/lease, баланс секунд, счётчики байт/квот, времена входа/подключения | F, A | API/узлы/Mongo; общего TTL нет, кроме временных сессий; E1/E6/E7 |
| Crash Data | NO | Crashlytics/Sentry/MetricKit или отправки отчётов о падении приложения/extension нет | — | E0; пользовательские диагностические обращения учитываются отдельно |
| Performance Data | NO | Нет сбора клиентских launch/hang/energy/memory/latency метрик. Серверные health probes не являются измерениями устройства пользователя | — | E0/E7 |
| Other Diagnostic Data | YES | API/nginx/Xray ошибки, статусы и журналы обслуживания, router diagnostics; могут связываться с IP/профилем | F | Собственный хостинг/API/узлы; E7/E8/E9. Файловые/журнальные сроки см. ниже |
| Environment Scanning | NO | AR/сканирования окружения нет | — | E0 |
| Hands | NO | Данные структуры/движений рук не собираются | — | E0 |
| Head | NO | Данные головы/движений не собираются | — | E0 |
| Other Data Types | YES | Исходный IP в сетевых/nginx журналах; хеш ключа IP rate limit, суточный HMAC signup-network и antifraud risk | F | Собственный API/хостинг/узлы; E7/E9. Это не автоматически Coarse Location |

Customer Support — **YES**; Browsing History — **YES**; Coarse Location — **NO**;
Crash Data — **NO**; Performance Data — **NO**; Other Diagnostic Data — **YES**;
Other Data — **YES**. DNS destination/source logs не исключаются из декларации
только потому, что хранятся на сервере. После отключения нового сбора старые
данные/копии остаются отдельным вопросом; автоматически менять галочку на NO
нельзя. Подтверждения и сроки: [APP_PRIVACY_AUDIT.md](APP_PRIVACY_AUDIT.md).

## App Encryption Documentation — подтверждённые ответы и открытые поля

| Поле | Ввод / статус |
| --- | --- |
| Uses encryption | **YES** |
| Only Apple OS encryption | **NO** |
| Standard encryption outside Apple OS / containsThirdPartyCryptography | **YES**: Go/libXray + OpenSSL/GOST |
| Proprietary/non-standard / containsProprietaryCryptography | **OPEN**: нужна классификация GOST TLS/патчей; не выбирать оба/нет наугад |
| Type of encryption (standard / proprietary / both / none) | Standard вне OS подтверждён; решение standard-only/both требует вывода выше; none неверно |
| Exempt | **OPEN**, основания для YES не подтверждены |
| Authentication/signature only; banking/medical only | **NO**, если вопрос об исключительном назначении: шифруется VPN traffic |
| Available on French Store | NO **только если владелец подтверждает исключительно RUS**; actual availability не проверена |
| Distribution territories | Россия — план, требует legal approval |
| ECCN / CCATS / French declaration | Не получены; не вводить фиктивные значения |
| Document upload | Пока нет подлинного документа и установленной обязанности — не загружать |
| Document state / code / date / URL | Значения выдаёт Apple, не заполнять примерами |
| Compliance contact | Madina Zhetibayeva, admin@teavpn.cc, +77474208854 |
| Exporter / publisher identity | **OPEN**: AVISEN membership не подтверждает полномочия Skill Genius |
| ITSAppUsesNonExemptEncryption | Отсутствует; **не ставить NO** без подтверждённого основания |
| ITSEncryptionExportComplianceCode | Не задавать до выдачи Apple |

Encryption App Description (английский):

```text
TeaVPN provides encrypted VPN connectivity for iPhone and iPad and optional router management. The Network Extension embeds libXray v26.10.31, built with Go 1.27.3, for VLESS over TLS/REALITY, TCP or WebSocket, with optional XTLS Vision. TeaGOST embeds patched OpenSSL 3.5.10 and a built-in GOST provider. Its bridge uses TLS 1.3, TLS_GOSTR341112_256_WITH_KUZNYECHIK_MGM_L, GC256A and gostr34102012_256a. System TLS also protects API and login traffic. The app contains third-party cryptographic implementations and is not limited to Apple operating-system encryption. Classification of the supplied GOST TLS implementation and required export documents remains under review.
```

Получить export specialist conclusion по VPN/Go/OpenSSL/GOST, применимым
исключениям, ECCN/CCATS/отчётности/лицензиям и территориям. По таблице Apple
standard-outside-OS требует French declaration при Франции; proprietary —
CCATS и French declaration при Франции. Подлинные документы пока отсутствуют.
Точные поля, документы и ссылки Apple: [ENCRYPTION_FORM.md](ENCRYPTION_FORM.md).
Отдельно остаётся **File Timestamp Required Reason blocker обоих targets**;
это не вопрос, решаемый галочкой export compliance.

## App Review Information

| Поле | Значение / статус |
| --- | --- |
| Sign-in required | **YES** для подписки/аккаунта; Brew доступен гостю |
| User name | appreview.ios@teavpn.cc |
| Password | Ввести напрямую из `artifacts/app-review-20261210/APP_REVIEW_FIELDS.private.txt`; в этот файл не переносить |
| First name | Madina |
| Last name | Zhetibayeva |
| Phone | +77474208854 |
| Email | admin@teavpn.cc |
| Attachment | При необходимости реальное видео hardware router flow; не прикладывать приватный аудит/пароль |

Review account complimentary access действует до 08.06.2027, не имеет admin
прав. Live API/config/canary проверены; полный текущий binary/device QA нет.
Перед будущей подачей повторить login/срок/config, сохранить review account
рабочим; для удаления тестировать другой одноразовый аккаунт.

Notes — копировать только английский блок. Владелец принял риск отсутствия
physical QA; инструкции подготовлены по коду и live API, не по новому iPhone прогону:

```text
TeaVPN provides VPN connectivity for iPhone and iPad and optional management of compatible TeaVPN routers. The app does not offer in-app purchases or checkout.

FIRST LAUNCH
On the "Data and VPN" screen, select EN if needed, read the disclosure, select the acknowledgement checkbox and tap "AGREE AND CONTINUE". This disclosure is also available in Settings > Data and VPN.

REVIEW ACCOUNT
Use the username and password provided in the Sign-In Information fields. To sign in: Settings > Sign in > Continue with email > I have a password. Enter the review credentials and tap SIGN IN. Use the password option; no email code or Telegram confirmation is needed for this login.
The dedicated review account has complimentary VPN access through June 8, 2027. No payment is required.

PHONE VPN
Open the VPN tab, select an available country, tap CONNECT and allow iOS to add a VPN configuration. Wait for "VPN CONNECTED". Tap DISCONNECT to stop. Disconnect and reconnect after changing country. No router is required for phone VPN.

FREE GUEST MODE / TEA BREW
Sign out in Settings > Profile to test guest mode. Open the Brew tab and tap the tea cup to earn free VPN seconds. Wait for the balance to update, then open the VPN tab and tap CONNECT. Free guest VPN uses Auto through Kyrgyzstan and consumes the earned time balance. Registration is not required for this mode.

ACCOUNT AND ROUTERS
Account deletion is available at Settings > Profile > DELETE ACCOUNT and requires confirmation.
Router management is an optional accessory feature. It requires a compatible TeaVPN router paired to the signed-in account. Phone VPN and router VPN operate separately; a router is not required to test the phone VPN or TEA BREW.

Privacy policy: https://teavpn.cc/legal/privacy
Support: https://teavpn.cc/help
Review contact: admin@teavpn.cc
```

## Остальные поля и действия владельца

| Раздел | Что сделать / неразрешённое условие |
| --- | --- |
| App Information / Bundle ID | app.teavpn.ios; app ID 6845230672 из ТЗ. Проверить принадлежность корректному издателю |
| SKU / Seller / Developer Name / Copyright | Сверить существующие данные и права правообладателя. Не придумывать SKU/издателя, не подменять AVISEN оператором |
| Agreements / membership | Правдиво решить с Apple сведения случайного бизнес-аккаунта; предоставить реальные документы/полномочия. Upload запрещён до решения и подтверждения владельца |
| Age Rating / content rights | Пройти актуальную анкету по фактическим функциям. Не назначать rating «4+» автоматически; prize/league flow выключен, пользовательские имена/контент и внешние ссылки учесть |
| Pricing | Бесплатное скачивание по ТЗ. Коммерческие тарифы не менять |
| Availability | RUS — предложено, не подтверждён допуск VPN в России. Требуется территориальная правовая оценка, наличие юрлица её не заменяет |
| Monetization / IAP | StoreKit/IAP не внедрялись. Допустимость существующего платного доступа без IAP остаётся отдельным вопросом Apple. Не заявлять reader exception без основания |
| Screenshots | Candidate ZIP указан ниже; четыре активных состояния на обоих устройствах пока отсутствуют. Не загружать guest alert как выбор платного сервера |
| Accessibility / возраст / regional compliance | Отвечать только по проверенным сценариям и действующим формам; непроверенные возможности не декларировать как supported |
| Build selection | Текущий подписанный кандидат build 7; пересборка не нужна для одних backend/docs изменений. Изменение native manifest/library впоследствии потребует нового build |
| Version release | В будущем выбрать Manual release. Сейчас не отправлять на Review, не публиковать, не загружать build |

ZIP подготовленного гостевого набора после решения владельца оставить
активные состояния непроверенными:
`artifacts/release-blockers-20261210/TeaVPN-0.5.0-build7-RU-screenshots.zip`.
В нём 12 настоящих guest captures; connected/paid/Brew-balance states не
подменены и остаются отсутствующими. Оригинальный candidate ZIP сохранён:
`artifacts/release-final-20261210/release-screenshots/TeaVPN-0.5.0-build7-RU-candidate-screenshots.zip`.
Это 12 guest captures правильных размеров, **не завершённый final set**.
Порядок настоящих captures: [DEVICE_QA.md](DEVICE_QA.md).

Подписанный архив:
`mobile/ios/build/app-store/20261210-035957/TeaVPN.xcarchive`.
IPA: `mobile/ios/build/app-store/20261210-035957/export/TeaVPN.ipa`.
SHA-256 `8d370cc8ffcf4e74b888a9937eb387b57d8312befde464657d84785b4c330856`.

Открытые блокеры: production history и safe rollout; пять affected scope rights;
native FileTimestamp; export/GOST; publisher identity,
Россия и модель paid access без IAP остаются нерешёнными.
Physical QA/активные screenshots отложены по решению владельца. Primary Mongo
restore и standby code/config backup verification выполнены; полного запуска
standby сервисов из копии не было.
