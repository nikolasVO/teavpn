# INTEGRATION.md — подключение реального backend к VPN TEA

Документ для backend-команды клиента. Frontend (React + TypeScript) полностью готов и сейчас работает на демо-данных (`MockDataProvider`, `MockAuthProvider`). Чтобы подключить реальный сервис, нужно реализовать REST API по контрактам ниже и заполнить `ApiProvider` / `ApiAuthProvider`.

> Все цены, ссылки и данные в демо — вымышленные. Демо-ссылки подписок имеют вид `https://demo.invalid/sub/DEMO-XXXX` и не дают доступа к VPN.

---

## 1. Архитектура

```
UI (pages, components, miniapp)          src/pages, src/components, src/miniapp
  └─ состояние (React Context)           src/contexts: ThemeContext, DemoModeContext, AuthContext
       └─ хуки данных                     src/hooks/useServiceQuery.ts  (loading / success / unavailable / error)
            └─ сервисный слой             src/services
                 ├─ VpnService (интерфейс)          src/services/VpnService.ts
                 ├─ MockDataProvider (демо)         src/services/MockDataProvider.ts + mockData.ts
                 ├─ ApiProvider (заглушка → REST)   src/services/ApiProvider.ts
                 └─ auth/
                      ├─ AuthService (интерфейс)    src/services/auth/AuthService.ts
                      ├─ MockAuthProvider (демо)
                      └─ ApiAuthProvider (заглушка → REST)
типы домена                               src/types/*.ts
конфигурация                              src/config/*.ts
Telegram SDK wrapper                      src/telegram/*
```

UI никогда не обращается к API напрямую — только через `VpnService` / `AuthService`, полученные из `useDemoMode()`.

## 2. Переключение провайдеров

`src/services/index.ts`:

```ts
export const getVpnService = (demoMode: boolean): VpnService => (demoMode ? mockProvider : apiProvider);
export const getAuthService = (demoMode: boolean): AuthService => (demoMode ? mockAuth : apiAuth);
```

- Демо-режим хранится в `localStorage["vpnbrand:demo-mode"]`, переключается бейджем «Демо-режим», в футере, меню, настройках.
- Значение по умолчанию задаёт переменная окружения `REACT_APP_DATA_PROVIDER`:
  - `mock` (по умолчанию) — демо-режим включён;
  - `api` — демо-режим выключен, используется `ApiProvider`.
- `REACT_APP_VPN_API_URL` — базовый URL API (передаётся в `new ApiProvider(API_BASE_URL)`).
- `REACT_APP_SITE_URL` — боевой домен для canonical/OG.
- Пока методы `ApiProvider` бросают `NotConnectedError`, UI показывает «Функция будет доступна после подключения сервиса».

Для продакшена: реализуйте методы `ApiProvider`/`ApiAuthProvider` через `fetch(`${baseUrl}/...`)`, установите `REACT_APP_DATA_PROVIDER=api` и при желании скройте переключатель демо-режима.

## 3. Конфигурация и плейсхолдеры (чек-лист)

| Файл | Что заменить |
|---|---|
| `src/config/brand.ts` | `VPN_BRAND` (сейчас «VPN TEA»), `CONTACTS.botUsername` (сейчас `vpn_TEA_bot`), `supportTelegram` (сейчас `vpn_tea_support_bot`; email поддержки нет), `MINI_APP_SHORT_NAME` (TODO: пусто — ссылки «Открыть в Telegram» ведут на `https://t.me/vpn_TEA_bot`; после настройки в BotFather → `https://t.me/vpn_TEA_bot/<short_name>`) |
| `src/config/pricing.ts` | цены TEA PLUS/VIP (₽), `STARS_PRICES` (⭐), локации VIP и надбавки, VIP-опции |
| `src/config/payments.ts` | доступные способы оплаты |
| `src/config/apps.ts` | клиенты и платформы, deep-link схемы (`happ://add/<url>`, `hiddify://import/<url>#<name>`), подтверждённость комбинаций |
| `src/content/faq.ts`, `src/content/legal.ts` | FAQ и юридические тексты (все поля `[ПЛЕЙСХОЛДЕР: …]`) |
| `public/robots.txt`, `public/sitemap.xml` | домен (сейчас preview-URL) |
| `.env` фронтенда | `REACT_APP_DATA_PROVIDER`, `REACT_APP_VPN_API_URL`, `REACT_APP_SITE_URL` |
| BotFather | бот, Mini App URL = `https://<домен>/tg`, short name = `MINI_APP_SHORT_NAME` |

## 4. Общие соглашения API

