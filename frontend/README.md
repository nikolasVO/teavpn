# TeaVPN — ASCII Terminal Edition

Основной сайт: https://vpn-free.org. React 19 / TypeScript / Three.js.
Новый интерфейс использует действующий FastAPI API через same-origin `/api`.
В исходниках сохранено происхождение импорта из VPN_NEW: `IMPORT_SOURCE.json`.

## Локальный запуск

Node.js 22+, Yarn 1.22.22. Из `frontend/`:

```sh
npx --yes yarn@1.22.22 install --frozen-lockfile
cp -n .env.example .env
npx --yes yarn@1.22.22 start
```

http://localhost:3000. `TEAVPN_DEV_API_PROXY=https://vpntea.store` подключает
существующий API через dev-сервер без CORS-обходов в браузере. Из корня проекта
`make web` запускает отдельный frontend-контейнер с этим прокси.

API — режим по умолчанию. Дизайн-превью доступно только явно: `/?preview=1` или
`REACT_APP_DATA_PROVIDER=mock`. Превью и реальные сессии изолированы.

## Проверки и сборка

```sh
npx --yes yarn@1.22.22 tsc --noEmit
npm run test:contracts
REACT_APP_DATA_PROVIDER=api REACT_APP_VPN_API_URL= REACT_APP_SITE_URL=https://vpn-free.org npx --yes yarn@1.22.22 build
npm run test:terminal-ui
```

`build/` содержит готовую SPA. Маршруты возвращаются к `index.html`, `/api/`
обрабатывается отдельным серверным прокси. При публикации подтверждается marker
`teavpn-runtime:api:same-origin:v1`; демосборку deployment-скрипт не принимает.

`test:terminal-ui` использует локальный Chrome и Playwright из `routers/console/node_modules`.
Он запускает временный локальный сервер `build/`, открывает только явное превью и
проверяет сайт, каталог, кабинет и Telegram Mini App в обеих темах на ширинах 390 и
1440 px. Отдельный Telegram fixture проверяет safe area и смену темы без подмены
палитры TeaVPN цветами клиента. Снимки и JSON-отчёт находятся в
`screenshots/ascii-terminal/`; они не подтверждают работу живого VPN или оплату.

## Модули

- `components/ascii` и `components/routers`: настоящая геометрия Three.js →
  offscreen WebGL framebuffer → яркость пикселей → символы Canvas 2D.
  Drag/touch, клавиатура, пауза вне экрана, reduced motion и ASCII fallback.
- `pages/HomePage`, `pages/routers`, `pages/TariffsPage`: главная, оба направления,
  каталог и отдельные страницы устройств.
- `config/routerCatalog.ts`: подтверждённые данные роутеров и условия поставки.
  Неизвестные цена, наличие и включённый доступ остаются незаданными.
- `services/api`, `ApiProvider`, `auth`: реальные аккаунты, PKCE Telegram,
  серверный каталог, VPN-профили, оплата и автопродление с кошелька USD.
- `pages/guides`, `content/help`: подключение устройств, роутера и поиск помощи.

MAX/ULTRA — отображаемые названия. Backend ID и действующие суммы не меняются.
В реальном каталоге сейчас есть MAX на 1/3/12 месяцев в KZT. Отсутствующие 6
месяцев и ULTRA не подменяются другим тарифом. Итог оплаты в RUB приходит из
зафиксированной серверной котировки. После открытия платёжной страницы
вернитесь в исходную вкладку; только серверный статус подтверждает оплату.

Физические заказы пока не поддерживаются сервером. Форма доставки создаёт
только неотправленный черновик в памяти вкладки, без списаний и фиктивных ID.
Ручное продление конкретного профиля выполняется через поддержку; существующее
автопродление с баланса USD доступно для поддерживаемых сервером профилей.

Исторические документы `INTEGRATION.md`, `SUPPORT_BOT.md`, `BOT_WELCOME.md`
описывают исходную демонстрационную версию и целевые функции. Текущая реализация
и серверный выпуск описаны в `../docs/WEBSITE_TERMINAL.md`.
