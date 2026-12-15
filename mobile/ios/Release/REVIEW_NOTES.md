# App Review Information — TeaVPN 0.5.0 / build 9

Актуализировано 15 декабря 2026 года (МСК) для подписанного Build 9.
Загрузка/выбор Build 9 и реальные поля ASC независимо не проверены. Отправка
на Review не выполнялась. Notes описывают известные ограничения; они не означают
готовность релиза. Новая policy подготовлена, публичный сайт пока отдаёт прежнюю.

## Поля формы

| Поле | Значение |
| --- | --- |
| Sign-in required | Yes — аккаунт нужен для проверки функций подписки; бесплатный режим также доступен гостю |
| User name / Password | Из локального [приватного файла](../../../artifacts/app-review-20261210/APP_REVIEW_FIELDS.private.txt); не добавлять пароль в Git |
| First name | Madina |
| Last name | Zhetibayeva |
| Phone number | +77474208854 |
| Email | admin@teavpn.cc |

Контактное лицо и email подтверждены владельцем в этой сессии.
Создан отдельный пользовательский аккаунт с бесплатным доступом для ревью
до **8 июня 2027 года** через штатный механизм приглашения с VPN-грантом.
Покупка и списание средств не выполнялись.

## Notes — скопировать только содержимое блока

```text
TeaVPN 0.5.0 (9) provides VPN connectivity for iPhone and iPad, free time-based guest access through TEA BREW, and optional management of compatible TeaVPN routers. The app does not offer in-app purchases, checkout, or links prompting users to buy access. The review account has complimentary access; no purchase is required.

FIRST LAUNCH
On the "Data and VPN" screen, select EN if needed, read the disclosure, select the acknowledgement checkbox and tap "AGREE AND CONTINUE". This disclosure is also available in Settings > Data and VPN.

REVIEW ACCOUNT
Use the username and password provided in the Sign-In Information fields. To sign in: Settings > Sign in > Continue with email > I have a password. Enter the review credentials and tap SIGN IN. Use the password option; no email code or Telegram confirmation is needed for this login.
The dedicated review account has active complimentary VPN access until June 8, 2027. No email code, Telegram approval, payment, or personal account belonging to the owner is required for password sign-in.

PHONE VPN
Open the VPN tab, select an available country, tap CONNECT and allow iOS to add a VPN configuration. Wait for "VPN CONNECTED". Tap DISCONNECT to stop. Disconnect and reconnect after changing country. No router is required for phone VPN.

FREE GUEST MODE / TEA BREW
Sign out in Settings > Profile to test guest mode. Open the Brew tab and tap the tea cup to earn free VPN seconds. Wait for the confirmed balance to update; earning at least 30 seconds provides time for a connection check. Open the VPN tab and tap CONNECT, then approve the system VPN configuration if prompted. Free guest VPN uses Auto through Kyrgyzstan and consumes the earned balance; the connection may stop when this balance is exhausted. Registration is not required. Prize distribution has not launched.

ACCOUNT AND ROUTERS
Account deletion is initiated at Settings > Profile > DELETE ACCOUNT and requires confirmation. A recent sign-in may be requested. It revokes sign-in and VPN access, removes primary login details, and requests cancellation of future website renewals. Apple token revocation and server-side profile reconciliation run asynchronously. See the current limitations below.
Router management is an optional accessory feature. It requires a compatible TeaVPN router paired to the signed-in account. Phone VPN and router VPN operate separately; a router is not required to test the phone VPN or TEA BREW.
No router is paired to the review account.

CURRENT LIMITATIONS
Collection of new browsing-history records through TeaVPN's Xray logs and API collectors has been disabled. Previously collected domain history and logs linked to VPN profiles remain stored, and DNS providers have their own processing and retention. The service is not represented as no-logs. The embedded Build 9 disclosure predates this server change and still describes domain logging/checks; updating the website does not change the embedded screen.
The deletion API now accepts authenticated guests as well as registered accounts, revokes access and erases the checked granular game records. Build 9 does not provide a complete guest deletion flow in its interface. Historical network records, some accounting/access identifiers and backups remain; complete erasure and retention limits are still unresolved. This is not a claim that all retained records are legally required.
Fresh authenticated server checks on December 15 returned distinct DE and PL exits, with PL matching 166.0.23.162. The earlier physical Build 9 check reached system connected state but HTTPS failed. Server delivery has since been changed to an already supported encrypted MAX ingress. The actual API configurations passed repeated HTTPS, DNS and Brew API checks using the pinned Apple core on macOS and the unchanged native configuration projection. The owner removed the phone; a physical post-fix check remains pending.

Privacy policy: https://teavpn.cc/legal/privacy
Support: https://teavpn.cc/help
Review contact: admin@teavpn.cc
```

## Проверка выданного доступа 15.12.2026

- Прежние email/пароль проверены через публичный iOS login: HTTP 200; пароль не менялся.
- Active Apple App Review до 08.06.2027, профиль ready на RU3/RU4; штатный grant delivered/done.
- DE/PL config: 200 с точными capabilities iOS Build 9; текущая выдача использует attested VLESS/REALITY MAX (SNI max.ru), без дополнительной GOST-обёртки. Встроенный ГОСТ из IPA не удалён.
- Авторизованные обычные VLESS-пробы DE/PL: HTTPS по IP и домену успешны,
  DE `23.27.25.109`, PL `166.0.23.162`; DNS подтверждён.
- Финальные реальные API configurations дополнительно прошли 12 HTTPS/DNS/Brew API проверок: два прогона для DE/PL, pinned Apple LibXray macOS и неизменённый PhoneVPNConfiguration.runtime. TUN заменён локальным SOCKS только в диагностике; это не physical post-fix QA.
- Административный API: 403. Созданный проверочный сеанс отозван.
- Остальные неизменённые страны заново в этой итерации не прогонялись.
- Приватный пароль: `artifacts/app-review-20261210/APP_REVIEW_FIELDS.private.txt`.
- Receipt без пароля: `artifacts/build9-handoff-20261215/reviewer-final.json`.

Контактные данные выше сохранены из ранее подтверждённых владельцем.
Роутер к аккаунту не привязан; эта optional-функция требует отдельного устройства.
Полный physical QA текущей доставки TestFlight не подтверждён.

## Остальные условия подачи

[Итог Build 9 и блокеры](BUILD9_HANDOFF_20261215.md),
[App Privacy](APP_PRIVACY_BUILD9_20261215.md),
[проверка policy](PRIVACY_POLICY_BUILD9_20261215.md),
[FileTimestamp / ГОСТ](NATIVE_EXPORT_BUILD9_20261215.md).
Не утверждать no-logs, полное удаление, готовность FileTimestamp или подтверждённое
export exemption. Встроенный disclosure и отсутствие guest deletion UI требуют
следующего build. Исправление renderer Brew сохраняет внешний интерфейс.

Другие оставшиеся проверки сборки, типа Apple Developer Organization,
территорий и export compliance: [APP_STORE.md](../Docs/APP_STORE.md),
[STATUS.md](STATUS.md), [PRIVACY_REVIEW.md](PRIVACY_REVIEW.md).
Официальные требования к доступу ревьюера:
https://developer.apple.com/help/app-review/before-submitting-for-review/complete-review/
