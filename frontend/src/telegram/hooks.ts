import { useEffect, useState } from "react";
import { telegram, loadTelegramSdk } from "./sdk";

// Telegram selects the theme variant; TeaVPN keeps its accessible brand tokens.
const applyTelegramTheme = (root: HTMLElement) => {
  const dark = telegram.colorScheme === "dark";
  root.classList.toggle("dark", dark);
  root.style.colorScheme = dark ? "dark" : "light";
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
    let alive = true;
    let cleanups: (() => void)[] = [];
    const root = document.documentElement;
    loadTelegramSdk().then(() => {
      if (!alive) return;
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
      alive = false;
      cleanups.forEach((c) => c());
      root.style.removeProperty("--tg-safe-top");
      root.style.removeProperty("--tg-safe-bottom");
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
