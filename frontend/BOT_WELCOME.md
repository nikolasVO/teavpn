# VPN TEA — приветствие /start для @vpn_TEA_bot

Готовый сценарий для команды, которая ведёт сервер бота. Наш фронтенд **не** ставит вебхук, **не** запускает polling и **не** хранит токен. Токен бота лежит только в окружении вашего backend (например, `BOT_TOKEN`). Его нельзя класть в код, во фронтенд и в документацию.

## Файлы

| Файл | Назначение |
|---|---|
| `/brand/telegram/welcome-animation.mp4` | 640×360, H.264, без звука. Подходит для `sendAnimation` на /start и для Description Picture в @BotFather |
| `/brand/telegram/welcome-animation.gif` | Запасной вариант, 480×270 |
| `/brand/telegram/avatar-animated.mp4` | 800×800, H.264 Main, 4 с — **основная лаймовая** аватарка (установлена у @vpn_TEA_bot) |
| `/brand/telegram/previous/…` | Предыдущая (бирюзовая) версия аватарки и приветствия — только для истории |
| `/brand/telegram/avatar-static.png` | 640×640, статичная аватарка |

Все файлы можно скачать на странице `<domain>/brand`.

Совет: при первой отправке сохраните `file_id` из ответа (`message.animation.file_id`) и дальше отправляйте его вместо загрузки файла.

## Текст (caption, HTML parse_mode не нужен)

```
🍵 Добро пожаловать в VPN TEA!

Привет, {first_name}!

VPN TEA — ваша чашка спокойствия в интернете.

✨ Что мы предлагаем:
• Быстрое и стабильное VPN-соединение
• Серверы в разных локациях на выбор
• Простая настройка за пару минут
• Поддержка ежедневно 10:00–22:00 МСК

Нажмите кнопку ниже, чтобы начать 👇
```

`{first_name}` — это `message.from.first_name`. Если вы используете parse_mode, экранируйте имя.

## Клавиатура

| Кнопка | Тип | Адрес |
|---|---|---|
| 🍵 Открыть VPN TEA | `web_app` | `<domain>/tg` |
| 💳 Тарифы | `web_app` | `<domain>/tg/buy` |
| 📖 Инструкция | `web_app` | `<domain>/tg/help` (или `url` → `<domain>/connect`) |
| 💬 Поддержка | `url` | `https://t.me/vpn_tea_support_bot?start=sup_kb_std` |
| 🌐 Сайт | `url` | `<domain>` |

Кнопки `web_app` работают только в личном чате с ботом. Для групп используйте `url`.

## aiogram 3

```python
import os
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup,
                           Message, WebAppInfo)

DOMAIN = os.environ["PUBLIC_DOMAIN"]          # например https://vpntea.ru (без / в конце)
WELCOME_FILE_ID = os.environ.get("WELCOME_FILE_ID")  # заполните после первой отправки

CAPTION = (
    "🍵 Добро пожаловать в VPN TEA!\n\n"
    "Привет, {first_name}!\n\n"
    "VPN TEA — ваша чашка спокойствия в интернете.\n\n"
    "✨ Что мы предлагаем:\n"
    "• Быстрое и стабильное VPN-соединение\n"
    "• Серверы в разных локациях на выбор\n"
    "• Простая настройка за пару минут\n"
    "• Поддержка ежедневно 10:00–22:00 МСК\n\n"
    "Нажмите кнопку ниже, чтобы начать 👇"
)


def welcome_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🍵 Открыть VPN TEA", web_app=WebAppInfo(url=f"{DOMAIN}/tg"))],
        [InlineKeyboardButton(text="💳 Тарифы", web_app=WebAppInfo(url=f"{DOMAIN}/tg/buy")),
         InlineKeyboardButton(text="📖 Инструкция", web_app=WebAppInfo(url=f"{DOMAIN}/tg/help"))],
        [InlineKeyboardButton(text="💬 Поддержка", url="https://t.me/vpn_tea_support_bot?start=sup_kb_std"),
         InlineKeyboardButton(text="🌐 Сайт", url=DOMAIN)],
    ])


dp = Dispatcher()


@dp.message(CommandStart(), F.chat.type == "private")
async def start(message: Message) -> None:
    # Payload /start=auth (вход на сайте) обрабатывайте отдельным хендлером до этого.
    animation = WELCOME_FILE_ID or FSInputFile("welcome-animation.mp4")
    sent = await message.answer_animation(
        animation=animation,
        caption=CAPTION.format(first_name=message.from_user.first_name),
        reply_markup=welcome_kb(),
    )
    if not WELCOME_FILE_ID:
        print("WELCOME_FILE_ID =", sent.animation.file_id)  # сохраните в env


async def main() -> None:
    bot = Bot(os.environ["BOT_TOKEN"])  # токен только из окружения сервера
    await dp.start_polling(bot)        # или ваш вебхук
```

## Сырой Bot API (`sendAnimation`)

`POST https://api.telegram.org/bot<BOT_TOKEN>/sendAnimation`

```json
{
  "chat_id": 123456789,
  "animation": "<file_id или https://<domain>/brand/telegram/welcome-animation.mp4>",
  "caption": "🍵 Добро пожаловать в VPN TEA!\n\nПривет, Анна!\n\nVPN TEA — ваша чашка спокойствия в интернете.\n\n✨ Что мы предлагаем:\n• Быстрое и стабильное VPN-соединение\n• Серверы в разных локациях на выбор\n• Простая настройка за пару минут\n• Поддержка ежедневно 10:00–22:00 МСК\n\nНажмите кнопку ниже, чтобы начать 👇",
  "reply_markup": {
    "inline_keyboard": [
      [{ "text": "🍵 Открыть VPN TEA", "web_app": { "url": "https://<domain>/tg" } }],
      [
        { "text": "💳 Тарифы", "web_app": { "url": "https://<domain>/tg/buy" } },
        { "text": "📖 Инструкция", "web_app": { "url": "https://<domain>/tg/help" } }
      ],
      [
        { "text": "💬 Поддержка", "url": "https://t.me/vpn_tea_support_bot?start=sup_kb_std" },
        { "text": "🌐 Сайт", "url": "https://<domain>" }
      ]
    ]
  }
}
```