- Базовый путь: `${REACT_APP_VPN_API_URL}/api/v1`. JSON, UTF-8, даты — ISO 8601 (UTC).
- Авторизация: `Authorization: Bearer <token>` (токен из AuthService). Рекомендуется httpOnly cookie для сайта и Bearer для Mini App.
- Суммы: целые числа; `currency: "RUB"` — рубли, `"XTR"` — Telegram Stars.

### Формат ошибки

```json
{ "error": { "code": "SUBSCRIPTION_NOT_FOUND", "message": "Подписка не найдена", "details": {} } }
```

| HTTP | code (пример) | Поведение фронтенда |
|---|---|---|
| 400 | `VALIDATION_ERROR`, `INVALID_EMAIL` | показать `message` у поля |
| 401 | `UNAUTHORIZED`, `INVALID_OTP`, `INIT_DATA_INVALID` | выход / «Неверный код» |
| 403 | `FORBIDDEN` | ErrorState |
| 404 | `*_NOT_FOUND` | ErrorState / 404 |
| 409 | `DEVICE_LIMIT_REACHED` | «Достигнут лимит устройств» |
| 429 | `RATE_LIMITED` | «Повторите позже» |
| 5xx | `INTERNAL` | ErrorState с «Повторить» |

В `ApiProvider` маппинг: 404 → `NotFoundError`, 409/400 → `DomainError(message)`, отсутствие API → `NotConnectedError`.

## 5. Модели данных (`src/types`)

```ts
User { id: string; name: string; avatarUrl?: string; telegramUsername?: string; email?: string; createdAt: string; isDemo: boolean }
UserSettings { name: string; email: string; telegramUsername: string; telegramLinked: boolean; notifications: { expiry: boolean; payments: boolean; news: boolean } }
Tariff { id: string; category: "standard"|"vip"; name: string; periodMonths: number; price: number; priceIsFrom?: boolean; recommended?: boolean; devicesLimit: number; description: string; features: string[] }
Subscription { id; tariffId; tariffName; category; status: "active"|"expiring"|"expired"|"pending"; startedAt: string|null; expiresAt: string|null; devicesLimit; devicesUsed; serversAvailable; subscriptionUrl; autoRenew?: boolean; isDemo }
SubscriptionLink { subscriptionId; url; qrValue; name; isDemo }
Device { id; name; type: "phone"|"computer"|"tablet"; platform: "ios"|"android"|"windows"|"macos"; appName?; addedAt; lastActiveAt }
DeviceInput { name; type; platform }      DeviceUsage { used: number; limit: number }
VipServer { id; plan: "personal"; locationId; country; city; ip; status: "online"|"offline"|"provisioning"|"maintenance"; rentedUntil; connectionsCount; devicesLimit; isDemo }
Order { id; kind: "new"|"renewal"; tariffId; tariffName; periodMonths; amount; currency: "RUB"|"XTR"; status: "created"|"awaiting_payment"|"paid"|"failed"|"cancelled"; paymentMethod?: "card_mir"|"sbp"|"telegram_stars"; vip?: { locationId; optionIds: string[] }; renewSubscriptionId?; subscriptionId?; createdAt }
CreateOrderInput { tariffId; periodMonths; currency?: "RUB"|"XTR"; paymentMethod?; vip?; renewSubscriptionId? }
PayOrderInput { orderId; method; demoOutcome?: PaymentStatus }   // demoOutcome — только для демо, backend игнорирует
PaymentStatusResult { orderId; status: "pending"|"success"|"failed"; updatedAt }
StarsInvoice { orderId; invoiceLink; amount; currency: "XTR"; isDemo }
Payment { id; orderId; amount; currency; method; status; description; createdAt }
SupportTicket { id; number: "VT-1024"; topic: "vpn"|"pay"|"setup"; subject; status: "open"|"in_progress"|"resolved"; priority: "vip"|"standard"; createdAt; updatedAt; messages: SupportMessage[] }
CreateSupportTicketInput { topic: "vpn"|"pay"|"setup"; message }
SupportMessage { id; author: "user"|"support"; text; createdAt }
AuthSession { user: User; token: string; method: "telegram_widget"|"telegram_bot"|"email_otp"|"telegram_miniapp"; isDemo: boolean; label: "Демо-сессия"|"Сессия"; createdAt }
BotAuthRequest { requestId; deepLink; expiresAt }
EmailOtpRequest { requestId; email; codeLength; resendAfterSec }
```

Статус подписки вычисляет backend: `expiring` — до окончания ≤ 7 дней (рекомендация), `pending` — оплачена/создана, но не активирована.

## 6. VpnService — методы и контракты

