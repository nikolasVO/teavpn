# Открытие кода и проверка iOS-кандидата

## Где код и бинарные файлы

Канонический репозиторий: https://github.com/nikolasVO/teavpn.git, ветка main.
Права инвестору выдаёт владелец репозитория. Сборка находится в assets
[GitHub prerelease](https://github.com/nikolasVO/teavpn/releases/tag/ios-0.5.0-build11-review-candidate).
Git автоматически предоставляет Source code ZIP/TAR для отмеченного commit.

Точный source checkpoint подписанного IPA: `89f64193a8e7f34fe5a4eebaf4ff63cba6ddb2a7`.
Для проверки исходников бинарного кандидата используйте этот commit.
Повторная сборка/подпись может дать другой SHA; опубликованный SHA относится
к передаваемому IPA. Последующие
изменения main/тега включают документы и download-retry tooling; подписанный IPA не выдаётся за сборку из другого commit.

Это текущий исходный код, включая исправления iOS и подготовленные backend/tools.
Присутствие файла в main не означает, что он уже развёрнут в production:
проверяйте [worklist](APP_STORE_WORKLIST.md) и deployment receipts.

Версия 0.5.0 (11), Team GYKLS69DQ3, Bundle app.teavpn.ios.
IPA SHA-256:

```text
57a8ed077086761495a40c99c06c082c6d0581129bed84b8ed0edd8d096de581
```

Сверить скачанный файл на macOS:

```sh
shasum -a 256 TeaVPN-0.5.0-build11.ipa
```

XCArchive содержит development-signed archive; экспортированный IPA имеет
Distribution signature. Эти артефакты не следует называть одинаково подписанными.
В архиве можно просмотреть metadata/entitlements и подготовить разрешённый upload
через Xcode Organizer. Upload/Export Compliance/Resubmit ещё не завершены.

## Открыть проект и проверить UI

Проверено с Xcode 26.3, установленными iOS SDK 26.2 и Simulator runtime 26.3.
Нужны macOS, совместимый Xcode, Swift и Python 3.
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
критических требований загрузить точный Build 11, дождаться processing и
корректно заполнить Export Compliance. Затем добавить его в существующую
TeaVPN Internal. Для инвестора нужен разрешённый внутренний tester либо отдельно
согласованный внешний TestFlight-процесс. Роль Account Holder всем не выдаётся.

В свежем Build11 development-прогоне гостевой KG2 и registered GB data plane подтверждены HTTPS/exit
проверками; authenticated guest API/state через VPN также PASS. Удаление QA-гостя
выполнено владельцем вручную, после перезапуска durable marker/token/UI проверены.
Apple/email OTP/Telegram interactive, IPv6 leak на подходящей baseline-сети,
Wi-Fi/LTE и lock/reconnect пока не подтверждены. Их нельзя считать пройденными на основании UI/core/canary.
Build11 device evidence свежая, App Store IPA через TestFlight не устанавливался.
Существующий Build 9 в TestFlight не выдаётся за финальный Build 11.
