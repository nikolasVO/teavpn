# TeaVPN 0.5.0 (11) — пакет для повторной отправки в App Review

Ответ на отказ **0.5.0 (9), Guideline 2.1 — App Completeness** (вопросы Apple по 5.4:
какие данные собирает VPN, для чего, кому передаются). Кандидат к повторной отправке.

Что изменено в Build 11 (кратко):

- сервер: полностью удалены сборщики истории доменов/DNS (`domain_monitor`, `xray_log_parser`,
  `dns_monitor`, `routes/xray_domains`, DNS-логи, history-экраны админки), сравнение с реестром РКН;
  удаление истории по проверенному перечню; `ufw logging off` и journald 7 дней на узлах;
  TTL для сессий, событий и счётчиков (см. `docs/PRIVACY_CLEANUP_RU.md`);
- iOS: короткий точный текст «Данные и VPN» (RU/EN, версия `2026-12-16.1`); вместо
  «подписка/тариф» — «доступ аккаунта»; нет ссылки на сайт и демо-экрана активации; скрыты
  сезон/рейтинг/призы TEA BREW; удалена заглушка «Уведомления пока недоступны»;
  `CURRENT_PROJECT_VERSION = 11`. Изменения Privacy Manifest требуют подтверждения фактического использования.

---

## (a) Черновик ответа в Resolution Center (EN)

Перед отправкой сверить утверждения с проверкой production и фактическим состоянием резервных копий. Отдельно закрыть вопрос [вызовов FileTimestamp](FILE_TIMESTAMP_REVIEW_REQUEST.md) для фактических нативных библиотек. Удаление исторических данных описывать только по подтверждённым результатам.

```
Hello App Review team,

Thank you for your questions. Please find our answers below. Build 11 includes the changes described.

Who provides the service
TeaVPN is operated by Skill Genius LLP (Kazakhstan, BIN 230940003876). [Confirm the legal publisher, its relationship to the operator, and applicable authorizations before submitting.]

1. What user data does the VPN collect?
Build 11 removes the TeaVPN components that recorded browsing and DNS history. Our production verification covers the active servers, stored history and backups. [Insert verified results and disclose any retained copies and their expiry dates before submitting.] VPN nodes still process destination addresses and DNS requests as needed to route traffic.
To provide the service we store only:
- account ID (or a pseudonymous guest ID if the user does not sign in) and, for signed-in users, the email or Apple/Telegram identifier used to sign in;
- the selected country / VPN server, installation and device identifiers, and service diagnostics;
- connection timestamps (session start and end);
- traffic volume (byte counters per day);
- TEA BREW progress and the free-time balance.
The candidate sets usage TTLs for session, event and daily counter records. [Confirm effective durations and scope on production before submitting.]

2. For what purposes is the data used?
- authentication and account security;
- access control (whether the account or guest may connect, and to which countries);
- calculating and spending the free-time balance earned in TEA BREW;
- abuse prevention (for example, limiting simultaneous sessions and automated tapping).
The data is not used for advertising, tracking or profiling.

3. Is the data shared with or stored by third parties?
TeaVPN does not sell personal data or use it for advertising or tracking. Infrastructure providers host the VPN and backend. Resend delivers email sign-in codes. Apple and Telegram process data when users choose their sign-in methods. Public DNS resolvers used by current configurations include Cloudflare and Google, which process DNS requests under their own privacy policies. The privacy policy describes these providers and the purposes for which they process data.

Deletion
Users can delete their account in Settings > Profile > Delete account, or a guest account in Settings > Guest account and deletion > Delete guest account. Deletion requests can also be sent via https://teavpn.cc/help.

Privacy policy: https://teavpn.cc/legal/privacy

Best regards,
TeaVPN team
```

## (b) Review Notes (поле App Review Information → Notes)

```
TeaVPN 0.5.0 (11): phone VPN, free time-based TEA BREW guest VPN and optional router management. No in-app purchases. No purchase required.

FIRST LAUNCH: on "Data and VPN" tap EN if needed, read, turn on the acknowledgement and tap AGREE AND CONTINUE. It can be reopened in Settings > Data and VPN.

REVIEW ACCOUNT: use the Sign-In Information credentials: Settings > Sign in > Continue with email > I have a password > SIGN IN. The account has complimentary access; no code or payment is needed.

PHONE VPN: VPN tab > choose a country > CONNECT; allow the iOS VPN configuration and wait for VPN CONNECTED. DISCONNECT stops it.

TEA BREW (no sign-in): sign out in Settings > Profile. In the Brew tab tap the cup and wait for confirmed seconds (at least 30), then CONNECT. Free mode uses Auto through Kyrgyzstan and spends the earned balance.

DELETION: Settings > Profile > DELETE ACCOUNT, or Settings > Guest account and deletion > DELETE GUEST ACCOUNT, then confirm.

ROUTERS: router management requires a compatible paired router; none is paired to the review account.

DATA: See our reply in Resolution Center and the privacy policy for VPN processing, historical data and retention details.
```

## (c) Описание App Store

### RU

