import { useEffect, useState } from "react";
import { telegram, loadTelegramSdk } from "./sdk";
import type { TgThemeParams } from "./types";

const hexToHsl = (hex: string): string | null => {
  const m = /^#?([\da-f]{2})([\da-f]{2})([\da-f]{2})$/i.exec(hex);
  if (!m) return null;
  const [r, g, b] = [m[1], m[2], m[3]].map((x) => parseInt(x, 16) / 255);
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const l = (max + min) / 2;
  let h = 0;
  let s = 0;
  if (max !== min) {
    const d = max - min;
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
    h *= 60;
  }
  return `${Math.round(h)} ${Math.round(s * 100)}% ${Math.round(l * 100)}%`;
};

const THEME_MAP: [keyof TgThemeParams, string[]][] = [
  ["bg_color", ["--background"]],
  ["text_color", ["--foreground", "--card-foreground"]],
  ["hint_color", ["--muted-foreground"]],
  ["button_color", ["--primary", "--ring"]],
  ["button_text_color", ["--primary-foreground"]],
  ["secondary_bg_color", ["--card", "--muted"]],
];

const applyTelegramTheme = (root: HTMLElement) => {
  root.classList.toggle("dark", telegram.colorScheme === "dark");
  const params = telegram.themeParams;
  THEME_MAP.forEach(([key, vars]) => {
    const hsl = params[key] ? hexToHsl(params[key] as string) : null;
    if (hsl) vars.forEach((v) => root.style.setProperty(v, hsl));
  });
};

const applySafeArea = (root: HTMLElement) => {
  const { safe, content } = telegram.safeArea;
  root.style.setProperty("--tg-safe-top", `${safe.top + content.top}px`);
  root.style.setProperty("--tg-safe-bottom", `${safe.bottom + content.bottom}px`);
};

// Инициализация Mini App: загрузка SDK, ready/expand, тема и safe area из Telegram
export function useTelegramInit(): { ready: boolean; inTelegram: boolean } {
  const [state, setState] = useState({ ready: false, inTelegram: false });

  useEffect(() => {
    let cleanups: (() => void)[] = [];
    const root = document.documentElement;
    loadTelegramSdk().then(() => {
      const inTelegram = telegram.isInTelegram();
      if (inTelegram) {
        telegram.ready();
        telegram.expand();
        applyTelegramTheme(root);
        applySafeArea(root);
        cleanups = [
          telegram.onEvent("themeChanged", () => applyTelegramTheme(root)),
          telegram.onEvent("safeAreaChanged", () => applySafeArea(root)),
          telegram.onEvent("contentSafeAreaChanged", () => applySafeArea(root)),
        ];
      }
      setState({ ready: true, inTelegram });
    });
    return () => {
      cleanups.forEach((c) => c());
      THEME_MAP.forEach(([, vars]) => vars.forEach((v) => root.style.removeProperty(v)));
    };
  }, []);

  return state;
}

export function useTelegramBackButton(visible: boolean, onBack: () => void): void {
  useEffect(() => (visible ? telegram.backButton.show(onBack) : undefined), [visible, onBack]);
}

export function useTelegramMainButton(text: string | null, onClick: () => void): void {
  useEffect(() => (text ? telegram.mainButton.show(text, onClick) : undefined), [text, onClick]);
}
