> Текущий кандидат18.12.2026: **0.5.0(12)**,
> source `3e1df9050c7c586c2325965f1d7f1f62d4683018`,
> IPA SHA-256 `34ea67383b387d0dfb9e9d8d214fc29ec4e1477014d077eb514c2fb5d7b21b79`.
> [Артефакт](BUILD12_CANDIDATE.md), [обновлённый аудит](NATIVE_PRIVACY_AUDIT.md).
> Прежние Build9/11 не подменяют текущий бинарник. Reason не назначен;
> ответы поставщика/Apple не получены.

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

В [английском файле](FILE_TIMESTAMP_REVIEW_REQUEST_EN.md) раздел
«Message for Apple Developer Support» — готовый вопрос Apple о stat/fstat,
которые проверяют только тип/идентичность descriptor, без чтения timestamps.
Следующий раздел содержит отдельные вопросы maintainer. Они не требуют от
Apple построить call graph нашего SDK. Ничего не отправлялось.
