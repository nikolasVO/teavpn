# Границы передаваемого кода и сборки

В main передаётся актуальный source checkpoint из рабочего дерева, включая
ранее подготовленные изменения. Git history сохраняется; force push не нужен.
Проверяется fast-forward относительно текущего origin/main канонического repo.

Приватные .env, Apple signing keys/profiles, SSH-ключи, локальные router access
files, browser cookies, service credentials, пользовательские дампы и generated
build artifacts остаются вне Git согласно .gitignore. Signed IPA/XCArchive
передаются отдельными release assets; это не передача приватного signing key.

Перед commit исходное дерево проверено Gitleaks v8.30.1, binary скачан из
официального release и проверен по SHA-256 checksums. Проверены 21 срабатывание:
они относятся к SHA-256 locks/audit hashes, именам исторических releases и
синтетическим test fixtures (включая подписанный example payload). Пароль
действующего reviewer account отдельной проверкой в source не найден.
Это целевой scan/review, а не математическая гарантия отсутствия любой тайны.
Повторный scan после добавления BUILD_ARTIFACTS.json: 24 срабатывания; три новых
совпадения проверены как 64-символьные SHA-256 в manifest, не credentials.
Сырые scan отчёты и production receipts не публикуются, секретные значения не
добавляются в issue/commit/README.

Инвестору для просмотра кода и downloadable assets достаточно разрешённого
доступа к репозиторию (на повторной проверке public). Передача source не предоставляет права
входить в production, менять тарифы, публиковать приложение или использовать
owner Apple account. Нужные действия в App Store выполняются через отдельные
законно предоставленные роли, без передачи общего пароля Account Holder.

Build 11 подписан из clean checkpoint89f6419; production source retirement
проверен отдельно. Source scan повторён после изменений.
Финальный handoff scan16.12:2160 source files,24 уже проверенных срабатывания,
новых непроверенных совпадений0; реальный reviewer password в source не найден.
После финальных UI-test corrections182d312 оба изменённых Swift-файла отдельно
повторно проверены тем же Gitleaks:0 findings; shipping sources не менялись.

Передаваемый SHA-256 IPA и фактические runtime ограничения описаны в
BUILD_AND_REVIEW.md. Четыре archive/IPA подписи проверены, app/tunnel — arm64;
Pinned LibXray/Go/GOST/OpenSSL payloads и locks проверены и не менялись.
В новом кандидате изменились Swift-код и бинарные секции extension: прежнее
совпадение 43 секций с Build 9 относится к superseded архиву 194829.
Новый system TLS/Mux adapter не устраняет bundled crypto и не закрывает
FileTimestamp/export/publisher. Все developer QA markers отсутствуют в
фактических Release app/extension bytes.

Source code в GitHub автоматически привязан к commit тега prerelease.
В BUILD_ARTIFACTS.json указываются exact asset hashes и build/source provenance.
Прежние local candidate archives помечаются superseded и не выдаются за новые
TestFlight-сборки. Предыдущий Build 9 в ASC не удаляется.