## Что уже настроено через Bot API (разово)

- Анимированная аватарка (`setMyProfilePhoto`, `avatar-animated.mp4`) — с ноября 2026 лаймовая (`{"ok": true, "result": true}`).
- Имя `VPN TEA`, короткое описание и описание (`setMyName`, `setMyShortDescription`, `setMyDescription`).
- Кнопка меню `setChatMenuButton` → `web_app` «Открыть» → `https://vpn-vip-hub.preview.emergentagent.com/tg` (проверено через `getChatMenuButton`).
- Команды (`setMyCommands`) мы **не** трогали: на момент настройки список был пуст. Это зона вашей команды.
- Картинку описания (Description Picture) через Bot API поставить нельзя. Загрузите новый лаймовый `welcome-animation.mp4` в @BotFather → /mybots → @vpn_TEA_bot → Edit Bot → Edit Description Picture. Он заменит старую бирюзовую картинку.

## Сезонные аватарки

Варианты: `default` (основной, лайм), `previous` (старый бирюзовый), `newyear`, `valentine`, `march8`, `spring`, `summer`, `autumn`, `halloween`. Файлы лежат в `public/brand/telegram/seasons/<season>/`: `avatar-animated.mp4`, `avatar-static.png`, `welcome-animation.mp4`. Все сезонные варианты перерисованы в лаймовом стиле. Основной вариант — в `public/brand/telegram/`. Превью и скачивание — на странице `<domain>/brand`.

Рекомендуемые даты (те же, что в `frontend/src/config/seasons.ts`; праздники важнее сезонов):

| Вариант | Даты |
|---|---|
| Новый год (`newyear`) | 15.12–14.01 |
| 14 февраля (`valentine`) | 07.02–15.02 |
| 8 марта (`march8`) | 01.03–09.03 |
| Хэллоуин (`halloween`) | 20.10–01.11 |
| Весна (`spring`) | 10.03–31.05 |
| Лето (`summer`) | 01.06–31.08 |
| Осень (`autumn`) | 01.09–30.11 |
| Основной (`default`) | в остальное время |

Видео-аватарки подготовлены под требования Telegram: H.264 Main, yuv420p, 800×800, 30 fps (CFR), 4 с, без звука, `+faststart`, до 0,6 МБ.

### Скрипт `scripts/tg_set_avatar.py`

```bash
# проверка без запроса к Telegram
python3 scripts/tg_set_avatar.py auto --dry-run
# поставить конкретный вариант
TG_BOT_TOKEN="$BOT_TOKEN" python3 scripts/tg_set_avatar.py newyear
# вернуть основной
TG_BOT_TOKEN="$BOT_TOKEN" python3 scripts/tg_set_avatar.py default
# по календарю (Europe/Moscow)
TG_BOT_TOKEN="$BOT_TOKEN" python3 scripts/tg_set_avatar.py auto
```

Скрипт вызывает `setMyProfilePhoto` с `InputProfilePhotoAnimated` (multipart, `attach://avatar`, `main_frame_timestamp` из `seasons/manifest.json`). Токен берётся только из переменной окружения и нигде не сохраняется. Если файлы лежат в другом месте, путь задаётся через `BRAND_ASSETS_DIR`.

### Автоматизация (cron)

Раз в день в 00:05 по Москве. Telegram не запрещает повторную установку того же файла, но лучше ставить аватарку только при смене сезона:

```cron
CRON_TZ=Europe/Moscow
5 0 * * * cd /srv/vpn-tea && . ./.bot.env && S=$(python3 scripts/tg_set_avatar.py auto --dry-run | python3 -c "import sys,json;print(json.load(sys.stdin)['season'])") && [ "$S" != "$(cat .avatar_season 2>/dev/null)" ] && TG_BOT_TOKEN="$BOT_TOKEN" python3 scripts/tg_set_avatar.py "$S" && echo "$S" > .avatar_season
```

`.bot.env` хранит `BOT_TOKEN` на сервере и не попадает в репозиторий.

### Вручную через @BotFather

/mybots → @vpn_TEA_bot → Edit Bot → Edit Botpic → загрузите `avatar-animated.mp4` нужного сезона.

Анимация видна в профиле бота в приложениях Telegram. В списке чатов и в `getUserProfilePhotos` отображается статичный кадр — так и должно быть.

## ⚠️ После деплоя на production-домен

Preview-адрес `https://vpn-vip-hub.preview.emergentagent.com` временный. После деплоя:

Одна команда: `TG_BOT_TOKEN=... python3 /app/scripts/switch_domain.py https://<prod-domain> --bot`. Скрипт обновит `.env`, sitemap и robots, кнопку меню и PDF, а также напечатает кнопки приветствия для замены. Вручную:

1. Замените `<domain>` / `PUBLIC_DOMAIN` во всех кнопках на production-домен.
2. Обновите кнопку меню: `setChatMenuButton` с `web_app.url = https://<prod-domain>/tg`, или через @BotFather.
3. Укажите домен в @BotFather → Bot Settings → Domain (для Login Widget). Если используете Mini App short name, укажите его и в `MINI_APP_SHORT_NAME` во фронтенде.
