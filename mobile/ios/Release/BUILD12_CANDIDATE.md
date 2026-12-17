# TeaVPN 0.5.0 (12): подписанный локальный кандидат

17 декабря 2026 года. **Archive/export и локальная проверка подписей завершены.
В App Store Connect этой работой файл не загружался, TestFlight QA нового IPA
не проводился. Это не подтверждение готовности к App Review/публикации.**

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

Скриншот TestFlight: uploaded0.5.0 builds9,8,7; status Complete с предупреждением.
Сохранённые локально10/11 не показаны как uploads. Владелец также сообщил, что
настройки ASC изменены; независимого чтения этих значений здесь нет.

Для build9 владелец скопировал предупреждение90725: SDK26.2 и требование SDK27
с апреля2027. По приведённому тексту это будущий срок. На странице текущих
[SDK minimum requirements Apple](https://developer.apple.com/support/upcoming-requirements/)
при проверке указаны Xcode26/iOS26 с28.04.2026; этот конкретный warning не
требует переустановки toolchain для декабрьской загрузки. Он не подтверждает
отсутствие других ошибок или соответствие всем правилам Review.

## Следующие действия

1. **На Mac под своим приглашённым Apple Account:** открыть указанный
   `.xcarchive` в Xcode → Organizer → выбрать TeaVPN0.5.0(12) → Validate App.
   Затем Distribute App → App Store Connect → Upload. Если предлагается
   автоматически менять version/build, сохранить0.5.0/12. Либо загрузить уже
   экспортированный IPA через Apple Transporter.
2. Дождаться обработки. Для нового build отдельно ответить на Export Compliance
   по проверенной криптографии; ответы build9 не считать автоматическим
   подтверждением нового файла. Добавить12 в существующую внутреннюю группу
   TeaVPN и установить через TestFlight.
3. Пройти проверки входа/подписки существующего аккаунта, бесплатного VPN,
   согласия17.1, отмены/подтверждения удаления и сохранения результата,
   Wi-Fi/LTE/переподключения/IPv6. Старые device receipts Build11 не являются
   проверкой этого IPA12.
4. **На VPS под владельцем:** в существующей версии0.5.0 заменить прикреплённый
   build9 на12 и нажать Save. Новую версию0.5.1/новую карточку не создавать.
5. Проверить Review Notes/EN response под12, реальные policy/данные/получателей
   и условия ниже. После закрытия условий — Add for Review → Submit for Review.
   Upload и статус Complete сами по себе не отправляют приложение на Review.

[Upload Apple](https://developer.apple.com/help/app-store-connect/manage-builds/upload-builds/),
[выбор билда](https://developer.apple.com/help/app-store-connect/manage-builds/choose-a-build-to-submit/),
[отправка Review](https://developer.apple.com/help/app-store-connect/manage-submissions-to-app-review/submit-an-app).

До финального Review остаются FileTimestamp purpose/reason, export assessment,
издатель/оператор/поставщики/retention/policy и применимое основание модели3.1.
Сообщение о сохранённых галочках не является новым SDK-аудитом или подтверждением
договорных фактов. [Полная инструкция](APP_STORE_PUBLISH_GUIDE_RU.md),
[проверка Apple settings](APPLE_DEVELOPER_SETTINGS_RU.md).
