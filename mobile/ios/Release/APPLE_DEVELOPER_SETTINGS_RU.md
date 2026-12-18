# TeaVPN: что проверить в Apple Developer и App Store Connect

17 декабря 2026 года. Владелец уточнил реальную модель: пользователь покупает
подписку на сайте, затем входит в тот же аккаунт TeaVPN в iOS и получает уже
действующий доступ с backend. Это соответствует текущим NativeAccountClient/
NativeAccountModel. Отдельный VPN-сертификат или код активации в этот сценарий
не добавляется. В коде нет StoreKit/Apple checkout; серверный доступ остаётся.

Позже17.12 владелец сообщил, что настройки ASC изменены. Независимое чтение
их сохранённых значений здесь не выполнено. Эта проверка также
**не сохраняла настройки Apple**: в доступном Chrome нет открытой Apple Developer/
App Store Connect сессии. Наличие/отсутствие IAP-продуктов в аккаунте пока не
подтверждено. Не считать подготовленный JSON доказательством сохранённой формы.

## Где и под какой учётной записью

- **На VPS под владельцем:** Apple Developer portal, договоры/DSA, страны,
  возрастная анкета, App Privacy, IAP-продукты и отправка Review.
- **На Mac под своим приглашённым Apple Account:** Xcode, код, сборка/подпись,
  загрузка в существующую команду `GYKLS69DQ3`. macOS/iCloud не переключаются.
- Если владелец назначит вашему Apple Account роль **App Manager** с доступом
  к TeaVPN, большинство форм ASC можно вести с Mac. Юридические подтверждения
  и договоры остаются у владельца.

