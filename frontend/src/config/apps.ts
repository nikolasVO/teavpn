import type { ClientApp, InstructionStep, Platform, PlatformInfo } from "@/types";

export const PLATFORMS: PlatformInfo[] = [
  { id: "ios", label: "iPhone / iPad", hint: "iOS и iPadOS", store: "App Store" },
  { id: "android", label: "Android", hint: "Смартфоны и планшеты", store: "Google Play или с официального сайта разработчика" },
  { id: "windows", label: "Windows", hint: "Windows 10 и 11", store: "официального сайта разработчика" },
  { id: "macos", label: "macOS", hint: "MacBook, iMac, Mac mini", store: "App Store или с официального сайта разработчика" },
];

// Только подтверждённые схемы импорта
export const buildHappLink = (url: string): string => `happ://add/${url}`;
export const buildHiddifyLink = (url: string, name: string): string =>
  `hiddify://import/${url}#${encodeURIComponent(name)}`;

export const CLIENT_APPS: ClientApp[] = [
  {
    id: "happ",
    name: "Happ",
    short: "Ha",
    description: "Импорт подписки в одно касание",
    importMethod: "deeplink",
    buildDeepLink: (url) => buildHappLink(url),
    platforms: { ios: "supported", android: "supported", macos: "unconfirmed", windows: "unconfirmed" },
  },
  {
    id: "hiddify",
    name: "Hiddify",
    short: "Hi",
    description: "Кроссплатформенный клиент",
    importMethod: "deeplink",
    buildDeepLink: (url, name) => buildHiddifyLink(url, name),
    platforms: { ios: "supported", android: "supported", windows: "supported", macos: "supported" },
  },
  {
    id: "v2rayng",
    name: "v2rayNG",
    short: "v2",
    description: "Импорт по ссылке или QR-коду",
    importMethod: "manual",
    platforms: { android: "supported" },
  },
  {
    id: "streisand",
    name: "Streisand",
    short: "St",
    description: "Импорт по ссылке или QR-коду",
    importMethod: "manual",
    platforms: { ios: "supported", macos: "unconfirmed" },
  },
  {
    id: "other",
    name: "Другое приложение",
    short: "··",
    description: "Любой клиент с импортом подписки",
    importMethod: "manual",
    platforms: { ios: "supported", android: "supported", windows: "supported", macos: "supported" },
  },
];

export const getPlatform = (id: string | undefined): PlatformInfo | undefined => PLATFORMS.find((p) => p.id === id);

export const getApp = (id: string | undefined): ClientApp | undefined => CLIENT_APPS.find((a) => a.id === id);

export const appsForPlatform = (platform: Platform): ClientApp[] =>
  CLIENT_APPS.filter((a) => a.platforms[platform] !== undefined);

export const buildSteps = (app: ClientApp, platform: PlatformInfo): InstructionStep[] => {
  const install: InstructionStep = {
    title: app.id === "other" ? "Установите совместимое приложение" : `Установите ${app.name}`,
    text:
      app.id === "other"
        ? "Подойдёт клиент, который поддерживает импорт подписки по ссылке или QR-коду."
        : `Скачайте ${app.name} из ${platform.store} и откройте приложение.`,
  };
  const getLink: InstructionStep = {
    title: "Получите ссылку подписки",
    text: "Ссылка и QR-код появляются в личном кабинете и в Telegram-боте после оформления подписки.",
  };
  const connect: InstructionStep = {
    title: "Выберите сервер и подключитесь",
    text: "При первом подключении система попросит разрешение на добавление VPN-конфигурации — подтвердите его.",
  };
  if (app.importMethod === "deeplink") {
    return [
      install,
      getLink,
      {
        title: `Нажмите «Открыть в ${app.name}»`,
        text: `Приложение предложит добавить подписку. Если кнопка не сработала, скопируйте ссылку и добавьте её в ${app.name} вручную.`,
      },
      connect,
    ];
  }
  return [
    install,
    getLink,
    {
      title: "Импортируйте ссылку",
      text: "Скопируйте ссылку или отсканируйте QR-код и добавьте подписку через меню импорта в приложении. Названия пунктов меню зависят от версии приложения.",
    },
    connect,
  ];
};
