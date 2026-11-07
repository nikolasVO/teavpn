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

В `frontend/` находится новый React 19/TypeScript-сайт из
[VPN_NEW](https://github.com/Tea82MD/VPN_NEW): публичные страницы, покупка,
личный кабинет и Telegram Mini App. По умолчанию используется реальный API; для дизайн-превью откройте `/?preview=1`.

Контейнер сайта запускается без backend и MongoDB:

```bash
docker compose --profile web up --build -d frontend
```

Откройте `http://localhost:3000`. Короткая команда из корня: `make web`.

Без Docker:

```bash
cd frontend
cp -n .env.example .env
npx --yes yarn@1.22.22 install --frozen-lockfile
npx --yes yarn@1.22.22 start
```

Используйте Yarn 1.22.22 и зафиксированный `yarn.lock`. Для сборки из `frontend/`:

```bash
npx --yes yarn@1.22.22 build
```

Настройки `frontend/.env` для ручного запуска или корневого `.env` для Compose:

- `REACT_APP_DATA_PROVIDER=api` — действующие данные через same-origin `/api`; `mock` включает отдельное превью.
- `REACT_APP_VPN_API_URL` — адрес API; пустое значение использует same-origin прокси.
- `TEAVPN_DEV_API_PROXY=https://vpntea.store` — адрес прокси локального dev-сервера.
- `REACT_APP_SITE_URL=http://localhost:3000` — публичный адрес сайта для SEO-ссылок.

`ApiProvider` и `ApiAuthProvider` подключены к поддерживаемым контрактам сервера.
Для локального запуска укажите `TEAVPN_DEV_API_PROXY` из примера окружения.
Его API и интерфейс находятся отдельно в `production/api/` и `production/web/`.
Корневой `backend/` — первоначальный каркас, он не обслуживает новый кабинет.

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

Новый сайт в mock-режиме и мобильные деморежимы не требуют локального backend.
Рабочие интеграции Android и управления роутером используют API действующего
сервиса; см. [статус интеграций](INTEGRATION_STATUS.md) и настройки
`config/public.json`.

При проверке локального API с телефона учитывайте, что `localhost` телефона
не является вашим Mac. Текущий Compose доступен только на `127.0.0.1`;
для доступа с устройства потребуется отдельная настройка сети и HTTPS.

## Браузерное превью

`mobile/android/TEA_VPN_preview.html` можно открыть как отдельный файл. Это сохранённое
демопревью интерфейса, не Android/iOS и не VPN. Оно не читает общий конфигурационный
JSON; его назначение — визуальный просмотр, а не проверка сетевых интеграций.

## Проверка передачи проекта

`docs/FILE_MANIFEST.json` содержит пути, размеры и SHA-256 исходников поставки.
Скрипт `python3 scripts/verify_manifest.py` проверяет переданные файлы. После
осознанного изменения кода старые хеши естественно перестанут совпадать; это
проверка целостности архива, не ежедневный CI-тест.
