# Проверки объединённой поставки

Это исторический отчёт импорта. Текущие результаты доработки мобильных
приложений: [MOBILE_VERIFICATION.md](MOBILE_VERIFICATION.md).

Проверки выполнены после размещения backend, frontend, Android и iOS в одном дереве
и синхронизации конфигурации. Это проверка исходного проекта, не готового VPN-сервиса.

## Выполнено

| Проверка | Результат |
|---|---|
| Общий набор Python-тестов | **23 passed**: 9 API-тестов + 14 тестов конфигурации; также 12 subtests |
| Kotlin core | **59 assertions passed**, без Android runtime |
| Swift Package core | **47 tests passed**, 0 failures |
| Android static audit | **59 проверок**, пройдены |
| iOS static audit | **396 проверок**, пройдены; 23 Swift-файла приложения, 27 SVG-источников и 81 PNG-ресурс |
| Общий конфиг | Валиден, Android properties и iOS plist синхронизированы |
| Исходный backend + frontend | **65 файлов совпали побайтно** с исходным архивом, включая server.py и полный requirements.txt |
| YAML | Compose и 3 корневых workflow разобраны, рабочие каталоги проверены |
| Shell | Все поставляемые `.sh` проходят `bash -n` |
| Служебные артефакты | В архив не входят native build caches, Python caches, ключи подписи и файлы шрифтов |

Логи актуального прогона лежат в `docs/checks/`. Отчёты внутри `mobile/*/docs`
и `mobile/ios/Docs` содержат также историю первоначальных отдельных поставок;
этот файл описывает именно объединение.

## Ограничения результатов

**Backend unit tests используют FakeMongoClient / FakeDatabase.** Они проверяют
HTTP-маршруты, формат ответа, сериализацию, валидацию, CORS и shutdown на исходном
`server.py`. Реального соединения с MongoDB эти тесты не устанавливают.

Тесты FastAPI здесь выполнены в доступном Python 3.13 с FastAPI **0.128.2**,
Pydantic **2.13.5**, httpx **0.28.1**, pytest **9.0.2**. Установка исходного
закреплённого профиля зависимостей из доступного pip-индекса не удалась.
Следовательно, совместимость Docker-профиля с его точными версиями здесь
не подтверждена запуском; CI-рецепт использует Python 3.11 и этот профиль.
Сохранённый backend выдаёт deprecation warnings о `on_event`; его код намеренно
не модернизировался при объединении.

Swift core проверен на Linux с Swift **6.2.1**. Kotlin core — компилятором
**1.9.0** и JRE **21**. Эти проверки не компилируют SwiftUI или Jetpack Compose.

## Не выполнялось

- Docker Compose: Docker в среде подготовки отсутствует; проверен только рецепт/структура.
- Настоящий MongoDB smoke test: для него есть отдельный скрипт и CI job с тестовой базой.
- Сборка React frontend: зависимости не устанавливались, исходный lockfile отсутствует.
- Android Gradle/SDK build, создание APK/AAB, эмуляторные тесты.
- Xcode/iOS SDK build, запуск SwiftUI в симуляторе/на iPhone, создание IPA.
- Запуск GitHub Actions на удалённых runner.
- Доступ к рабочему сайту, production API, платежам, VPN-серверу и пользовательским данным.
- Публикация в GitHub, магазинах или развёртывание на сервере.

Исходные mobile release guards оставлены включёнными. Ни одно успешное локальное
утверждение теста не означает, что реальный трафик защищён или подписка оплачена.

## Повторить

Из корня `TEA_VPN/`:

```bash
python3 scripts/check.py
python3 -m pytest tests -q
bash mobile/android/scripts/test-core-offline.sh
(cd mobile/ios && swift test)
```

Для Python-тестов backend нужны зависимости тестового окружения. Команда
`scripts/check.py` сама по себе требует только стандартную библиотеку Python.
Для настоящей проверки локальной базы после запуска Compose:

```bash
python3 scripts/probe_backend.py --write-status
```

Для проверки сохранности файлов именно этой поставки:

```bash
python3 scripts/verify_manifest.py
```