Для изменения IAP metadata нужны Account Holder/Admin/App Manager; Developer
может читать их: [роли Apple](https://developer.apple.com/help/app-store-connect/manage-in-app-purchases/view-and-edit-in-app-purchase-information).

## 1. Apple Developer: проверить App ID, не искать «покупок нет»

Владелец: developer.apple.com/account → **Certificates, Identifiers & Profiles →
Identifiers → `app.teavpn.ios`**. Проверить команду `GYKLS69DQ3`.
Расширение имеет ID `app.teavpn.ios.PacketTunnel`.

У explicit App ID **In-App Purchase включена Apple по умолчанию**. Если checkbox
серый/недоступный, это ожидаемо. Само наличие capability не создаёт магазин,
продукт, подписку или checkout и не является публичным заявлением о покупках.
Отключать её ради удаления надписи не требуется. [Пояснение Apple](https://developer.apple.com/help/account/identifiers/register-an-app-id).

В исходных entitlements приложения и расширения есть
`com.apple.developer.networking.networkextension = packet-tunnel-provider`;
у приложения также Sign in with Apple и keychain groups. Их не выключать при
очистке покупок. App ID, signing certificates и provisioning profiles не
пересоздавать: пользовательский аккаунт TeaVPN и подпись приложения — разные вещи.
Сохранённые настройки портала не прочитаны: это сверка локальных entitlements.

## 2. App Store Connect: реальные продукты и привязка к Review

Владелец: appstoreconnect.apple.com → **Apps → TeaVPN** (App ID `6845230672`),
затем раздел **Monetization**:

1. Открыть **In-App Purchases** и проверить список.
2. Открыть **Subscriptions** и проверить группы и продукты.
3. Если списки пусты, ничего создавать для текущего клиента не нужно. Нельзя
   на основании пустого списка считать вопрос Apple3.1 уже решённым.
4. Если есть записи, сначала зафиксировать Product ID, тип, статус, доступность
   и использовались ли они клиентами. Не удалять продукты, не выключать продажи
   и не менять действующие подписки ради очистки текста.
5. Открыть версию **0.5.0** / её draft submission. В блоке **In-App Purchases and
   Subscriptions** или списке items проверить, что нет ошибочно добавленного
   неиспользуемого IAP. При необходимости убрать только его привязку к этой
   черновой отправке, сохранив сам продукт и права клиентов. Не добавлять IAP
   в Review, когда соответствующая функциональность в бинаре не реализована.

Итог нужно записать по фактическому экрану: «продуктов нет» либо список/статусы,
а не предположить по отсутствию StoreKit в коде. Нет единственного переключателя
ASC, который превратит внешний платный доступ в одобренное исключение.

## 3. App Store: убрать предложения купить, сохранить описание функций

В версии0.5.0 проверить обе локализации: Description, Promotional Text, Subtitle,
скриншоты, app previews, события и рекламируемые IAP. Убрать цены, предложения
купить/продлить, «перейдите на сайт для оплаты» и прямые ссылки на checkout.
Обычные ссылки Privacy Policy/Support остаются нужны.

Актуальные описания: [APP_STORE_METADATA.json](APP_STORE_METADATA.json).
Последняя отрицательная фраза о покупках удалена из английского описания и
из RU/EN текста экрана «Данные и VPN». В приложении остаются вход, статус,
срок/ограничения доступа и VPN. Внутренние имена server API вроде `subscription`
не являются рекламой и сохраняются ради совместимости.

Нельзя писать, что весь сервис бесплатен: бесплатна загрузка приложения и
отдельный TEA BREW; у сайта остаются платные подписки. Коммерческие тарифы и
права пользователей не менялись.

## 4. App Privacy: эти «покупки» означают данные, а не checkout

Apps → TeaVPN → **App Privacy**. Сверить с
[APP_PRIVACY_FINAL.md](APP_PRIVACY_FINAL.md):

| Категория | Для текущей реализации |
| --- | --- |
| Payment Info | Не выбирать: iOS не вводит/передаёт карту или способ оплаты; отдельный веб-checkout не является формой оплаты в iOS |
| Purchase History | Пока сохранять: аккаунтный API возвращает действующий план, срок и ограничения существующего доступа; переименование UI не меняет этот поток |
| User ID / Device ID / Email | Не снимать из-за удаления кнопок оплаты: вход и учёт устройств продолжаются |
| Gameplay Content / Product Interaction | Сохранять: обычный TEA BREW продолжает обрабатывать прогресс и нажатия |

Эти ответы отражают текущую реализацию, а не утверждение, что всякий VPN-профиль
обязательно собирает Purchase History. При реальном изменении API нужен новый
анализ данных. Не выбирать «данные не собираются», если обработка продолжается.
[Требование Apple о достоверности декларации](https://developer.apple.com/help/app-store-connect/manage-app-information/manage-app-privacy/).

## 5. Страны, цена загрузки и конкурсы: текущий план18.12

- **Pricing and Availability:** Free для загрузки приложения; Specific Countries
  or Regions → все текущие территории, кроме **China mainland (`CHN`)** и
  **France (`FRA`)**. Сохранение нового исключения FRA ещё не подтверждено.
  HKG/MAC/TWN включены; auto-add будущих территорий выключен.
- **App Information → Age Ratings → Edit → Chance-Based Activities:** Contests —
  None; Simulated Gambling — None; Gambling — No; Loot Boxes — No. Save.
- **Business → Agreements / Compliance:** проверить договоры и DSA для ЕС.

Точные действия/роли и дальнейший upload: [общая инструкция](APP_STORE_PUBLISH_GUIDE_RU.md).
Владелец сообщил о сохранении настроек; в текущей локальной браузерной сессии
их значения не перечитаны.

## 6. Что правдиво объяснить App Review

Внутренняя записка Review может описывать платный сервис; это не маркетинговый
призыв пользователя к оплате. Для текущей реализации подходит описание:

> TeaVPN is a free iOS client for the TeaVPN service. Existing customers sign in with the same TeaVPN account they use on our website. The app retrieves their existing access status, expiry and limits from our backend. Subscriptions are sold on the website. The iOS app has no checkout, price offers or purchase buttons. Separate free TEA BREW access is also available.

Это объяснение фактов, **не подтверждённое исключение из3.1**. Оно не заменяет
три ответа о VPN, credentials reviewer account и проверку финального build.

Apple3.1.1 требует IAP для соответствующих платных функций;3.1.3 описывает
исключения. Сам вход в тот же аккаунт, внешняя оплата и отсутствие purchase CTA
не доказывают, что конкретный VPN автоматически подпадает под исключение.
Применимое основание для текущей модели пока не подтверждено; разные storefronts
имеют разные условия. Если оно не подтверждается, потребуется отдельное
решение по продукту/IAP, а не скрытие оплаты в Notes.
[Действующие правила Apple](https://developer.apple.com/app-store/review/guidelines/#payments).

## Что сделать сейчас

Пункты1–5 владелец сообщил выполненными. Следующий этап — новый билд12
версии0.5.0, затем его проверка и привязка к существующей карточке.
Это настройка карточки, не команда пересобрать/загрузить старый Build11.
После закрытия FileTimestamp/export, модели3.1, операторских/инфраструктурных
условий и policy нужен один новый подписанный кандидат и TestFlight QA.
Старый IPA11 не содержит последних source changes; Review не отправлялся.
