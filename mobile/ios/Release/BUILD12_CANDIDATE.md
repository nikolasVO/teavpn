# TeaVPN 0.5.0 (12): загруженный кандидат

Последнее указание18.12: повторную установку и ручной smoke текущей12 на
физическом iPhone владелец просит не делать, опираясь на прежние проверки.
Этот повтор больше не является обязательным owner action. Отдельный физический
PASS12 не заявляется; receipts11 сохраняют свой номер/дату. Остальные активные
условия (исправление None, operator/privacy/native, Review) не отменены.

Последнее уточнение владельца18.12: **этапы3–5 не отложены, все этапы активны**.
Предыдущее понимание об отсрочке отменено. Декларация, operator/privacy/native и отправка выполняются по
[единой текущей инструкции](APP_STORE_PUBLISH_GUIDE_RU.md); завершение этих
действий пока не подтверждено. Страны первого выпуска: исключены FRA/CHN.

Последнее решение владельца18.12: первый выпуск без Франции (FRA) и
материкового Китая (CHN). Сохранение исключения FRA в ASC ещё не подтверждено.
Владелец сам отправит текст Support; исправление декларации, QA/privacy/legal
и Review активны и не подтверждены как завершённые. None пока не исправлен.

Последнее сообщение владельца18.12: **12 уже прикреплён к версии0.5.0**.
Это owner report, без нового live ASC readback. Новая отправка Review не
подтверждена. Наличие криптографических документов владелец обозначил
«Нет или неизвестно». Исправление None и прочие открытые условия ниже остаются.
[Актуальная таблица полей](ENCRYPTION_FORM.md),
[текущие действия](APP_STORE_PUBLISH_GUIDE_RU.md).

