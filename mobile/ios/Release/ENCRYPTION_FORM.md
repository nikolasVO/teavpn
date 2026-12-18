# App Encryption Documentation — ответы по полям

Последнее решение18.12: первый выпуск **без Франции и материкового Китая**.
Владелец18.12 подтвердил выполнение пункта2: страны сохранены без FRA/CHN.
Это owner report, независимого ASC readback нет. Вопрос availableOnFrenchStore
должен отражать NO. Классификация ГОСТ и исправление
None остаются открытыми. Повторную установку существующей12 на iPhone владелец
исключил из обязательных действий; остальные этапы активны.

## Почему нельзя выбрать категорию «с меньшим спросом»

Проверка первичных источников18.12 уточнила прежнее объяснение: **ни наличие
патча, ни статус Informational у RFC сами по себе не доказывают proprietary /
non-standard cryptography**. В определении Apple и §772.1 EAR учитывается также
публикация криптографических функций. ГОСТ TLS, используемый bridge, опубликован
в RFC9367: cipher suite, GC256A, signature scheme и TLSTREE описаны в документе.
Собственного неопубликованного шифра TeaVPN в просмотренных bridge/patch не
обнаружено. Это ограниченный анализ интеграции, не доказательство соответствия
всего бинарника RFC или окончательная экспортная классификация.

При этом RFC9367 прямо не является IETF Standards Track/endorsement. Формулировка
первого варианта показанной анкеты охватывает также алгоритмы, не принятые
международными standard bodies. Самостоятельно объявить GOST «IETF-approved»
или автоматически приравнять его к proprietary было бы неточно. Именно это
различие нужно разрешить в готовом запросе Apple. Не выбираем Both только из-за
слова GOST; не выбираем Standard-only только ради отсутствия запроса CCATS.

Уверенно исключены **None** и **только proprietary**: сторонняя стандартная
криптография в поставке точно есть. До разрешения указанной неоднозначности
standard-only/both остаются открытыми. Корректная галочка не переносит
ответственность за декларацию с издателя на Apple.