| # | Метод (TypeScript) | REST | Запрос | Ответ |
|---|---|---|---|---|
| 1 | `getProfile(): Promise<User>` | `GET /me` | — | `User` |
| 2 | `getSettings(): Promise<UserSettings>` | `GET /me/settings` | — | `UserSettings` |
| 3 | `updateSettings(s: UserSettings): Promise<UserSettings>` | `PUT /me/settings` | `UserSettings` | `UserSettings` |
| 4 | `getTariffs(): Promise<Tariff[]>` | `GET /tariffs` | — | `Tariff[]` |
| 5 | `getSubscriptions(): Promise<Subscription[]>` | `GET /subscriptions` | — | `Subscription[]` |
| 6 | `getSubscription(id): Promise<Subscription>` | `GET /subscriptions/{id}` | — | `Subscription` |
| 7 | `getSubscriptionLink(id): Promise<SubscriptionLink>` | `GET /subscriptions/{id}/link` | — | `SubscriptionLink` |
| 8 | `getSubscriptionQR(id): Promise<string>` | `GET /subscriptions/{id}/qr` | — | `{ "qrValue": "https://…" }` (QR рендерит фронт) |
| 9 | `getDevices(): Promise<Device[]>` | `GET /devices` | — | `Device[]` |
| 10 | `getDeviceUsage(): Promise<DeviceUsage>` | `GET /devices/usage` | — | `DeviceUsage` |
| 11 | `addDevice(input): Promise<Device>` | `POST /devices` | `DeviceInput` | `Device` (409 `DEVICE_LIMIT_REACHED`) |
| 12 | `removeDevice(id): Promise<void>` | `DELETE /devices/{id}` | — | `204` |
| 13 | `getVipServers(): Promise<VipServer[]>` | `GET /vip-servers` | — | `VipServer[]` |
| 13a | `getResumeOffer(subId): Promise<ResumeOffer \| null>` | `GET /subscriptions/{id}/resume-offer` | — | `{ "id": "resume-sub_123", "subscriptionId": "sub_123", "percent": 10, "label": "Скидка на возвращение" }` или `null`; только для `expired`, один раз на подписку |
| 14 | `createOrder(input): Promise<Order>` | `POST /orders` | `CreateOrderInput` (+ `offerId?`) | `Order` (+ `offerId`, `discountPercent`, `originalAmount`); `409 OFFER_NOT_AVAILABLE`, если скидка уже использована или подписка не истекла |
| 15 | `getOrder(orderId): Promise<Order>` | `GET /orders/{id}` | — | `Order` |
| 16 | `createStarsInvoice(orderId): Promise<StarsInvoice>` | `POST /orders/{id}/stars-invoice` | — | `StarsInvoice` |
| 17 | `payOrder(input): Promise<PaymentStatusResult>` | `POST /orders/{id}/pay` | `{ "method": "card_mir"|"sbp" }` | `{ "orderId","status":"pending","paymentUrl":"https://acquirer…" }` |
| 18 | `getPaymentStatus(orderId): Promise<PaymentStatusResult>` | `GET /orders/{id}/payment-status` | — | `PaymentStatusResult` |
| 19 | `renewSubscription(subId, periodMonths): Promise<Order>` | `POST /subscriptions/{id}/renew` | `{ "periodMonths": 3, "currency": "RUB" }` | `Order` (`kind: "renewal"`) |
| 19a | `setAutoRenew(subId, enabled): Promise<Subscription>` | `PUT /subscriptions/{id}/auto-renew` | `{ "enabled": true }` | `Subscription` (с полем `autoRenew`); `409` для `expired`/`pending` |
| 20 | `getTransactions(): Promise<Payment[]>` | `GET /payments` | — | `Payment[]` |
| 21 | `getSupportTickets(): Promise<SupportTicket[]>` | `GET /support/tickets` | — | `SupportTicket[]`; **только VIP**, иначе `403 { "code": "VIP_ONLY" }` |
| 22 | `getSupportTicket(id): Promise<SupportTicket>` | `GET /support/tickets/{id}` | — | `SupportTicket` ; **только VIP** (`403 VIP_ONLY`) |
| 23 | `createSupportTicket(input): Promise<SupportTicket>` | `POST /support/tickets` | `{ "topic": "vpn", "message": "…" }` → backend задаёт `number`, `subject` (заголовок темы), приветственные сообщения и автоответ | `SupportTicket` ; **только VIP** (`403 VIP_ONLY`) |
| 24 | `sendSupportMessage(ticketId, text): Promise<SupportMessage>` | `POST /support/tickets/{id}/messages` | `{ "text": "…" }` | `SupportMessage` ; **только VIP** (`403 VIP_ONLY`) |
| 24a | `rateTicket(ticketId, { rating, reasons?, comment? }): Promise<SupportTicket>` | `POST /support/tickets/{id}/rating` | `{ "rating": "down", "reasons": ["Долго отвечали"], "comment": "…" }` | `SupportTicket` с `feedback: { rating, reasons, comment, ratedAt }`; только для `resolved`; повторно — `409 ALREADY_RATED`; **только VIP** |
| 24b | `reopenTicket(ticketId): Promise<SupportTicket>` | `POST /support/tickets/{id}/reopen` | — | `SupportTicket` со `status: "open"` и системным сообщением (`author: "system"`) |
| 24c | `submitArticleFeedback(slug, { helpful, reasons?, comment? }): Promise<void>` | `POST /help/articles/{slug}/feedback` | `{ "helpful": false, "reasons": ["Устарело"], "comment": "…" }` | `204`; один голос на пользователя/браузер (повторный заменяет) |
| 24d | `getArticleFeedbackStats(): Promise<ArticleFeedbackStat[]>` | `GET /help/feedback/stats` | — | `[{ "slug": "setup-v2rayng", "title": "…", "up": 6, "down": 7, "helpfulPct": 46, "topReasons": [{ "reason": "Устарело", "count": 4 }] }]` — отсортировано по `helpfulPct` по возрастанию; доступ только для админов |
| 25 | `telegramAuth(initData): Promise<TelegramAuthResult>` | `POST /auth/telegram/webapp` | `{ "initData": "<raw>" }` | `{ "user": User, "token", "expiresAt" }` (дубликат AuthService.telegramAuth, оставлен для совместимости) |
| 26 | `resetDemoData(): Promise<void>` | — | — | только демо, в API не реализуется (`NotConnected`/no-op) |