18.12, последующее уточнение владельца: в анкете шифрования сохранён
вариант **None of the algorithms mentioned above**. Он не соответствует
встроенной сторонней криптографии сборки12; исправление декларации ещё не
выполнено. Ready to Test не закрывает этот вопрос. Apple документирует
[изменение encryption setting существующей сборки](https://developer.apple.com/documentation/appstoreconnectapi/patch-v1-builds-_id_);
это не подтверждает наличие кнопки редактирования в текущем UI или exemption.
Для просмотра документации: Distribution → General → App Information →
App Encryption Documentation. Точный выбор standard-only/both для ГОСТ остаётся
неподтверждённым; [запрос поддержке](EXPORT_COMPLIANCE_SUPPORT_REQUEST_EN.md)
дополнен просьбой исправить сохранённый None для12. Запрос не отправлен.

18.12: владелец сообщил, что после снятия Enable automatic distribution
назначение стало доступно. Новый скриншот группы TeaVPN QA12 показывает
0.5.0(12), Ready to Test, 1 Build, 0 Testers. Привязка к внутренней группе
подтверждена; физическая установка/QA12 и повторная отправка Review не подтверждены.
Выбранный владельцем ответ анкеты шифрования на снимке не виден и не проверен.

17 декабря 2026 года. **Archive/export и локальная проверка подписей завершены.
Владелец загрузил сборку: его скриншоты Organizer/TestFlight показывают
0.5.0 (12), Uploaded with warnings / Complete. В заявке App Review на скриншоте
ещё прикреплена 0.5.0 (9). TestFlight QA нового IPA не проводился.
Это не подтверждение готовности к App Review/публикации.**

## Точный файл

- Version: `0.5.0`, Build: `12`, приложение `app.teavpn.ios`, extension
  `app.teavpn.ios.PacketTunnel`, Team `GYKLS69DQ3`.
- Clean application source: `3e1df9050c7c586c2325965f1d7f1f62d4683018`.
  Последующие commits документации не входят в бинарь;174 pinned source/resource
  hashes сопоставлены с текущими файлами после archive/export.
- Archive: `mobile/ios/build/app-store/20261217-195817/TeaVPN.xcarchive`.
- Distribution IPA: `mobile/ios/build/app-store/20261217-195817/export/TeaVPN.ipa`.
- IPA SHA-256: `34ea67383b387d0dfb9e9d8d214fc29ec4e1477014d077eb514c2fb5d7b21b79`.
- Размер:21 443 911 bytes. SDK `iphoneos26.2`, Xcode `2630`, deployment target17.0.
- Disclosure `2026-12-17.1`, без конкурсной панели/моделей и маркетинговых фраз
  о покупке. Доступ сайта загружается после входа в тот же аккаунт TeaVPN;
  StoreKit/checkout не добавлены, тарифы и пользовательские права не менялись.

## Что проверено

Archive и экспортированный IPA: четыре app/extension signatures/profiles/
entitlements PASS, версии0.5.0(12) совпадают, Team правильный, Packet Tunnel
entitlement присутствует. Archive development-signed; IPA App Store distribution,
`get-task-allow=false`, без ad-hoc device list. CRC ZIP PASS. В Release app/
extension отсутствуют проверенные developer QA launch markers; в app есть
новая версия disclosure. Privacy manifests сохраняют14/6 data types, no tracking.
Native locks/hash checks пройдены, native SDK/crypto не заменялись.

`ITSAppUsesNonExemptEncryption` отсутствует в обоих Info.plist. Это **не ответ
«шифрования нет» или «экспорт освобождён»**: для нового upload нужно корректно
пройти Export Compliance; точная классификация всё ещё требует подтверждения.

Private receipts: `artifacts/build12-20261217/source-receipt.json`,
`candidate-verification.json`, `archive-driver.log`; archive/export logs рядом
с архивом. Профили/ключи/UDID и raw logs в Git не публикуются.

## Что показал владелец

Первый скриншот TestFlight17.12: uploaded0.5.0 builds12,9,8,7; у12 status Complete
с предупреждением90725. В таблице12 пока без группы тестирования; у9/8/7 есть
TeaVPN Internal. Скриншот App Review показывает Unresolved Issues, Ready for
Review и прикреплённый9. Это доказательства из снимков владельца, не live API
readback. Сохранённые локально10/11 не показаны как uploads. Владелец также сообщил, что
настройки ASC изменены; независимого чтения этих значений здесь нет.

Для build9 владелец скопировал, а для12 показал предупреждение90725: SDK26.2 и требование SDK27
с апреля2027. По приведённому тексту это будущий срок. На странице текущих
[SDK minimum requirements Apple](https://developer.apple.com/support/upcoming-requirements/)
при проверке указаны Xcode26/iOS26 с28.04.2026; этот конкретный warning не
требует переустановки toolchain для декабрьской загрузки. Он не подтверждает
отсутствие других ошибок или соответствие всем правилам Review.

## Следующие действия

1. Повторный upload12 не требуется: обработка Complete уже показана владельцем.
   Для тестирования: TestFlight → TeaVPN Internal → Add Builds / плюс у Builds →
   выбрать0.5.0(12) → Next → заполнить What to Test → Add.
2. Если интерфейс запросит Export Compliance, отвечать по проверенной
   криптографии; ответы build9 не считать подтверждением нового файла.
   На позднейшем скриншоте карточки12 уже открыта анкета App Encryption
   Documentation; Groups(0), плюс присутствует. Классификация ГОСТ ещё открыта;
   [готовый запрос для уточнения](EXPORT_COMPLIANCE_SUPPORT_REQUEST_EN.md).
   После необходимых ответов/документов повторная установка12 на iPhone
   не является обязательной: владелец просит опираться на прежние проверки.
3. Зафиксировать фактическую область тестов: прежний physical Build11,
   отдельные source/simulator/signature receipts. Новый physical PASS12 не
   заявляется. Повторный ручной functional smoke12 исключён из обязательных
   owner actions; при новом shipping изменении оценивать необходимую регрессию.
4. **На VPS под владельцем:** в существующей версии0.5.0 заменить прикреплённый
   build9 на12 и нажать Save. Новую версию0.5.1/новую карточку не создавать.
5. Проверить Review Notes/EN response под12, реальные policy/данные/получателей
   и условия ниже. Для текущей заявки с Unresolved Issues после исправлений —
   Add for Review, если предложено, затем Resubmit to App Review.
   Upload и статус Complete сами по себе не отправляют приложение на Review.

[Upload Apple](https://developer.apple.com/help/app-store-connect/manage-builds/upload-builds/),
[выбор билда](https://developer.apple.com/help/app-store-connect/manage-builds/choose-a-build-to-submit/),
[отправка Review](https://developer.apple.com/help/app-store-connect/manage-submissions-to-app-review/submit-an-app).

## Данные входа ревьюера

17.12 в23:32МСК старые сохранённые в закрытых полях ASC данные успешно
проверены через публичный HTTPS API с обычной проверкой TLS: login200,
account200, active,6 доступных серверов,1 профиль, доступ до08.06.2027.
Созданная QA-сессия отозвана200; пароль/права/лимиты не менялись.
Это серверная проверка, не TestFlight UI QA и не чтение текущих полей ASC.
Если владелец не менял эти поля, прежнюю пару можно оставить. Пароль не вставлять
в Notes, переписку или Git. Private receipt:
`artifacts/build12-20261217/review-account-20261217-curl.json`.

До финального Review остаются FileTimestamp purpose/reason, export assessment,
издатель/оператор/поставщики/retention/policy и применимое основание модели3.1.
Сообщение о сохранённых галочках не является новым SDK-аудитом или подтверждением
договорных фактов. [Полная инструкция](APP_STORE_PUBLISH_GUIDE_RU.md),
[проверка Apple settings](APPLE_DEVELOPER_SETTINGS_RU.md).
