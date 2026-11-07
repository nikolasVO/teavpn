# Новый сайт VPN TEA

React 19 / TypeScript: публичный сайт, тарифы, личный кабинет, оформление покупки,
поддержка и Telegram Mini App (`/tg`). Импортирован из
[Tea82MD/VPN_NEW](https://github.com/Tea82MD/VPN_NEW/tree/5c0e3c1c6d4560d5c7e2ea85547f68ab3dfab74f/frontend)
7 ноября 2026 года. Точный источник и адаптации записаны в `IMPORT_SOURCE.json`.

## Запуск

Нужны Node.js 22+ и Yarn 1.22.22. Из этой папки:

```sh
npx --yes yarn@1.22.22 install --frozen-lockfile
cp -n .env.example .env
npx --yes yarn@1.22.22 start
```

Откройте http://localhost:3000. Альтернатива из корня проекта:

```sh
docker compose --profile web up --build -d frontend
```

Для сайта не нужны MongoDB и корневой `backend/`. Проверка типов и сборка:

```sh
npx --yes yarn@1.22.22 tsc --noEmit
npx --yes yarn@1.22.22 build
```

Результат сборки — `build/`. Для вложенных адресов `/dashboard/*` и `/tg/*`
веб-сервер должен возвращать `index.html`, если статический файл не найден.

## Данные и интеграция

По умолчанию `REACT_APP_DATA_PROVIDER=mock`: аккаунт, покупки, подписки и
поддержка демонстрационные, состояние хранится в браузере. `ApiProvider` и
`ApiAuthProvider` пока возвращают `NotConnectedError`. Переменная
`REACT_APP_VPN_API_URL` зарезервирована для будущей интеграции; смена URL не
подключает рабочий сервис.

`REACT_APP_SITE_URL` задаёт адрес для SEO; `prestart` и `prebuild` обновляют
`public/robots.txt` и `public/sitemap.xml`. По умолчанию используется `vpntea.store`.

Контракты исходного макета: [INTEGRATION.md](INTEGRATION.md),
[SUPPORT_BOT.md](SUPPORT_BOT.md), [BOT_WELCOME.md](BOT_WELCOME.md).
Это документация исходного проекта: упомянутые там абсолютные `/app/...` пути
относятся к среде Emergent. Целевой API нового интерфейса требует согласования
с существующим `../production/api/`. Действующий web-интерфейс остаётся
в `../production/web/`.

В локальной версии удалены инструменты редактора Emergent и внедрённая им
аналитика. Дизайн, страницы, ресурсы и демонстрационные сценарии сохранены.