### Примеры JSON

`GET /subscriptions/{id}`:
```json
{ "id": "sub_123", "tariffId": "standard-3m", "tariffName": "TEA PLUS · 3 месяца", "category": "standard",
  "status": "active", "startedAt": "2026-09-27T10:00:00Z", "expiresAt": "2026-12-26T10:00:00Z",
  "devicesLimit": 3, "devicesUsed": 2, "serversAvailable": 6,
  "subscriptionUrl": "https://sub.example.com/s/8f3a…", "isDemo": false }
```

`GET /subscriptions/{id}/link`:
```json
{ "subscriptionId": "sub_123", "url": "https://sub.example.com/s/8f3a…", "qrValue": "https://sub.example.com/s/8f3a…", "name": "VPN TEA", "isDemo": false }
```

`POST /orders`:
```json
// запрос
{ "tariffId": "vip-personal", "periodMonths": 1, "currency": "RUB", "paymentMethod": "sbp",
  "vip": { "locationId": "se", "optionIds": ["reserve-ip"] } }
// ответ
{ "id": "ord_789", "kind": "new", "tariffId": "vip-personal", "tariffName": "VIP тариф", "periodMonths": 1,
  "amount": 5440, "currency": "RUB", "status": "awaiting_payment", "paymentMethod": "sbp",
  "vip": { "locationId": "se", "optionIds": ["reserve-ip"] }, "createdAt": "2026-10-25T12:00:00Z" }
```
Сумму **всегда** считает backend; цены во фронтенд-конфиге — только витрина.

`GET /orders/{id}/payment-status`:
```json
{ "orderId": "ord_789", "status": "success", "updatedAt": "2026-10-25T12:01:10Z" }
```
После `success` у заказа должен появиться `subscriptionId` (новая подписка или продлённая), его использует экран «Ваша подписка готова!».

`POST /devices` → 409:
```json
{ "error": { "code": "DEVICE_LIMIT_REACHED", "message": "Достигнут лимит устройств" } }
```

## 7. AuthService — методы и контракты

