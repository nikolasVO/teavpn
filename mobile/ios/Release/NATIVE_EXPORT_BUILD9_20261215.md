> Current 16.12 Build 11: clean source89f6419, archive090743, IPA57a8ed0…;
> pinned libraries unchanged, whole extension differs. See current
> [artifact manifest](../../../docs/investor/BUILD_ARTIFACTS.json).
> Earlier candidate statements below are historical.

> Update 16.12.2026: the section-identity comparison below concerns the older
> 194829 candidate. The current 20261216-042234 candidate, source 7cef200, adds
> the Swift system-TLS/Mux adapter; its extension bytes differ from Build 9.
> Pinned native crypto libraries/locks remain verified and unchanged. See
> NATIVE_TLS_GUEST_FIX_20261216.md and docs/investor/BUILD_ARTIFACTS.json for the
> current IPA. The previous comparison is historical evidence, not export
> clearance or a whole-extension identity claim for the new candidate.

# Native FileTimestamp и экспорт ГОСТ — решение для Build 9

15.12.2026. **Оба вопроса остаются release blockers.** Техническое досье привязано
к окончательному Build 9; оснований объявить соответствие без дополнительного
доказательства не получено. Это итог адресной проверки, а не новый полный аудит.
В Apple, поставщикам SDK и экспортным органам обращения не отправлялись.

## Неизменность криптографии доказана

IPA: `mobile/ios/build/app-store/20261214-210852/export/TeaVPN.ipa`, SHA-256
`f792acef67345d00f1a0ece003b67571d824a34e289e3da62d53170eef1abe9b`.
В archive **и экспортированных IPA** Build 8/9 все 43 Mach-O sections
PacketTunnel идентичны; в archive совпадает и вся область до подписи:
`06bc917a6760ac0788a637fc42065a72dd76bcb06cb6e4cf15cee47311885f47`.
Одинаковый IPA целиком не заявляется: изменены app renderer, build metadata и подписи.

Crypto locks, builder и bridge совпадают с receipt Build 8. Состав прежний:
LibXray v26.10.31 / Go 1.27.3 / Xray-core
`a4a3dff5b20c2faae567b742c172c7b95e75c083`, TeaGOST и patched OpenSSL 3.5.10.
ГОСТ TLS 1.3: KUZNYECHIK_MGM_L, GC256A, gostr34102012_256a.
Библиотеки приложения не пересобирались и не удалялись. Серверная выдача iOS
изменена: используется уже поддерживаемый Build 9 VLESS/REALITY с SNI max.ru,
через attested MAX ingress, без дополнительной native GOST-обёртки на этом
маршруте. Проверка TLS/REALITY и авторизация профиля сохранены. **Неизменность
компонентов не означает неизменность активной конфигурации транспорта.**
ГОСТ остаётся встроенным в оба executable; из отключения optional wrapper
не следует отсутствие ГОСТ в поставке или освобождение от экспортных требований.

## FileTimestamp: что доказано и чего не хватает

В текущем exported app: `_stat`, `_fstat`, `_lstat`; в exported extension также
`_fstatat`. Встроенные manifests обоих targets совпадают с Build 8 и не содержат
FileTimestamp. Это не доказательство конкретного исполнения каждого call site.
Прежняя проверка закреплённых Go/OpenSSL callers остаётся применимой:
[NATIVE_PRIVACY_AUDIT.md](NATIVE_PRIVACY_AUDIT.md).

Нельзя назначить C617.1 системным resolver/config/certificate paths только по
имени stat. 0A2A.1 относится к SDK wrapper, вызываемому приложением, и не
покрывает автоматически внутренние проверки runtime. Approved reasons вновь
сверены с [Apple](https://developer.apple.com/documentation/bundleresources/app-privacy-configuration/nsprivacyaccessedapitypes/nsprivacyaccessedapitypereasons?language=objc).

Критерий закрытия: reachable call sites и реальные paths на iPhone с доказанным
допустимым purpose и SDK manifests; либо воспроизводимое устранение лишних
native paths. Изменение native code/manifests потребует следующего подписанного
build и адресного VPN/DNS/device regression. Отсутствие warning при upload не
заменяет это доказательство. Готовые вопросы:
[FILE_TIMESTAMP_REVIEW_REQUEST.md](FILE_TIMESTAMP_REVIEW_REQUEST.md).

## ГОСТ: подтверждённые ответы и граница классификации

Uses encryption **YES**; only Apple OS **NO**; сторонняя стандартная криптография
**YES**. GOST implementation присутствует независимо от того, какой конкретный
маршрут использован в тесте. Из неизменности bytes не следует exemption или
безусловный ответ standard-only. Конкретный ECCN/CCATS, применимость исключений
и standard/proprietary/both для patched TLS profile этой проверкой не установлены.

Нужен подтверждённый вывод по **этой поставке**, издателю и реальным территориям.
Для Apple различаются требования к standard outside OS и proprietary; Франция
влияет на French declaration. [Официальная таблица Apple](https://developer.apple.com/help/app-store-connect/reference/app-information/export-compliance-documentation-for-encryption).
Готовый технический текст и вопросы: [ENCRYPTION_FORM.md](ENCRYPTION_FORM.md).
Не задавать `ITSAppUsesNonExemptEncryption=NO`, не выдумывать CCATS/ANSSI/code.

Receipt: `artifacts/build9-handoff-20261215/crypto-certificates.json`,
`build9-verification.json`, `PacketTunnel-imports.txt`, `TeaVPN-imports.txt`.
