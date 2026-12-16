> 17.12: передача инвестору отменена владельцем. Эта папка хранит прежние материалы Build 11. Текущая задача — [публикация в App Store без конкурсов, все страны кроме материкового Китая](../../mobile/ios/Release/APP_STORE_PUBLISH_GUIDE_RU.md). Новый source не входит в прежний IPA.

# TeaVPN: код и iOS-кандидат 0.5.0 (11)

Передача от 16 декабря 2026 года, только App Store.

- Код в [main](https://github.com/nikolasVO/teavpn/tree/main).
- [Скачать подписанный IPA, XCArchive, скриншоты и checksums](https://github.com/nikolasVO/teavpn/releases/tag/ios-0.5.0-build11-review-candidate).
- [Что именно уточнить об AVISEN и Skill Genius](AVISEN_OPERATOR_INFORMATION_REQUEST.md).
- [Какие подтверждения нужны по hosting/backup](HOSTING_CONFIRMATION_REQUEST.md).
- [Исправления и оставшиеся действия](APP_STORE_WORKLIST.md).
- [Что проверить о платном доступе без IAP](PURCHASE_MODEL_REVIEW.md).
- [Как открыть/проверить сборку](BUILD_AND_REVIEW.md),
  [artifact manifest](BUILD_ARTIFACTS.json), [проверки](VERIFICATION_20261215.md).
- [Ответ Apple EN](../../mobile/ios/Release/APP_REVIEW_VPN_RESPONSE_EN.md),
  [RU](../../mobile/ios/Release/APP_REVIEW_VPN_RESPONSE_RU.md),
  [Notes](../../mobile/ios/Release/APP_REVIEW_NOTES_FINAL.md),
  [полный текущий статус](../../mobile/ios/Release/FINAL_RELEASE_STATUS.md).

Build 11 подписан, collectors удалены из действующих API и всех десяти VPN node
helpers; live smoke/delete/reviewer checks PASS. Старый согласованный purge
50 161 Mongo records завершён. Бэкапы/старые файлы в него не входили.
173 Swift и 228 selected backend tests PASS; подробные пересечения suites,
iPad Store Preview23/8 expected skips/0fail PASS с shipping Swift -O;
прежние failures раскрыты в verification. Последний завершённый CI: Release
verification, Store iPhone и backend220 после retry PASS; в двух UI jobs были
ошибки. Исправленные сценарии прошли локально по3 повтора.
[Полный повтор CI49911920668](https://github.com/nikolasVO/teavpn/actions/runs/49911920668)
запущен; его итог при упаковке ещё не подтверждён.
Свежие Build11 device checks: guest KG2 4/4 HTTPS, registered GB2/2/exit и
manual guest cancel/delete+relaunch PASS; отдельное QA-хранилище, без личного
аккаунта. Это development install; TestFlight и оставшиеся network/auth QA не
засчитаны. Старые device files исключены из новой evidence.

**Кандидат пока не готов к App Store:** publisher/operator authority,
provider contracts/страны/retention/остаточные copies, FileTimestamp/export,
модель платного web-доступа/3.1, ASC price/territory access, оставшийся QA
и неподтверждённый итог полного повторного CI раскрыты в worklist.
Policy подготовлена/согласована по содержанию, не опубликована; Apple reply,
upload/resubmit/public App Store release не выполнялись. Условия нельзя закрыть одной
сменой слов в disclosure или неподтверждённым договором.

Репозиторий при повторной проверке public; видимость нами не менялась. Секреты,
приватные ключи, browser sessions, production dumps и raw receipts исключены.
Source tag содержит документы/tooling после exact binary source; точный clean
checkpoint IPA — `89f64193a8e7f34fe5a4eebaf4ff63cba6ddb2a7`.
App Store IPA не устанавливается открытием файла на произвольном iPhone:
нужен разрешённый TestFlight либо development/ad hoc signing для устройства.

Внешний patch изучен в отдельной копии и переработан, а затем проверенные
source/privacy изменения перенесены в main/production. [Исходная оценка](EXTERNAL_REVIEW_20261216.md)
остаётся исторической; [актуальный результат](../../mobile/ios/Release/BUILD11_FIXES_EVIDENCE.md).

## Текст для пересылки инвестору

> Код лежит в main, подписанная сборка 11 и архив — в Releases по ссылке выше.
> Начни с docs/investor/README.md. В AVISEN_OPERATOR_INFORMATION_REQUEST.md
> подробно расписано, какие сведения нужны об издателе AVISEN и операторе
> Skill Genius: точные юрлица, Apple team и основание публикации, стороны
> пользовательского договора и обработки данных. В worklist отмечены сделанные
> исправления, доказательства и оставшиеся вопросы. Договорные отношения не
> предполагаются без документов. Google Console в этой задаче не используется.
