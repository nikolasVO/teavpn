# TeaVPN для инвестора: App Store 0.5.0 (10)

Актуальная передача от 16 декабря 2026 года. Работа относится только к App Store;
доступ к Google-консолям в эту передачу не входит.

## Что передаётся

- Код: ветка `main` канонического репозитория
  [nikolasVO/teavpn](https://github.com/nikolasVO/teavpn).
- Подписанная iOS-сборка, XCArchive, скриншоты и checksums:
  [GitHub prerelease ios-0.5.0-build10-review-candidate](https://github.com/nikolasVO/teavpn/releases/tag/ios-0.5.0-build10-review-candidate).
  Это передача кандидата через GitHub Release, не публикация в App Store.
- [Подробно: что требуется от издателя и оператора](AVISEN_OPERATOR_INFORMATION_REQUEST.md).
- [Статус исправлений и следующие действия](APP_STORE_WORKLIST.md).
- [Результаты CI и физического iPhone](VERIFICATION_20261215.md).
- [Проверка внешнего apple-review-fixes](EXTERNAL_REVIEW_20261216.md): patch проверен
  в отдельной копии; изменения и тексты не перенесены в production/main.
- [Как открыть код и проверить сборку](BUILD_AND_REVIEW.md).

На повторной проверке 16.12 репозиторий имеет visibility public: код и Release
assets доступны без приглашения. Видимость в рамках этой работы не менялась.
Смена владельца Apple
Developer account или передача чужих паролей для чтения кода не требуется.

## Доработка Build 11

Проверенный внешний patch переработан: source retirement, безопасный deployment,
opt-in retention и UI fixes. [Текущая evidence](../../mobile/ios/Release/BUILD11_FIXES_EVIDENCE.md),
[условия отправки](../../mobile/ios/Release/BUILD11_SUBMISSION.md).
Подписанная сборка 10 ниже — предыдущий кандидат; новый archive/receipt
публикуется после фактической проверки. Готовность к App Store не объявляется.

## Коротко о состоянии

Build 10 подписан; последний загруженный в Apple build — 9, версия 0.5.0
отклонена с запросом дополнительной информации о VPN по 2.1. Подготовлены
[английский ответ](../../mobile/ios/Release/APP_REVIEW_VPN_RESPONSE_EN.md),
[русский перевод](../../mobile/ios/Release/APP_REVIEW_VPN_RESPONSE_RU.md),
[Notes](../../mobile/ios/Release/APP_REVIEW_NOTES_FINAL.md),
[App Privacy](../../mobile/ios/Release/APP_PRIVACY_FINAL.md) и политики
[RU](../../mobile/ios/Release/PRIVACY_POLICY_FINAL.md)/[EN](../../mobile/ios/Release/PRIVACY_POLICY_FINAL_EN.md).

Из live Mongo удалены разрешённые 50 161 исторические записи; все три реплики
проверены, четыре целевые коллекции пусты. Подписки, балансы и VPN-профили не
удалялись. Это не удаление всех файлов/backup и не основание объявлять no-logs.
Guest deletion и защита Release от developer launch flags добавлены в iOS.
Гостевой KG2/registered GB VPN на iPhone прошли реальные HTTPS/exit проверки.
Удаление QA-гостя подтверждено владельцем; после перезапуска новый гость
автоматически не создаётся. Подробные границы этих проверок — в verification.
Новый подписанный IPA включает system TLS/Mux transport для гостя.
Remote CI нового checkpoint не стартовал из-за GitHub Billing; последняя
зелёная проверка относится к предыдущему commit, локальные результаты раскрыты.

Для исправлений disclosure, guest deletion и guest TLS/Mux нужен новый Build 10;
Build 9 этих изменений не содержит. Критические оставшиеся вопросы раскрыты в worklist и
[подробном release status](../../mobile/ios/Release/FINAL_RELEASE_STATUS.md).
Статус «готово к публикации» не подтверждён. Передаваемый App Store IPA нельзя
установить на произвольный iPhone простым открытием файла: нужен TestFlight после
разрешённой загрузки/обработки либо отдельно разрешённая development/ad hoc
подпись для зарегистрированного устройства. Установка Build 10 через TestFlight
пока не подтверждена.

## Сообщение, которое владелец может переслать инвестору

> Собрал код, подписанную iOS-сборку и документы в одном репозитории.
> Код находится в main, сборка и архив — в разделе Releases по ссылке выше.
> Начни с docs/investor: там расписано, какие сведения нужны об AVISEN и
> операторе Skill Genius, что Apple действительно спросила и что ещё нужно
> подтвердить перед повторной отправкой. Технические исправления и проверенные
> результаты отмечены отдельно от незакрытых вопросов. Пароли, ключи подписи и
> production-данные в комплект не входят.