| Метод | REST | Запрос | Ответ |
|---|---|---|---|
| `loginWithTelegramWidget(payload?: Record<string,string>): Promise<AuthSession>` | `POST /auth/telegram/widget` | данные виджета `{ id, first_name, username, photo_url, auth_date, hash }` | `AuthSession` |
| `loginWithGoogle(): Promise<AuthSession>` | `GET /auth/google/start` → редирект Google → `GET /auth/google/callback?code&state` | — (OAuth 2.0 Authorization Code + PKCE, `state` в httpOnly cookie) | `AuthSession` (редирект на `/dashboard`) |
| `startBotLogin(): Promise<BotAuthRequest>` | `POST /auth/telegram/bot/start` | — | `{ "requestId","deepLink":"https://t.me/vpn_TEA_bot?start=auth_<state>","expiresAt" }` |
| `checkBotLogin(requestId): Promise<AuthSession \| null>` | `GET /auth/telegram/bot/{requestId}` | — | `200 AuthSession` или `202 { "status": "waiting" }` → `null` (фронт опрашивает каждые 2,5 с) |
| `simulateBotConfirm(requestId): Promise<void>` | — | — | только демо |
| `requestEmailOtp(email): Promise<EmailOtpRequest>` | `POST /auth/email/otp` | `{ "email" }` | `{ "requestId","email","codeLength":6,"resendAfterSec":30 }` |
| `verifyEmailOtp(requestId, code): Promise<AuthSession>` | `POST /auth/email/verify` | `{ "requestId","code" }` | `AuthSession` или 401 `INVALID_OTP` |
| `logout(): Promise<void>` | `POST /auth/logout` | — | `204` |
| `telegramAuth(initData): Promise<AuthSession>` | `POST /auth/telegram/webapp` | `{ "initData": "<Telegram.WebApp.initData>" }` | `AuthSession` или 401 `INIT_DATA_INVALID` |

`AuthSession` в ответе backend: `{ "user": User, "token": "…", "method": "email_otp", "isDemo": false, "label": "Сессия", "createdAt": "…" }`. Фронт хранит сессию в `localStorage["vpnbrand:session"]` (для продакшена лучше httpOnly cookie + короткий access token).

### Требования к серверной проверке
- **Telegram Login Widget**: проверить `hash` — `HMAC_SHA256(data_check_string, SHA256(bot_token))`, где `data_check_string` — отсортированные `key=value` через `\n` без `hash`; проверить свежесть `auth_date` (например ≤ 24 ч).
- **Вход через бота**: одноразовый `state` в `start`-параметре (сейчас в UI ссылка `?start=auth`; реальная — `?start=auth_<state>`), TTL 5 мин; бот по `/start auth_<state>` подтверждает запрос и привязывает Telegram ID.
- **Email OTP**: 6 цифр, TTL 5–10 мин, не более 5 попыток, лимит отправки (например 1 раз в 30 с и 5 в час на email/IP), хранить хэш кода.

## 8. Telegram Mini App

### Настройка
1. В @BotFather: `/newbot` → получить `bot_token`; `/newapp` (или Bot Settings → Configure Mini App) → URL `https://<домен>/tg`, short name = `MINI_APP_SHORT_NAME`.
2. Ссылка для открытия: `https://t.me/vpn_TEA_bot/<short_name>` (пока short name не задан — `https://t.me/vpn_TEA_bot`) (кнопка «Открыть в Telegram» на сайте). Можно передать `?startapp=<param>`, он придёт в `initDataUnsafe.start_param`.
3. Добавьте Menu Button бота с тем же URL.

### Wrapper `src/telegram`
SDK `https://telegram.org/js/telegram-web-app.js` грузится лениво только на `/tg` (`loadTelegramSdk()`). API `telegram`:
`isInTelegram()`, `initData`, `user`, `colorScheme`, `themeParams`, `safeArea`, `ready()`, `expand()`, `close()`, `onEvent(...)`, `mainButton.show(text, cb)`, `backButton.show(cb)`, `haptic.impact()/notification()`, `showAlert()`, `showConfirm()`, `openLink()`, `openTelegramLink()`, `openInvoice(url): Promise<"paid"|"cancelled"|"failed"|"pending">`. Вне Telegram всё безопасно ничего не делает (alert/confirm/window.open как fallback). Хук `useTelegramInit()` вызывает `ready()`/`expand()`, применяет `themeParams` к CSS-переменным и safe area (`--tg-safe-top/bottom`).

### Проверка initData на сервере (`POST /auth/telegram/webapp`)
```
secret_key = HMAC_SHA256(key="WebAppData", msg=bot_token)
data_check_string = все поля initData кроме hash, отсортированные по ключу, "key=value" через "\n"
valid = hex(HMAC_SHA256(key=secret_key, msg=data_check_string)) == hash
```
Дополнительно: проверить `auth_date` (≤ 1 ч), брать пользователя из поля `user` (JSON). Никогда не доверять `initDataUnsafe` на клиенте.

### Оплата Telegram Stars (только внутри Mini App)
По правилам Telegram цифровые товары в Mini App продаются только за Stars (`XTR`), поэтому в `/tg` нет МИР/СБП.
1. Фронт: `createOrder({ tariffId, periodMonths, currency: "XTR", paymentMethod: "telegram_stars", renewSubscriptionId? })`.
2. Фронт: `createStarsInvoice(orderId)` → backend вызывает Bot API `createInvoiceLink`:
   ```json
   { "title": "TEA PLUS · 3 месяца", "description": "Подписка VPN TEA", "payload": "ord_789",
     "currency": "XTR", "prices": [{ "label": "TEA PLUS · 3 мес", "amount": 910 }], "provider_token": "" }
   ```
   и возвращает `{ "orderId": "ord_789", "invoiceLink": "https://t.me/$…", "amount": 910, "currency": "XTR", "isDemo": false }`.
