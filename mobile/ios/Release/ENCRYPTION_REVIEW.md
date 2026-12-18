# Шифрование: TeaVPN0.5.0(12), актуализация18.12.2026

Build12: source `3e1df9050c7c586c2325965f1d7f1f62d4683018`,
IPA SHA-256 `34ea67383b387d0dfb9e9d8d214fc29ec4e1477014d077eb514c2fb5d7b21b79`.
Повторная проверка18.12: IPA hash и174 source/resource hashes совпали.
Состав закреплённых native libraries/bridge не изменялся. Ниже сохранена
первоначальная техническая инвентаризация10.12; это не новый полный runtime
аудит и не классификационное заключение. Текущие поля/страны/сохранённый None и
порядок исправления: [ENCRYPTION_FORM.md](ENCRYPTION_FORM.md).

Уточнение18.12 по первичным источникам: опубликованность и international
standards endorsement нельзя смешивать. Определение non-standard в
[Apple overview](https://developer.apple.com/help/app-store-connect/manage-app-information/overview-of-export-compliance/)
и [EAR772.1](https://www.bis.gov/regulations/ear/772) учитывает опубликованные
функции. RFC9367 описывает используемые cipher/GC256A/signature/TLSTREE, но прямо
не заявляет одобрения IETF. Просмотренный patch интегрирует provider, TLS record
handling и опубликованные параметры; это не обнаруженный новый секретный шифр
TeaVPN и не доказанная export exemption. Из самого наличия ГОСТ/патча нельзя
вывести обязательный Both или допустимый None. Точная single-choice категория
для показанной анкеты остаётся предметом подготовленного уточнения Apple.

# Первоначальная инвентаризация Build7

Техническая инвентаризация от 10 декабря 2026 года. Это сведения для анкеты
Apple и классификации экспорта; правовое исключение/лицензия не установлены.
VPN — основная функция приложения, поэтому утверждать «только HTTPS» нельзя.

| Компонент | Реализация и версия | Что используется / ограничение вывода |
| --- | --- | --- |
| API, login и системное хранение | URLSession/Apple TLS, AuthenticationServices, Security Keychain/SecRandomCopyBytes, CryptoKit SHA-256 | HTTPS, OAuth/PKCE, случайные секреты; версия системной реализации зависит от iOS. Системная криптография присутствует, но ею приложение не ограничивается |
| Packet Tunnel | NetworkExtension + NETunnelProviderManager, статический libXray v26.10.31, commit `7fe8528063e54343af8ba9a37431afc56000de21` | VLESS через TLS/REALITY, TCP/WS согласно whitelist клиента, необязательный XTLS Vision. Xray-core commit `a4a3dff5b20c2faae567b742c172c7b95e75c083`; Go `go1.27.3` найден в закреплённом arm64 архиве |
| TLS/REALITY crypto | Go/Xray/uTLS и зависимости в libXray | В бинарнике есть TLS AES-128/256-GCM, ChaCha20-Poly1305, SHA-256/384, RSA/ECDSA, curve/key-exchange implementations; это сторонняя криптография. Наличие строк не доказывает конкретный negotiated cipher каждого соединения |
| GOST bridge | TeaGOST, OpenSSL **3.5.10**, commit `938b2b47eb2a7c2d12fd0f23aa14b560249883ca`, patched; gost-engine `6d625ce1112685ecc2ec0c8e6123bb33938259e2`, libprov `d5d381f71c90fe0c91f861784b715b189554f1f2` | Отдельная встроенная сторонняя реализация, не Apple crypto. Bridge закрепляет TLS 1.3, suite `TLS_GOSTR341112_256_WITH_KUZNYECHIK_MGM_L`, group `GC256A`, signature `gostr34102012_256a`; ГОСТ Кузнечик/MGM, Стрибог и ГОСТ Р 34.10-2012 |

VLESS `encryption=none` относится к его внутреннему уровню; TLS/REALITY и GOST
не становятся «без шифрования» от этого поля. Клиент проверяет разрешённые
protocol/transport/security и не принимает произвольную конфигурацию движка.
В статической библиотеке могут оставаться дополнительные реализации (например,
неиспользуемые транспортные/crypto packages); это не позволяет утверждать,
что каждый из них включён в пользовательский flow. В классификационное досье
нужно приложить состав поставляемого бинарника, а не только один серверный cipher.

Собственный C/Swift bridge и патчи интеграции есть. Оснований объявлять
разработанный TeaVPN новый секретный алгоритм нет. Опубликованные ГОСТ-алгоритмы
описаны в [RFC 7801](https://www.rfc-editor.org/info/rfc7801/),
[RFC 6986](https://www.rfc-editor.org/info/rfc6986/) и
[RFC 7091](https://www.rfc-editor.org/info/rfc7091/); это informational публикации,
не доказательство export exemption или одобрения всего TLS-профиля Apple.
Не называть patched GOST TLS общедоступной сертифицированной Apple реализацией.

## Что отвечать в App Encryption Documentation

- **Uses encryption: YES.** Приложение реализует защищённую VPN-связь.
- **Only encryption provided by Apple OS: NO.** В extension поставляются
  libXray и TeaGOST/OpenSSL. Ограничение только authentication/HTTPS не описывает VPN.
- Для вопроса об algorithms outside Apple OS приложить описанные standard/
  published algorithms, версии, transport/purpose и GOST patches. Не выбирать
  proprietary/unpublished исключительно из-за наличия GOST, а также не отвечать
  «всё освобождено» без применимой классификации.
- Требования документации/исключения/регистрации и применимость к территориям
  определяются актуальной анкетой Connect и export review по реальной сборке.
  EAR/CCATS/self-classification и территориальные разрешения этим аудитом не
  установлены. Получить подтверждение Apple/export специалиста; документы не
  выдумывать, номер декларации/код Apple не придумывать.
- `ITSAppUsesNonExemptEncryption` сейчас **отсутствует** в обоих исходных
  Info.plist. Он не установлен в NO для пропуска анкеты. До подтверждения
  классификации не фиксировать NO. Если установлено non-exempt применение,
  указать YES и пройти требуемую документацию; compliance code добавлять только
  после выдачи Apple. Отсутствие ключа не освобождает от анкеты при загрузке.

Официальные источники:
[export compliance overview](https://developer.apple.com/help/app-store-connect/manage-app-information/overview-of-export-compliance/),
[encryption export regulations](https://developer.apple.com/documentation/security/complying-with-encryption-export-regulations),
[ITSAppUsesNonExemptEncryption](https://developer.apple.com/documentation/bundleresources/information-property-list/itsappusesnonexemptencryption).

## Проверяемые исходники

Дополнительный аудит конечных executable, точного Go 1.27.3 и OpenSSL file APIs:
[NATIVE_PRIVACY_AUDIT.md](NATIVE_PRIVACY_AUDIT.md). FileTimestamp остаётся
блокером обоих targets; наличие manifest в bundle не означает, что он полон.

- `mobile/ios/Release/core-lock.json`: URL/commit/SHA-256 поставки libXray и
  отдельных файлов. `Scripts/fetch-vpn-core.py` сверяет эти хеши.
- `shared/network/gost-bridge/core-lock.json`: версии, commits и patch SHA-256.
  `bridge.c:19`, `:350`, `:362`: provider, TLS version, cipher, group и signature.
- `mobile/ios/Vendor/TeaGOST-build.json` (игнорируемый build receipt) и
  `Scripts/build-gost-core.py`: source/package/binary checksum verification.
- `mobile/ios/VPNShared/PhoneVPNContract.swift:74`: whitelist VLESS/TLS/REALITY;
  `VPNShared/GostTLS.swift`: bridge session; `PacketTunnel/XrayEngine.swift`:
  единственный процесс с Go engine.
- `mobile/ios/TeaVPN/Core/NativeAccountClient.swift:116`: SecRandom/PKCE SHA-256.
- `mobile/ios/TeaVPN/Configuration/Info.plist`, `PacketTunnel/Info.plist`:
  export key не задан. Проверить и окончательные plist экспортированного IPA.

Закрытый Apple `.p8` относится к серверной авторизации, не к VPN encryption
в IPA. На двух API-хостах подтверждены root-owned key file 0640, правильные
Key ID/Team ID и encrypted identity storage. Ключ в Git/IPA не включён.