```
TeaVPN — VPN для iPhone и iPad с бесплатным временем в TEA BREW и управлением совместимым домашним роутером.

VPN НА ВАШЕМ УСТРОЙСТВЕ
Подключайтесь к VPN-серверам, выбирайте страну и следите за состоянием соединения. Доступные страны и срок зависят от доступа вашего аккаунта.

TEA BREW
Заваривайте цифровой чай касаниями и получайте бесплатное время VPN. Начать можно без регистрации. Бесплатное подключение работает в режиме «Авто».

ДОМАШНИЙ РОУТЕР
Управляйте совместимым роутером, привязанным к вашему аккаунту: включайте VPN, выбирайте страну и настраивайте исключения.

АККАУНТ И ДАННЫЕ
Вход через Apple, email или Telegram — по желанию. Из Настроек можно удалить аккаунт или гостевой профиль. О том, какие данные обрабатываются при подключении, рассказывает политика конфиденциальности.

Политика конфиденциальности: https://teavpn.cc/legal/privacy
Поддержка: https://teavpn.cc/help
Условия использования: https://teavpn.cc/legal/terms
```

### EN

```
TeaVPN is a VPN for iPhone and iPad with free time from TEA BREW and control of a compatible home router.

VPN ON YOUR DEVICE
Connect to VPN servers, choose a country and see the connection status. Available countries and the access period depend on your account access.

TEA BREW
Brew digital tea with taps and earn free VPN time. No registration needed to start. Free connections use Auto mode.

HOME ROUTER
Control a compatible router linked to your account: turn VPN on, choose a country and set exceptions.

ACCOUNT AND DATA
Optional sign-in with Apple, email or Telegram. You can delete your account or guest profile in Settings. The privacy policy explains which data is processed when you connect.

Privacy policy: https://teavpn.cc/legal/privacy
Support: https://teavpn.cc/help
Terms of use: https://teavpn.cc/legal/terms
```

What's New (RU): «Обновлён экран „Данные и VPN“, упрощён раздел доступа аккаунта, исправления.»
What's New (EN): "Updated Data and VPN screen, simplified account access section, fixes."

## (d) App Privacy (App Store Connect → App Privacy)

Tracking: **No** (для всех типов). Все — **Linked to the user**, Purpose — **App Functionality**.

| Категория ASC | Тип | Выбрать |
| --- | --- | --- |
| Contact Info | Email Address | ✅, если доступен вход по email или Apple relay |
| Identifiers | User ID | ✅ |
| Identifiers | Device ID | ✅ |
| Usage Data | Product Interaction | ✅ |
| Usage Data | Other Usage Data | ✅ (время подключений, объём трафика, баланс времени) |
| Diagnostics | Other Diagnostic Data | ✅ |
| Browsing History | Browsing History | Сверить сбор данных и прежние копии. До проверки сохраняется действующая декларация. |

Примечание: в `TeaVPN/Resources/PrivacyInfo.xcprivacy` также объявлены Email Address, Name,
Gameplay Content, Other User Content/Contact Info, Customer Support, Purchase History и Other Data Types
(сохранены из прежней сборки). Если email-вход остаётся включённым, добавьте в ASC **Contact Info →
Email Address** (App Functionality, Linked, No tracking) — ответы ASC и манифест не должны противоречить друг другу.

## (e) Export Compliance

Для коммерческой подписи и отправки перепроверьте точную сборку по [ENCRYPTION_REVIEW.md](ENCRYPTION_REVIEW.md) и ответы по действующим документам владельца. Сборка включает Network Extension и криптографические библиотеки. В форме учитывайте фактический состав бинарника и согласованные документы для выбранных территорий.

## (f) Территории

Первый релиз согласован для России. Сверьте список территорий в App Store Connect и решение владельца по [экспорту и территориям](RUSSIA_EXPORT_PUBLISHER_DECISIONS.md). Отдельно проверьте требования к распространению VPN в каждой добавляемой стране.

## (g) Чек-лист владельца

1. **Серверы**: проверить и опубликовать backend, затем пройти `docs/PRIVACY_CLEANUP_RU.md` и сохранить результаты по базе, журналам и резервным копиям.
2. **Build 11 в Xcode** (Mac): `mobile/ios/TeaVPN.xcodeproj`, схема TeaVPN, Release, Any iOS Device;
   проверить Version 0.5.0 / Build 11; Product → Archive → Distribute → App Store Connect.
3. **TestFlight**: установить Build 11 на iPhone; проверить экран «Данные и VPN», подключение VPN,
   TEA BREW, удаление гостя, отсутствие слов «подписка/тариф» и экрана призов.
4. **App Store Connect**: выбрать Build 11 для версии 0.5.0; обновить описание (c), App Privacy (d),
   Export Compliance (e), территории (f), Review Notes (b); проверить, что Privacy Policy URL
   https://teavpn.cc/legal/privacy открывается и текст на сайте совпадает с экраном в приложении.
5. **Ответ Apple**: заполнить фактические результаты очистки в тексте (a) и сверить его с опубликованной политикой и формой App Privacy перед отправкой.
6. **Resubmit**: Submit for Review.