3. Фронт: `telegram.openInvoice(invoiceLink)` → статус `paid | cancelled | failed`.
   - `cancelled` → «Оплата отменена», заказ сохраняется (повторная оплата тем же заказом);
   - `failed` → «Оплата не прошла» + «Повторить»;
   - `paid` → фронт опрашивает `getPaymentStatus(orderId)` до `success` и открывает «Ваша подписка готова!».
4. Бот (webhook): на `pre_checkout_query` проверить заказ (существует, сумма, не оплачен) и ответить `answerPreCheckoutQuery(ok=true)` в течение 10 с; на `message.successful_payment` (`currency: "XTR"`, `invoice_payload = orderId`, сохранить `telegram_payment_charge_id`) пометить заказ `paid`, создать/продлить подписку. Возвраты — `refundStarPayment`.

В демо (`StarsInvoice.isDemo = true` или вне Telegram) вместо `openInvoice` показывается имитация счёта с выбором исхода.

## 9. Оплата на сайте: МИР и СБП (эквайринг)

Точки интеграции:
1. `POST /orders` — создать заказ (сумма на сервере).
2. `POST /orders/{id}/pay { method }` — backend создаёт платёж у эквайера (карта МИР — платёжная страница/виджет банка; СБП — QR/ссылка НСПК) и возвращает `paymentUrl` (и для СБП — `qrPayload`). Фронт делает redirect (в `CheckoutPage.pay`: заменить вызов `payOrder` с `demoOutcome` на redirect по `paymentUrl`).
3. `return_url` эквайера → `https://<домен>/checkout/success?order=<id>`; страница опрашивает `getPaymentStatus` (состояние «Платёж обрабатывается» + «Проверить статус» уже есть).
4. Webhook эквайера → backend: проверить подпись, идемпотентно обновить `Order`/`Payment`, активировать подписку.
Сайт **никогда** не собирает данные карты — только перенаправление на страницу эквайера (PCI DSS на стороне банка). Чеки 54-ФЗ — через онлайн-кассу эквайера.

## 10. События и вебхуки (backend → пользователь)

| Событие | Источник | Действие |
|---|---|---|
| `payment.succeeded` / `payment.failed` | webhook эквайера, `successful_payment` бота | обновить заказ, активировать подписку, сообщение в боте |
| `subscription.expiring` | планировщик (за `renewalReminderDays` = 7, 3 и 1 день) | уведомление в боте/на email, если `notifications.expiry`; баннер на фронте строится из `expiresAt` |
| `subscription.expired` | планировщик | статус `expired`, уведомление со ссылкой на продление |
| `vip_server.status_changed` | инфраструктура | обновить `VipServer.status` |
| `support.reply` | оператор | статус тикета `answered`, уведомление |

Фронт получает актуальное состояние опросом (`useServiceQuery().refresh()`); при необходимости можно добавить SSE/WebSocket `GET /events`.

### Поддержка: VIP-чат и Telegram
- **Часы работы**: `SUPPORT_HOURS_RANGE = { start: 10, end: 22, timeZone: "Europe/Moscow" }` (`src/config/support.ts`); «сейчас» считается через `Intl.DateTimeFormat` в `Europe/Moscow` (`src/lib/supportHours.ts`). Вне часов фронт показывает мягкий баннер «Сейчас мы не на связи…», отправка остаётся доступной; backend при создании тикета вне часов должен отправлять автоответ с упоминанием нерабочего времени.
- **Оценка обращения**: для `resolved` — «Помогли ли мы?» (`rateTicket`), одна оценка на тикет; при 👎 — причины («Проблема не решена», «Долго отвечали», «Непонятный ответ», «Другое») и комментарий; «Открыть обращение заново» → `reopenTicket`.
- **Отзывы о статьях**: `submitArticleFeedback` (причины «Не нашёл ответ», «Устарело», «Сложно понять», «Не сработало»), статистика `GET /help/feedback/stats` для поиска слабых статей (в демо — `/help/stats`, noindex, ссылка только из «Настроек» в демо-режиме).
- Приветствие /start основного бота @vpn_TEA_bot (sendAnimation, текст, клавиатура, aiogram 3 и сырой JSON) и шаги после деплоя — в **[BOT_WELCOME.md](./BOT_WELCOME.md)**. Бренд-материалы (аватарки, анимации, логотип) — `public/brand/`, страница `/brand`.
- Полный сценарий бота поддержки (@vpn_tea_support_bot), формат deep link `?start=sup_<topic>_<tier>[_<ref>]`, статусы, оценка и интерфейс оператора — в **[SUPPORT_BOT.md](./SUPPORT_BOT.md)**. Темы и часы работы — `src/config/support.ts`, база знаний — `src/content/help.ts` (страницы `/help`, `/help/:slug`, в Mini App `/tg/help`).
- Чат с поддержкой в кабинете (`/dashboard/support`, `/tg/support`, методы 21–24) доступен **только пользователям с активным VIP тарифом** (`category: "vip"`, `status: "active"|"expiring"`). Фронт проверяет это хелпером `hasActiveVip(subs)` (`src/lib/vip.ts`) и показывает TEA PLUS-пользователям карточку «Поддержка в Telegram» с апсейлом VIP. **Backend обязан проверять право сам** и возвращать `403 { "code": "VIP_ONLY" }` — проверка на фронте лишь для UI.
- Поддержка TEA PLUS-пользователей — через Telegram-бота поддержки `https://t.me/vpn_tea_support_bot` (`CONTACTS.supportTelegram`). Email поддержки нет (email используется только для входа по коду).
- В демо-режиме в разделе поддержки есть переключатель «Просмотр как: TEA PLUS / VIP» (`localStorage["vpnbrand:support-preview"]`) — только для предпросмотра, в продакшене не влияет на доступ.

