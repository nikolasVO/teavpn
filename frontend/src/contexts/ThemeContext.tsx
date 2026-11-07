import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { STORAGE_KEYS } from "@/config/app";
import { telegram } from "@/telegram";

export type Theme = "dark" | "light";
export type ThemePref = Theme | "system";

interface ThemeContextValue {
  /** Итоговая тема */
  theme: Theme;
  /** Выбор пользователя: светлая / тёмная / как в системе */
  preference: ThemePref;
  setPreference: (p: ThemePref) => void;
  setTheme: (t: Theme) => void;
  toggleTheme: () => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

const readPref = (): ThemePref => {
  const v = localStorage.getItem(STORAGE_KEYS.theme);
  return v === "light" || v === "dark" ? v : "system";
};

// В Telegram «как в системе» = colorScheme Telegram, иначе prefers-color-scheme
const systemTheme = (): Theme => {
  if (window.location.pathname.startsWith("/tg") && telegram.isInTelegram()) return telegram.colorScheme === "light" ? "light" : "dark";
  return window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark";
};

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [preference, setPreference] = useState<ThemePref>(readPref);
  const [system, setSystem] = useState<Theme>(systemTheme);
  const theme: Theme = preference === "system" ? system : preference;

  useEffect(() => {
    const mq = window.matchMedia?.("(prefers-color-scheme: light)");
    const update = () => setSystem(systemTheme());
    mq?.addEventListener?.("change", update);
    const off = telegram.onEvent("themeChanged", update);
    return () => {
      mq?.removeEventListener?.("change", update);
      off();
    };
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle("dark", theme === "dark");
    root.style.colorScheme = theme;
  }, [theme]);

  useEffect(() => {
    localStorage.setItem(STORAGE_KEYS.theme, preference);
  }, [preference]);

  const setTheme = useCallback((t: Theme) => setPreference(t), []);
  const toggleTheme = useCallback(() => setPreference(theme === "dark" ? "light" : "dark"), [theme]);
  const value = useMemo(() => ({ theme, preference, setPreference, setTheme, toggleTheme }), [theme, preference, setTheme, toggleTheme]);

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export const useTheme = (): ThemeContextValue => {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside ThemeProvider");
  return ctx;
};
