> Build 11, 16.12.2026: exact clean source89f6419, signed archive090743,
> IPA57a8ed0…; native library hashes/locks unchanged. Actual app/tunnel imports
> still include stat-family. Dossier below remains applicable; no reason has
> been invented. Current artifact: [manifest](../../../docs/investor/BUILD_ARTIFACTS.json).

> Для текущего Build 9: [точная привязка binaries и критерии закрытия](NATIVE_EXPORT_BUILD9_20261215.md). Вопросы ниже сохранены; ответы поставщика/Apple не получены.

# FileTimestamp — вопросы для закрытия native review

Черновик для владельца/maintainer. **Никуда не отправлен.** Не является ответом
Apple и не разрешает добавление произвольного reason в manifest.

1. Для pinned LibXray / Go 1.27.3 и TeaGOST/OpenSSL указать reachable callers
   stat/fstat/lstat/fstatat на iOS и какие конкретные paths/descriptors они читают.
   Отделить imports/dead branches от реально выполняемых paths с учётом iOS tags.
2. Подтвердить цели каждого доступа: app/group container metadata, socket/file
   type, resolver/hosts/config, certificate store, entropy или другое. Не
   переносить некомпилируемый time/zoneinfo_unix.go на iOS.
3. Предоставить SDK-specific manifest и объяснить применимый Apple reason для
   фактической цели. C617.1 покрывает app/group/CloudKit containers; 0A2A.1 —
   wrapper по вызову app, не любое внутреннее применение runtime.
4. Если нужного reason нет: какой воспроизводимый build/runtime вариант безопасно
   устраняет ненужные пути? В частности, проверить OpenSSL config auto-load;
   текущие flags no-autoload-config не содержат. Не заменять stat результами-заглушками.
5. После изменения — обновлённые hashes/locks, packaging manifest, повторный
   signed archive, offline tests и реальный VPN/DNS/IPv6/device trace.

Закрытие требует конкретного доказательства/исправления. Одного увеличения
build number или формально валидного plist недостаточно.

[Официальные причины Apple](https://developer.apple.com/documentation/bundleresources/app-privacy-configuration/nsprivacyaccessedapitypes/nsprivacyaccessedapitypereasons?language=objc).

Готовый [запрос maintainer на английском](FILE_TIMESTAMP_REVIEW_REQUEST_EN.md), не отправлен.
