# Локальная разработка

Все команды ниже выполняются из корня `TEA_VPN/`, кроме явно обозначенных `cd`.

## Backend

Рекомендуемый для проверки объединённого проекта путь — локальный Compose:

```bash
cp -n .env.example .env
docker compose up --build -d backend
python3 scripts/probe_backend.py
```

Compose запускает backend и отдельную MongoDB с именованным volume. `MONGO_URL`
внутри контейнера — `mongodb://mongodb:27017`, наружу MongoDB не выставляется.
В локальной схеме нет аутентификации базы; это не рецепт для production.

Исходный `requirements.txt` сохранён целиком для окружения Emergent. Новый
`requirements.runtime.txt` содержит только зависимости импортов имеющегося
`server.py`; он не требует `emergentintegrations` и других неиспользуемых библиотек.
Это сохранение исходного поколения зависимостей, не обновление безопасности.

Без Docker, при наличии собственной **локальной тестовой MongoDB**:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r backend/requirements.runtime.txt
cp -n backend/.env.example backend/.env
# При необходимости измените MONGO_URL в backend/.env.
python -m uvicorn server:app --app-dir backend --host 127.0.0.1 --port 8001
```

`backend/.env` и `.env` в корне — разные файлы: первый читает `server.py` при
ручном запуске, второй читает Docker Compose. Docker не включает их в образ.
Пустые значения или production-данные автоматически не подставляются.

## Frontend

Опциональный контейнер: `docker compose --profile web up --build -d`.

Без Docker:

```bash
cd frontend
cp -n .env.example .env
npm install --legacy-peer-deps
npm start
```

Исходный frontend не имеет lockfile, а часть зависимостей содержит широкие
диапазоны версий. Их не меняли в рамках объединения. При отдельной модернизации
проверить совместимость, обновить зависимости и закоммитить lockfile.
`REACT_APP_BACKEND_URL` — URL, доступный **браузеру**, а не имя контейнера.

## Android

```bash
python3 scripts/configure.py --check
cd mobile/android
./gradlew wrapper --gradle-version 8.13 --distribution-type bin
./gradlew :core:test :app:assembleWebsiteDebug
# Все демо-каналы:
./scripts/build-demo.sh
```

Android Studio открывает только каталог `mobile/android`.
Укажите SDK в SDK Manager / `local.properties`; этот файл не коммитится.
Выходные APK: `mobile/android/app/build/outputs/apk/<flavor>/debug/`.
Поддержаны `website`, `googlePlay`, `rustore`, как в исходном приложении.

## iOS

```bash
open mobile/ios/TeaVPN.xcodeproj
# Или сборка для симулятора из терминала на Mac:
bash mobile/ios/Scripts/build-simulator.sh 'TeaVPN Demo'
```

Схемы `TeaVPN Demo` и `TeaVPN Store Preview` сохранены. Debug/Store Preview
предназначены для локального просмотра. Архивирование demo Release блокируется
исходным guard-скриптом. Для реального устройства нужны настройки подписи владельца;
никакие сертификаты/профили/ключи в архив не вложены.

## Сеть на телефоне / эмуляторе

В этой поставке приложения не делают HTTP-вызовов backend и не требуют адреса
локального сервера. `api_base_url` оставлен пустым. Не ослабляйте сетевую защиту
приложений только ради просмотра демо.

После реализации сетевого клиента потребуется отдельный безопасный сценарий
локальной сети/HTTPS: `localhost` телефона не является вашим Mac. Текущий Compose
намеренно недоступен другим устройствам, поскольку порты привязаны к `127.0.0.1`.
Готовая конфигурация удалённого доступа в этой поставке не заявляется.

## Браузерное превью

`mobile/android/TEA_VPN_preview.html` можно открыть как отдельный файл. Это сохранённое
демопревью интерфейса, не Android/iOS и не VPN. Оно не читает общий конфигурационный
JSON; его назначение — визуальный просмотр, а не проверка сетевых интеграций.

## Проверка передачи проекта

`docs/FILE_MANIFEST.json` содержит пути, размеры и SHA-256 исходников поставки.
Скрипт `python3 scripts/verify_manifest.py` проверяет переданные файлы. После
осознанного изменения кода старые хеши естественно перестанут совпадать; это
проверка целостности архива, не ежедневный CI-тест.
