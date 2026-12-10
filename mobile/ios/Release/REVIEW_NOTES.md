# App Review Information — TeaVPN 0.5.0 / build 7

Подготовлено 10 декабря 2026 года (МСК). Текст Notes ниже предназначен для
App Store Connect; служебные пояснения в Apple не копировать.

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

## Проверка выданного доступа

- Установка профиля завершена штатной очередью; есть подтверждения RU3 и RU4.
- Вход по email/паролю через публичный iOS API: HTTP 200.
- Подписка в ответе account: active / Apple App Review.
- Конфигурации DE, FI, GB, KG, PL, SG: HTTP 200.
- Через каждый профиль DE, FI, GB, KG, PL и SG выполнены HTTPS-запросы к
  IP-адресу и домену; для каждого совпал выходной IP, DNS подтверждён.
- Попытка доступа к административному API с токеном ревьюера: HTTP 403.
- Созданный для проверки сеанс отозван. Учётные данные ревьюера остаются действительными.
- Приватные результаты и пароль находятся в игнорируемом
  `artifacts/app-review-20261210/`, каталог 0700, файл пароля 0600.

Это серверная проверка отдельного аккаунта, не замена проверки подписанного
бинарника через TestFlight. Роутер к аккаунту не привязан. Для демонстрации
Router потребуется отдельное оборудование/видео его работы; в Notes описана
зависимость этой необязательной функции от совместимого роутера.

## Остальные условия подачи

Этот документ не подтверждает полную готовность релиза. По проверке рабочего
сервиса в этой сессии Xray-журналы и сбор посещённых доменов остаются включёнными.
Сверить итоговые App Privacy, экран «Данные и VPN» и публичную политику с
фактической обработкой данных перед подачей. Не переносить в Notes утверждения
об отсутствии журналов.

Другие оставшиеся проверки сборки, типа Apple Developer Organization,
территорий и export compliance: [APP_STORE.md](../Docs/APP_STORE.md),
[STATUS.md](STATUS.md), [PRIVACY_REVIEW.md](PRIVACY_REVIEW.md).
Официальные требования к доступу ревьюера:
https://developer.apple.com/help/app-review/before-submitting-for-review/complete-review/
