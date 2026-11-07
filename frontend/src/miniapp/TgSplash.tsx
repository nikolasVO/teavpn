import { useEffect, useState } from "react";
import { LogoMark, Wordmark } from "@/components/common/Logo";
import { STORAGE_KEYS } from "@/config/app";
import { cn } from "@/lib/utils";

const MIN_MS = 600;
const MAX_MS = 1000;
const FADE_MS = 200;

const shouldShow = (): boolean => {
  try {
    return !sessionStorage.getItem(STORAGE_KEYS.tgSplash);
  } catch {
    return false;
  }
};

// Заставка Mini App: один раз за сессию, скрывается после готовности данных (не раньше MIN_MS, не позже MAX_MS)
export function TgSplash({ ready }: { ready: boolean }) {
  const [visible, setVisible] = useState(shouldShow);
  const [minDone, setMinDone] = useState(false);
  const [leaving, setLeaving] = useState(false);

  useEffect(() => {
    if (!visible) return;
    try {
      sessionStorage.setItem(STORAGE_KEYS.tgSplash, "1");
    } catch {
      /* приватный режим */
    }
    const min = window.setTimeout(() => setMinDone(true), MIN_MS);
    const max = window.setTimeout(() => setLeaving(true), MAX_MS);
    return () => {
      window.clearTimeout(min);
      window.clearTimeout(max);
    };
  }, [visible]);

  useEffect(() => {
    if (minDone && ready) setLeaving(true);
  }, [minDone, ready]);

  useEffect(() => {
    if (!leaving) return;
    const t = window.setTimeout(() => setVisible(false), FADE_MS);
    return () => window.clearTimeout(t);
  }, [leaving]);

  if (!visible) return null;
  return (
    <div
      data-testid="tg-splash"
      role="status"
      aria-label="Загрузка VPN TEA"
      className={cn("tg-splash absolute inset-0 z-[60] grid place-items-center bg-background", leaving && "tg-splash-leave")}
      style={{ paddingTop: "var(--tg-safe-top, env(safe-area-inset-top))", paddingBottom: "var(--tg-safe-bottom, env(safe-area-inset-bottom))" }}
    >
      <div className="flex flex-col items-center gap-4">
        <LogoMark animated className="logo-splash size-24" />
        <Wordmark className="tg-splash-word text-2xl" />
      </div>
    </div>
  );
}
