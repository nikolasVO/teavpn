# App Encryption Documentation — ответы по полям

TeaVPN 0.5.0/build 11, обновлено 16.12.2026. **Черновик для заполнения, не отправлен.**
Exact signed artifact: [BUILD_ARTIFACTS](../../../docs/investor/BUILD_ARTIFACTS.json).
Новая export declaration не отправлялась; последнее чтение ASC15.12 относится к Build9,
availability/price недоступны роли Developer;
формулировки/ветвление могут отличаться. Ниже покрыты encryption questions,
официальные declaration attributes и поля документов; отсутствующие данные
не заменяются догадками. Inventory: [ENCRYPTION_REVIEW](ENCRYPTION_REVIEW.md).

| Поле / смысл вопроса | Значение для TeaVPN | Статус |
| --- | --- | --- |
| App / version / platform | TeaVPN, app.teavpn.ios, 0.5.0 (11), iOS/iPadOS; ASC app ID 6845230672 | Bundle/signing проверены; последний ASC read15.12, новый upload не выполнялся |
| App description / appDescription | Английский блок ниже | Подготовлено по коду |
| Does your app use encryption? / usesEncryption | **YES / true** | Подтверждено VPN/TLS |
| Encryption limited to Apple operating system? | **NO** | libXray/Go и OpenSSL/GOST встроены в app/extension |
| Standard encryption outside Apple OS / containsThirdPartyCryptography | **YES / true** | Go TLS/uTLS и OpenSSL; AES/ChaCha/TLS; наличие системного TLS не меняет ответ |
| Proprietary or non-standard algorithms / containsProprietaryCryptography | **Не фиксировать до классификации GOST TLS profile/patches** | Опубликованный GOST не автоматически proprietary, а informational RFC не подтверждает принятия всей реализации international standard bodies. Передать специалисту и Apple техническое досье |
| Which type of encryption: proprietary / standard / both / none | Standard outside Apple OS — подтверждено. Вопрос о proprietary/both открыт | **Не выбирать none**. Если интерфейс требует единственный вариант, не завершать декларацию до ответа по GOST |
| Is your app exempt? / exempt | **Не подтверждено**; не отвечать YES для обхода документов | VPN не сводится к authentication/HTTPS. Нужен вывод по реальной поставке и применимому исключению |
| Encryption for authentication/digital signature only? | **NO**, если вопрос именно об исключительном назначении | Шифруется произвольный пользовательский VPN traffic |
| Encryption for banking/medical only? | **NO** | Приложение общего назначения |
| Purpose of encryption | Protect VPN traffic and authenticate endpoints; HTTPS API/login; secure local credentials | Подтверждено; подробности ниже |
| Available on the French App Store? / availableOnFrenchStore | **NO только при подтверждённом выборе исключительно России** | RUS — план из ТЗ, текущая availability в Connect не проверена. Если включена Франция, ответ YES и проверить French declaration; не снимать страну автоматически |
| Distribution countries | Russia — proposed; не утверждённый правовой допуск | Решение владельца после legal review, не перечень расположения серверов |
| US classification / ECCN / CCATS number, если запрошены | Не получены | Не вводить 5D002/5D992/CCATS «по аналогии» |
| French declaration number / ANSSI receipt, если запрошены | Не получены; необходимость зависит от Франции и классификации | Не выдумывать номер и не загружать техническую записку вместо принятого документа |
| Choose File / documentName / documentType | Подлинный документ после определения обязанности, в принимаемом Connect формате | Пока загрузка недопустима: документа нет |
| documentUrl / uploadedDate / declaration state / codeValue | Формирует Apple после загрузки/проверки | Не генерировать и не копировать значения из примеров API |
| Compliance contact | Madina Zhetibayeva; admin@teavpn.cc; +77474208854 | Контакт подтверждён владельцем; полномочия заявителя по AVISEN не подтверждены |
| Exporter / developer legal name, address, authority | Требуется подтверждённый заявитель | Skill Genius — оператор; случайные данные купленного Apple membership не подтверждают publisher. Не подменять названия |
| ITSAppUsesNonExemptEncryption | Сейчас отсутствует в обоих plist/IPA; **не устанавливать NO без основания** | При подтверждённом non-exempt — YES и нужные документы; при подтверждённом exemption — NO с записанным основанием |
| ITSEncryptionExportComplianceCode | Не задавать до получения кода именно этой декларации от Apple | Чужой/примерный код недопустим |

## App description — готовый английский текст

```text
TeaVPN is a VPN client for iPhone and iPad with optional management of compatible routers. Encryption protects user network traffic and authenticates VPN endpoints. The Network Extension embeds libXray v26.10.31 (Go 1.27.3) for VLESS over TLS/REALITY, with TCP or WebSocket transport and optional XTLS Vision. It also embeds TeaGOST, using patched OpenSSL 3.5.10 and a built-in GOST provider. The GOST bridge uses TLS 1.3, TLS_GOSTR341112_256_WITH_KUZNYECHIK_MGM_L, GC256A and gostr34102012_256a. System TLS is additionally used for API requests and account authentication. These are embedded third-party cryptographic implementations; the app is not limited to encryption supplied by the Apple operating system. We request confirmation of the appropriate classification and documentation for the supplied GOST TLS implementation. See the attached technical inventory and exact binary/source hashes.
```

Это текст **для анкеты шифрования/обращения**, не рекламное Description.
Не писать «attached», пока inventory действительно не приложен.

## Документы и вопросы специалисту

Сейчас имеются: hashes IPA/native libraries, pinned source commits/patch hash,
compiler/build receipts, cipher/transport inventory и [native audit](NATIVE_PRIVACY_AUDIT.md).
Это техническое досье, **не разрешение на экспорт** и не CCATS.

Получить заключение специалиста по применимым экспортным режимам для оператора,
издателя, разработки и Apple distribution: классификация поставляемого VPN,
GOST TLS/патчей и неиспользуемой встроенной crypto; применимость mass-market/
публичного исходного кода/других исключений; нужны ли BIS classification,
CCATS, registration/self-classification reporting или лицензия. Указать территории
и ограничения отдельно; не считать free/complimentary доступ освобождением.
Финальную обязанность по этим документам данный технический аудит не устанавливает.

По опубликованной таблице Apple для **standard outside Apple OS** документ
French encryption declaration требуется при распространении во Франции;
для **proprietary/non-standard** Apple указывает CCATS и French declaration
при Франции. Это требования загрузки в Connect, не полная юридическая проверка
экспортных обязанностей. До решения по GOST нельзя уверенно выбрать одну ветвь.
[Таблица Apple](https://developer.apple.com/help/app-store-connect/reference/app-information/export-compliance-documentation-for-encryption/).

Если Франция планируется, получить у специалиста решение о применимой ANSSI
процедуре/исключении и подлинное подтверждение, которое потребует Apple.
По membership получить реальную регистрационную выписку, полномочия Account
Holder/представителя и корректные сведения издателя; переписку с Apple владелец
ведёт правдиво. Нельзя подписывать декларацию от неподтверждённой организации.

Apple может потребовать дополнительные сведения по конкретному случаю.
Текущая инструкция: [Determine and upload](https://developer.apple.com/help/app-store-connect/manage-app-information/determine-and-upload-app-encryption-documentation/),
[официальные declaration fields](https://developer.apple.com/documentation/appstoreconnectapi/get-v1-appencryptiondeclarations).
Ничего не отправлялось в Apple, экспортные органы или иные организации.
