# Будущий IAP — план, без реализации

Первый релиз 0.5.0 не содержит StoreKit/purchase flow. Product ID, цены Apple
и продукты Connect не создавались. Цены сайта остаются 450 ₽/30 дней,
1 200 ₽/90 дней; Apple pricing потребует отдельного решения владельца.

1. StoreKit 2: одна subscription group, продукты на 1 и 3 месяца после
   согласования. Доступные предложения получать из StoreKit; валюту, цену,
   renewal/trial terms показывать из данных Apple. Нужны экран условий,
   восстановление покупок и системное управление подписками.
2. Перед покупкой привязать единый customer account к серверному UUID
   `appAccountToken`. Он не содержит email/Telegram ID. Хранить неизменное
   соответствие; transaction ID не разрешает присвоить чужую покупку.
3. Transaction listener, purchase и restore отправляют подписанный JWS серверу.
   Проверять сертификат/подпись, chain trust, bundle ID, environment, product,
   appAccountToken, transaction/originalTransactionId, сроки и revocation.
   Использовать официальный App Store Server Library и допустимые Apple trust
   roots, не доверять JSON клиента или статусу `success` на устройстве.
4. App Store Server API сверяет текущий статус. Notifications V2 принимать
   через проверенный signedPayload; отдельно проверять вложенные transaction
   и renewal JWS. Идемпотентность по notificationUUID/transactionId,
   out-of-order обработка по фактическим датам, безопасный retry/dead-letter.
5. Разделить immutable acquisition ledger и итоговое entitlement. Источники:
   website purchase, approved manual grant, Apple transaction, Brew time и
   router purchase. У каждого scope (`mobile`/`router`), период, статус,
   quota, provenance. Router bundle не создаёт mobile entitlement.
6. Вычислять право на сервере: billing retry, grace period по настройкам,
   expiry, refund/revoke и upgrade/downgrade. Отмена renewal сохраняет доступ
   до конца оплаченного срока; refund/revocation пересчитывает только свой
   источник. Нельзя обнулять независимый оплаченный доступ другого источника.
   Для Apple использовать даты подписанной транзакции и renewal period,
   не переносить расчёт web-тарифа `30 × months` на календарные месяцы Apple.
7. Account API выдаёт единую картину прав и происхождение, без смешивания
   квот/сроков. VPN lease и все форматы экспорта используют одну проверку;
   короткие signed/scoped permissions отзываются и после refund.
8. Restore через AppStore.sync по инициативе пользователя и listener; при
   смене аккаунта не переносить право молча. Обработать ошибку account binding
   и поддержку восстановления. Удаление TeaVPN account не отменяет Apple
   subscription автоматически — показать системный management и объяснение.
9. Sandbox/TestFlight: purchase pending/Ask to Buy, cancel, interrupted,
   повторные/задержанные notifications, renewal, grace/retry, refund/revoke,
   restore на другом устройстве, семейный доступ если разрешён, смена аккаунта,
   сочетание с web grant и router-only bundle. Затем reconciliation job.

Источник архитектуры:
[StoreKit](https://developer.apple.com/documentation/storekit),
[App Store Server API](https://developer.apple.com/documentation/appstoreserverapi),
[Notifications V2](https://developer.apple.com/documentation/appstoreservernotifications).
Перед реализацией повторно проверить текущие SDK/API и storefront rules.
Не считать этот план разрешением Apple на текущую модель без IAP: применимость
3.1.3(b)/(f) к TeaVPN требует отдельного подтверждения App Review.
