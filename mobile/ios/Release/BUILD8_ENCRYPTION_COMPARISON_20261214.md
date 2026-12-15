# Шифрование: сравнение Build 7 и Build 8

Проверено 14 декабря 2026 года. Владелец сообщил об успешной загрузке Build 8
в App Store Connect и настройке всех 14 категорий App Privacy. Эти действия
учтены как подтверждение владельца; интерфейс ASC независимо не открывался.

**Криптографический состав не изменился.** В VPN extension Build 7/8 все
43 Mach-O sections и все байты до блока code signature совпадают. SHA-256
этой области в обоих подписанных архивах:
`06bc917a6760ac0788a637fc42065a72dd76bcb06cb6e4cf15cee47311885f47`.
Следовательно, код и данные LibXray/Go, TeaGOST/OpenSSL и криптографические
пути расширения идентичны; различается блок подписи, учитывающий новый bundle.

| Компонент | Build 7 | Build 8 |
| --- | --- | --- |
| LibXray | v26.10.31, Go 1.27.3 | То же |
| Xray-core | `a4a3dff5b20c2faae567b742c172c7b95e75c083` | То же |
| TeaGOST | Pinned bridge/provider | То же |
| OpenSSL | 3.5.10, закреплённые GOST patches | То же |
| VLESS TLS/REALITY, TCP/WS, XTLS Vision | Разрешённый клиентом набор | Тот же |
| ГОСТ TLS | TLS 1.3, KUZNYECHIK_MGM_L, GC256A, gostr34102012_256a | То же |
| Apple TLS / CryptoKit / Keychain | Системные API приложения | Те же API |

В обоих сохранённых archive.log preflight содержит `vpn_core_checksums=true`
и `gost_core_checksums=true`, linker использует те же pinned библиотеки.
Сравнение Git-состояний Build 7 → подготовка Build 8 не показывает изменений
crypto locks/build scripts/bridge, `GostTLS.swift`, `PhoneVPNContract.swift` и
исходников PacketTunnel, кроме его privacy manifest. Хеш device TeaGOST archive
`196e66a53f2777576eb69425664f46785fb89cac75dc68711673d6ebdcbc62d8`;
LibXray — `6e18c78eb4eb50dd45eca739809f00a4e1760391cbb2c2eed3c6c0116df84e66`.

Основное приложение целиком побайтно не совпадает: менялись тексты privacy и
его manifest; также меняются адреса после линковки и подписи. Совпадение всех
бинарников приложения не заявляется. Прямое сравнение отдельных linked
OpenSSL instructions в app без учёта relocation не служит доказательством
изменения алгоритмов. Доказательства выше относятся к реальному составу
поставки и точному executable расширения, а не только к именам библиотек.

## Прежний «вариант 2»

Если под ним имеется в виду **стандартная криптография, реализованная вне
Apple OS**, такая криптография действительно присутствует в обоих builds.
Переход с Build 7 на Build 8 не создаёт новой причины менять ранее корректно
обоснованный экспортный ответ: алгоритмы, реализации и назначение те же.

**Но безусловное подтверждение standard-only / отсутствия других категорий
этой проверкой не выдаётся.** В прежних [ENCRYPTION_FORM.md](ENCRYPTION_FORM.md)
и [ENCRYPTION_REVIEW.md](ENCRYPTION_REVIEW.md) классификация поставляемого
patched GOST TLS уже оставалась OPEN. Одинаковые bytes сохраняют и этот
открытый вопрос; успешная загрузка в ASC не заменяет классификацию.
Национальный стандарт/информационный RFC сам по себе не доказывает принятия
всего профиля требуемыми Apple международными организациями.

Подтверждённые ответы: Uses encryption **YES**, Only Apple OS encryption **NO**,
standard/third-party cryptography **YES**. Ответы exempt, standard-only/both,
обязанность CCATS/ANSSI и территории не выдумывались и в ASC не менялись.
`ITSAppUsesNonExemptEncryption=NO` для обхода анкеты не добавлялся.

Apple различает сторонние industry-standard алгоритмы и proprietary
алгоритмы, не принятые указанными международными органами; требования
документов также зависят от распространения во Франции.
[Официальная таблица](https://developer.apple.com/help/app-store-connect/reference/app-information/export-compliance-documentation-for-encryption/).
Это подтверждение неизменности технических компонентов, не экспортная лицензия.

Receipts: `artifacts/build8-handoff-20261214/crypto-comparison.json`,
`binary-inventory.json`, archive logs обоих builds. Загруженный Build 8
не пересобирался и не изменялся.
