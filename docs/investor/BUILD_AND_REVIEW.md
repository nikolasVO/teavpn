# Открытие кода и проверка iOS-кандидата

## Где код и бинарные файлы

Канонический репозиторий: https://github.com/nikolasVO/teavpn.git, ветка main.
Права инвестору выдаёт владелец репозитория. Сборка находится в assets
[приватного GitHub prerelease](https://github.com/nikolasVO/teavpn/releases/tag/ios-0.5.0-build10-review-candidate).
Git автоматически предоставляет Source code ZIP/TAR для отмеченного commit.

Точный source checkpoint подписанного IPA: `7cef200670cdc729eff595780b59eba051f4f52a`.
Для воспроизведения бинарного кандидата используйте этот commit. Последующие
изменения main/тега включают документы и DEBUG-only инспектор сохранённого
результата удаления; подписанный IPA не выдаётся за сборку из другого commit.

Это текущий исходный код, включая исправления iOS и подготовленные backend/tools.
Присутствие файла в main не означает, что он уже развёрнут в production:
проверяйте [worklist](APP_STORE_WORKLIST.md) и deployment receipts.

Версия 0.5.0 (10), Team GYKLS69DQ3, Bundle app.teavpn.ios.
IPA SHA-256:

```text
01e3d1a6e4576d15b2de856ce8a0e148c9b9f457bf845184c6101cfe60d7c592
```

Сверить скачанный файл на macOS:

```sh
shasum -a 256 TeaVPN-0.5.0-build10.ipa
```

XCArchive содержит development-signed archive; экспортированный IPA имеет
Distribution signature. Эти артефакты не следует называть одинаково подписанными.
В архиве можно просмотреть metadata/entitlements и подготовить разрешённый upload
через Xcode Organizer. Upload/Export Compliance/Resubmit ещё не завершены.

## Открыть проект и проверить UI

Нужны macOS и совместимый Xcode с iOS 26.3 SDK/runtime, Swift и Python 3.
Зафиксированные сторонние зависимости и licenses находятся в source locks.
Vendor-файлы восстанавливаются штатными scripts; код подписи не входит в репозиторий.

```sh
git clone https://github.com/nikolasVO/teavpn.git
cd teavpn
python3 scripts/configure.py --check
python3 mobile/ios/Scripts/fetch-vpn-core.py
python3 mobile/ios/Scripts/generate-project.py
open mobile/ios/TeaVPN.xcodeproj
```

Для UI выбрать `TeaVPN Store Preview` и симулятор iPhone/iPad. Эта конфигурация
сохраняет store purchase policy, но не является подписанной App Store-поставкой.
Реальный Network Extension/VPN на симуляторе не заменяет проверку iPhone.
Личные credentials пользователя в UI-тестах не загружаются; тестовая guest identity
является mock и не используется как доказательство работы реального VPN.

Для полноценной device-сборки нужны законные права Apple team и зарегистрированное
устройство/provisioning. Приватные ключи/сертификаты не передаются в исходниках;
техническая возможность локально сменить team не подтверждает право публикации.

## Проверки

```sh
swift test --package-path mobile/ios
bash mobile/ios/Scripts/test-production-launch-flags.sh
bash mobile/ios/Scripts/test-ios.sh 'TeaVPN Store Preview'
```

Backend tests используют исключительно disposable loopback Mongo replica set,
как в `.github/workflows/ios-release-candidate.yml`. Не подставлять production URI.
Frontend: `frontend/node_modules/.bin/tsc --project frontend/tsconfig.json --noEmit`
после установки закреплённых npm-зависимостей.

## Как проверить приложение на iPhone

Переданный Distribution IPA предназначен для App Store Connect/TestFlight.
Он не устанавливается на произвольный iPhone обычным sideload. После закрытия
критических требований загрузить точный Build 10, дождаться processing и
корректно заполнить Export Compliance. Затем добавить его в существующую
TeaVPN Internal. Для инвестора нужен разрешённый внутренний tester либо отдельно
согласованный внешний TestFlight-процесс. Роль Account Holder всем не выдаётся.

Гостевой KG2 и registered GB data plane на iPhone подтверждены HTTPS/exit
проверками; authenticated guest API/state через VPN также PASS. Удаление QA-гостя
выполнено владельцем вручную, после перезапуска durable marker/token/UI проверены.
Apple/email OTP/Telegram interactive, IPv6 leak на подходящей baseline-сети,
Wi-Fi/LTE и lock/reconnect пока не подтверждены. Их нельзя считать пройденными на основании UI/core/canary.
Существующий Build 9 в TestFlight не выдаётся за финальный Build 10.
