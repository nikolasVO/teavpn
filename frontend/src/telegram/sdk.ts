import type { HapticImpact, HapticNotification, InvoiceStatus, TgSafeAreaInset, TgThemeParams, TgWebApp, TgWebAppUser } from "./types";

const SDK_URL = "https://telegram.org/js/telegram-web-app.js";
let loading: Promise<TgWebApp | null> | null = null;

const webApp = (): TgWebApp | null => window.Telegram?.WebApp ?? null;

// Загружает SDK лениво (только на /tg). В обычном браузере резолвится, но isInTelegram() вернёт false
export function loadTelegramSdk(): Promise<TgWebApp | null> {
  if (webApp()) return Promise.resolve(webApp());
  if (!loading) {
    loading = new Promise((resolve) => {
      const s = document.createElement("script");
      s.src = SDK_URL;
      s.async = true;
      const timeout = window.setTimeout(() => resolve(null), 12000);
      s.onload = () => { window.clearTimeout(timeout); resolve(webApp()); };
      s.onerror = () => { window.clearTimeout(timeout); resolve(null); };
      document.head.appendChild(s);
    });
  }
  return loading;
}

const ZERO: TgSafeAreaInset = { top: 0, bottom: 0, left: 0, right: 0 };

export const telegram = {
  isInTelegram(): boolean {
    return !!webApp()?.initData;
  },
  get initData(): string {
    return webApp()?.initData ?? "";
  },
  get user(): TgWebAppUser | undefined {
    return webApp()?.initDataUnsafe.user;
  },
  get colorScheme(): "light" | "dark" | undefined {
    return this.isInTelegram() ? webApp()?.colorScheme : undefined;
  },
  get themeParams(): TgThemeParams {
    return this.isInTelegram() ? webApp()?.themeParams ?? {} : {};
  },
  get safeArea(): { safe: TgSafeAreaInset; content: TgSafeAreaInset } {
    const w = webApp();
    return { safe: w?.safeAreaInset ?? ZERO, content: w?.contentSafeAreaInset ?? ZERO };
  },
  ready(): void {
    if (this.isInTelegram()) webApp()?.ready();
  },
  expand(): void {
    if (this.isInTelegram()) webApp()?.expand();
  },
  close(): void {
    if (this.isInTelegram()) webApp()?.close();
  },
  onEvent(event: "themeChanged" | "safeAreaChanged" | "contentSafeAreaChanged" | "viewportChanged", cb: () => void): () => void {
    const w = webApp();
    if (!this.isInTelegram() || !w) return () => undefined;
    w.onEvent(event, cb);
    return () => w.offEvent(event, cb);
  },
  mainButton: {
    show(text: string, onClick: () => void): () => void {
      const w = webApp();
      if (!telegram.isInTelegram() || !w) return () => undefined;
      w.MainButton.setText(text).show().enable().onClick(onClick);
      return () => w.MainButton.offClick(onClick).hide();
    },
  },
  backButton: {
    show(onClick: () => void): () => void {
      const w = webApp();
      if (!telegram.isInTelegram() || !w) return () => undefined;
      w.BackButton.show().onClick(onClick);
      return () => w.BackButton.offClick(onClick).hide();
    },
  },
  haptic: {
    impact(style: HapticImpact = "light"): void {
      if (telegram.isInTelegram()) webApp()?.HapticFeedback.impactOccurred(style);
    },
    notification(type: HapticNotification): void {
      if (telegram.isInTelegram()) webApp()?.HapticFeedback.notificationOccurred(type);
    },
  },
  showAlert(message: string): Promise<void> {
    const w = webApp();
    if (!this.isInTelegram() || !w) {
      window.alert(message);
      return Promise.resolve();
    }
    return new Promise((r) => w.showAlert(message, () => r()));
  },
  showConfirm(message: string): Promise<boolean> {
    const w = webApp();
    if (!this.isInTelegram() || !w) return Promise.resolve(window.confirm(message));
    return new Promise((r) => w.showConfirm(message, (ok) => r(ok)));
  },
  openLink(url: string): void {
    const w = webApp();
    if (this.isInTelegram() && w) w.openLink(url);
    else window.open(url, "_blank", "noopener,noreferrer");
  },
  openTelegramLink(url: string): void {
    const w = webApp();
    if (this.isInTelegram() && w) w.openTelegramLink(url);
    else window.open(url, "_blank", "noopener,noreferrer");
  },
  // Вне Telegram счёт открыть нельзя — вызывающий код показывает демо-счёт
  openInvoice(url: string): Promise<InvoiceStatus> {
    const w = webApp();
    if (!this.isInTelegram() || !w) return Promise.resolve("failed");
    return new Promise((r) => w.openInvoice(url, (status) => r(status)));
  },
};

export type TelegramWrapper = typeof telegram;