### Автопродление
- Фронт: переключатель «Автопродление» (карточка подписки, Mini App, «Настройки») вызывает `setAutoRenew(subscriptionId, enabled)` → `PUT /subscriptions/{id}/auto-renew` `{ "enabled": true }` → обновлённый `Subscription` `{ …, "autoRenew": true }`. Для `expired`/`pending` — `409 { "code": "AUTO_RENEW_NOT_ALLOWED" }`.
- Списание выполняет backend по расписанию (например, за 1 день до `expiresAt`) сохранённым способом оплаты (рекуррентный платёж МИР / СБП-подписка); в Mini App автосписание Stars не поддерживается — отправляйте напоминание со ссылкой на оплату.
- События:
```json
{ "event": "subscription.auto_renew.succeeded", "subscriptionId": "sub_123", "orderId": "ord_901", "amount": 450, "currency": "RUB",
  "paymentMethod": "card_mir", "newExpiresAt": "2026-11-29T00:00:00Z", "chargedAt": "2026-10-28T09:00:00Z" }
{ "event": "subscription.auto_renew.failed", "subscriptionId": "sub_123", "orderId": "ord_901", "amount": 450, "currency": "RUB",
  "reason": "insufficient_funds", "retryAt": "2026-10-28T18:00:00Z", "attempt": 1, "autoRenew": true }
```
  При `succeeded` — уведомить пользователя и обновить `expiresAt`; при `failed` — уведомить, повторить попытку, после последней неудачи выставить `autoRenew: false` (баннер о продлении снова появится на фронте).

### Напоминание о продлении (баннер в кабинете и Mini App)
Баннер рассчитывается на фронте (`src/lib/renewal.ts`) из данных `GET /subscriptions` — отдельного эндпоинта не нужно. Backend должен отдавать для каждой подписки:
- `expiresAt` (ISO 8601, UTC) — обязательно; по нему считаются оставшиеся дни (порог `renewalReminderDays` в `src/config/app.ts`, по умолчанию 7);
- `status` — `expiring` за N дней до окончания, `expired` после (красный вариант «Подписка истекла» с кнопкой «Возобновить»);
- `autoRenew?: boolean` — опционально; при `true` напоминание о скором окончании не показывается.

Событие планировщика `subscription.expiring` (пример полезной нагрузки для бота/email):
```json
{ "event": "subscription.expiring", "userId": "usr_1", "subscriptionId": "sub_123", "tariffName": "TEA PLUS · 1 месяц",
  "expiresAt": "2026-10-29T00:00:00Z", "daysLeft": 3, "autoRenew": false,
  "renewUrl": "https://SITE/checkout?tariff=standard-1m&period=1&renew=sub_123",
  "miniAppUrl": "https://t.me/vpn_TEA_bot/<short_name>?startapp=renew_sub_123" }
```
Кнопка «Продлить» на сайте открывает `/checkout?tariff=…&period=<тот же срок>&renew=<id>`, в Mini App — `/tg/checkout?…&renew=<id>&start=1` (сразу открывается счёт Stars). Скрытие «×» хранится локально (`localStorage`) до смены состояния подписки или следующего дня.