Источники: [определение Apple](https://developer.apple.com/help/app-store-connect/manage-app-information/overview-of-export-compliance/),
[§772.1 EAR, Non-standard cryptography](https://www.bis.gov/regulations/ear/772),
[RFC9367](https://www.rfc-editor.org/rfc/rfc9367.html).

TeaVPN **0.5.0 (12)**, обновлено **18.12.2026**. Подтверждённые технические
ответы и незакрытые поля перечислены отдельно. Декларация не исправлена; одобрение экспорта не установлено. Владелец сообщил
об отправке технического запроса по шифрованию; ответ и номер обращения пока
не предоставлены. Отправка запроса не является исправлением декларации.

Exact signed artifact: [BUILD12_CANDIDATE.md](BUILD12_CANDIDATE.md), source
`3e1df9050c7c586c2325965f1d7f1f62d4683018`, IPA SHA-256
`34ea67383b387d0dfb9e9d8d214fc29ec4e1477014d077eb514c2fb5d7b21b79`.
18.12 повторно сопоставлены IPA hash и174 pinned shipping source/resource hashes.
Владелец сообщил о выборе12 в версии0.5.0 и о сохранённом **None** в анкете
шифрования. None не соответствует встроенной криптографии. Последний показанный
статус TestFlight — Ready to Test; это не подтверждает правильность декларации.
Наличие ANSSI/CCATS/одобренной Apple декларации владелец обозначил
«Нет или неизвестно»; документы не предоставлены. Inventory:
[ENCRYPTION_REVIEW](ENCRYPTION_REVIEW.md).

| Поле / смысл вопроса | Значение для TeaVPN | Статус |
| --- | --- | --- |
| App / version / platform | TeaVPN, app.teavpn.ios, 0.5.0 (12), iOS/iPadOS; ASC app ID 6845230672 | Локальные подписи/IPA проверены; upload и Ready to Test показаны владельцем; привязка12 к версии сообщена владельцем, без live readback |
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
| Available on the French App Store? / availableOnFrenchStore | **NO**, после фактического исключения FRA в ASC | Владелец18.12 подтвердил сохранение стран без FRA/CHN; независимого readback нет |
| Distribution countries | Все текущие территории App Store, кроме China mainland (CHN) и France (FRA); HKG/MAC/TWN включены, auto-add future territories выключен | Решение и сохранение подтверждены владельцем18.12; независимого readback нет. Территории распространения не являются перечнем стран хранения данных или доказательством разрешения VPN |
| US classification / ECCN / CCATS number, если запрошены | Не получены | Не вводить 5D002/5D992/CCATS «по аналогии» |
| French declaration number / ANSSI receipt, если запрошены | Не получены; необходимость зависит от Франции и классификации | Не выдумывать номер и не загружать техническую записку вместо принятого документа |
| Choose File / documentName / documentType | Подлинный документ после определения обязанности, в принимаемом Connect формате | Пока загрузка недопустима: документа нет |
| documentUrl / uploadedDate / declaration state / codeValue | Формирует Apple после загрузки/проверки | Не генерировать и не копировать значения из примеров API |
| Compliance contact | Madina Zhetibayeva; admin@teavpn.cc; +77474208854 | Контакт подтверждён владельцем; полномочия заявителя по AVISEN не подтверждены |
| Exporter / developer legal name, address, authority | Требуется подтверждённый заявитель | В policy указан Skill Genius; Apple team отображает AVISEN. Их отношения и полномочия заявителя не подтверждены. Не подменять названия |
| ITSAppUsesNonExemptEncryption | Сейчас отсутствует в обоих plist/IPA; **не устанавливать NO без основания** | При подтверждённом non-exempt — YES и нужные документы; при подтверждённом exemption — NO с записанным основанием |
| ITSEncryptionExportComplianceCode | Не задавать до получения кода именно этой декларации от Apple | Чужой/примерный код недопустим |

## App description — готовый английский текст

```text
TeaVPN is a VPN client for iPhone and iPad with optional management of compatible routers. Encryption protects user network traffic and authenticates VPN endpoints. The Network Extension embeds libXray v26.10.31 (Go 1.27.3) for VLESS over TLS/REALITY, with TCP or WebSocket transport and optional XTLS Vision. It also embeds TeaGOST, using patched OpenSSL 3.5.10 and a built-in GOST provider. The GOST bridge uses TLS 1.3, TLS_GOSTR341112_256_WITH_KUZNYECHIK_MGM_L, GC256A and gostr34102012_256a. System TLS is additionally used for API requests and account authentication. These are embedded third-party cryptographic implementations; the app is not limited to encryption supplied by the Apple operating system. We request confirmation of the appropriate classification and documentation for the supplied GOST TLS implementation. The technical inventory and pinned source references are available in the TeaVPN repository.
```

Это текст **для анкеты шифрования/обращения**, не рекламное Description.
Текст не утверждает наличия разрешений, exemption или приложенных документов.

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
для **proprietary algorithms not accepted by international standard bodies**
Apple указывает CCATS и French declaration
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
Разработчик не отправлял обращения Apple или экспортным органам. Владелец18.12
подтвердил отправку подготовленного вопроса в Apple Developer Support; номер
обращения и ответ пока не предоставлены.


## Как исправлять сохранённый None у12

1. Действия в ASC выполняет Account Holder/Admin/App Manager того же Apple
   provider. В доступном браузере на Mac активной ASC-сессии не обнаружено;
   владелец работает на VPS. Доступный подключаемый инструмент ASC не найден.
2. Distribution → General → App Information → App Encryption Documentation →
   **«+»** создаёт декларацию и открывает вопросы. **Upload** нужен для
   запрошенных подлинных документов. Эти кнопки сами по себе не доказывают
   изменения прежнего ответа, сохранённого для12.
3. Перед сохранением единственного варианта standard-only/both подтвердить
   категорию для поставляемого ГОСТ TLS. Публикация RFC9367 имеет статус
   Informational/Independent Submission; из неё не делается автоматический
   вывод о proprietary или export exemption. Подготовленный
   [запрос поддержке](EXPORT_COMPLIANCE_SUPPORT_REQUEST_EN.md) содержит exact
   состав и просьбу открыть/исправить ошибочный None.
4. Если требуются документы, их оформляет уполномоченный издатель по применимой
   процедуре. Наличие подтверждённого документа или освобождения фиксируется;
   технический Markdown не загружается вместо ANSSI/CCATS.
5. После классификации и необходимых документов декларация должна быть
   связана **именно с build12**. Apple документирует
   [Modify a build](https://developer.apple.com/documentation/appstoreconnectapi/patch-v1-builds-_id_)
   для изменения encryption exemption setting и связи appEncryptionDeclaration.
   Его наличие не даёт готового значения usesNonExemptEncryption для нашего
   приложения. Это значение и ID декларации не угадываются.
6. Проверить readback build/app/version, encryption attributes, связанную
   declaration и её state. Исправление считать завершённым после этого,
   а не после появления Ready to Test или создания декларации без связи с12.

Новую сборку только ради повторного открытия формы пока не делаем. Если будет
нужно менять сам native SDK/manifest, потребуется отдельный новый build с QA;
загруженный12 и его подписанный IPA не переписываются.
