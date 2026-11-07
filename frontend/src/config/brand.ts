import siteConfig from "./site.config.json";

export const VPN_BRAND = "VPN TEA";

export const BRAND_TAGLINE = "VPN для ваших устройств";

export const CONTACTS = {
  botUsername: "vpn_TEA_bot",
  // Поддержка только через Telegram-бота, email поддержки нет
  supportTelegram: "vpn_tea_support_bot",
} as const;

// Токен бота хранится только на backend — во фронтенде его быть не должно
export const TELEGRAM_BOT_URL = `https://t.me/${CONTACTS.botUsername}`;
export const TELEGRAM_BOT_LOGIN_URL = `${TELEGRAM_BOT_URL}?start=auth`;
export const TELEGRAM_LOGIN_WIDGET_BOT = CONTACTS.botUsername;
// TODO(client): short name Mini App из BotFather (/newapp); пока пусто — ссылки ведут на бота
export const MINI_APP_SHORT_NAME: string = "";
export const TELEGRAM_MINI_APP_URL = MINI_APP_SHORT_NAME ? `${TELEGRAM_BOT_URL}/${MINI_APP_SHORT_NAME}` : TELEGRAM_BOT_URL;
export const SUPPORT_TELEGRAM_URL = `https://t.me/${CONTACTS.supportTelegram}`;

// Единый источник домена: REACT_APP_SITE_URL, иначе текущий preview (site.config.json). Смена — scripts/switch_domain.py
export const SITE_URL: string = (process.env.REACT_APP_SITE_URL || siteConfig.fallbackSiteUrl).replace(/\/+$/, "");
export const MINI_APP_WEB_URL = `${SITE_URL}/tg`;