### Скидка на возвращение
Разовая скидка для **истёкшей** подписки при нажатии «Возобновить». Параметры — `resumeDiscount` в `src/config/pricing.ts` (`percent: 10`, `label: «Скидка на возвращение»`, `oncePerSubscription: true`).
- Фронт спрашивает `GET /subscriptions/{id}/resume-offer`. Если предложение есть, чек-аут (сайт и Mini App Stars) показывает зачёркнутую цену, новую цену и бейдж «−10% · Скидка на возвращение». Рубли округляются до целых, звёзды — до целых ⭐.
- Подсказка «Вернитесь со скидкой 10%» есть на карточке истёкшей подписки, под красным индикатором статуса и в красном варианте баннера напоминания. Для `active`/`expiring` продлений скидки нет.
- `POST /orders { tariffId, periodMonths, renewSubscriptionId, offerId, currency? }`. **Backend обязан сам проверить право на скидку** (подписка принадлежит пользователю, она `expired`, скидка не использована) и **сам пересчитать сумму**. Цены на фронте — только для отображения.
- После успешной оплаты (`paid` / `successful_payment`) backend помечает предложение использованным. Повторно `getResumeOffer` возвращает `null`, а `createOrder` с тем же `offerId` — `409 OFFER_NOT_AVAILABLE`.
- Ответ `Order` содержит `offerId`, `discountPercent`, `originalAmount`. Экран «Ваша подписка готова!» показывает, что скидка применена.

## 11. Безопасность

- Все цены, лимиты устройств, статусы и права проверяются только на сервере.
- Проверка `initData` / виджета Telegram / OTP — только на сервере. **Токен бота @vpn_TEA_bot хранится только на backend** (переменная окружения сервера, например `TELEGRAM_BOT_TOKEN`); его нет и не должно быть во фронтенд-коде, `.env` фронтенда и этой документации. Ключи эквайера — тоже только на сервере.
- Ссылка подписки — секрет пользователя: длинный случайный токен, возможность перевыпуска, rate limit на `GET /sub/...`.
- Webhook-и: проверка подписи, идемпотентность по `payment_id` / `telegram_payment_charge_id`.
- CORS только для домена сайта; `SameSite=Lax`/`Strict` для cookie; CSRF-защита для cookie-сессий.
- Логи без персональных данных и ссылок подписок; соответствие 152-ФЗ (см. `/legal/privacy`).
- Маркетинговые тексты не обещают работу при любых ограничениях сети — сохраняйте это правило.

## 12. Маршруты фронтенда

Публичные: `/`, `/tariffs`, `/vip`, `/connect[/:device[/:app]]`, `/legal/terms|privacy|refund`.
Закрытые от индексации: `/login`, `/checkout`, `/checkout/success`, `/dashboard/*`, `/tg/*` (Mini App: `/tg`, `/tg/buy`, `/tg/checkout`, `/tg/ready`, `/tg/subscriptions[/:id]`, `/tg/servers`, `/tg/history`, `/tg/support[/:id]`, `/tg/profile`).

## 13. Смена домена — 1 команда

Единый источник домена — `SITE_URL` в `src/config/brand.ts`: значение `REACT_APP_SITE_URL`, иначе текущий preview-адрес (`fallbackSiteUrl` в `src/config/site.config.json`). От него строятся:
- `canonical`, `og:url`, `og:image`, `twitter:image` (`src/components/common/Seo.tsx`, абсолютные URL);
- `MINI_APP_WEB_URL = SITE_URL + "/tg"` и ссылки из Mini App на сайт (`/dashboard`, статьи базы знаний);
- `public/sitemap.xml` и `public/robots.txt` (строка `Sitemap:`). Их генерирует `frontend/scripts/gen-seo.js` при `yarn start` / `yarn build` (`prestart` / `prebuild`). Список страниц и запреты — в `site.config.json`.

Смена домена:
```bash
python3 /app/scripts/switch_domain.py https://vpn-tea.ru            # .env + sitemap/robots + PDF
TG_BOT_TOKEN=... python3 /app/scripts/switch_domain.py https://vpn-tea.ru --bot   # + кнопка меню бота
```
Скрипт:
- (a) записывает `REACT_APP_SITE_URL` в `frontend/.env`;
- (b) пересобирает sitemap и robots;
- (c) с флагом `--bot` вызывает `setChatMenuButton` (`web_app` → `<domain>/tg`), показывает результат `getChatMenuButton` и печатает адреса кнопок приветствия из `BOT_WELCOME.md` для обновления. Токен берётся только из окружения;
- (d) пересобирает PDF-документацию.

После смены перезапустите или пересоберите фронтенд. Отдельно: домен для Login Widget в @BotFather → Bot Settings → Domain.
