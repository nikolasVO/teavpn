export type SeasonId = "default" | "newyear" | "valentine" | "march8" | "spring" | "summer" | "autumn" | "halloween";

export interface Season {
  id: SeasonId;
  title: string;
  /** Даты «ДД.ММ»; null — основной вариант */
  range: { start: string; end: string } | null;
  description: string;
  /** Цвета логотипа сайта, если включён seasonalSiteLogo */
  logo: [string, string, string];
}

/** Автосмена логотипа на сайте по календарю. Выключено по умолчанию. */
export const seasonalSiteLogo = false;

const BASE = "/brand/telegram";

// Порядок = приоритет: праздники раньше сезонов
export const SEASONS: Season[] = [
  { id: "newyear", title: "Новый год", range: { start: "15.12", end: "14.01" }, description: "Чашка в снегу, гирлянда и падающие снежинки", logo: ["#22d3ee", "#93c5fd", "#a78bfa"] },
  { id: "valentine", title: "14 февраля", range: { start: "07.02", end: "15.02" }, description: "Пар складывается в сердечки", logo: ["#fb7185", "#f472b6", "#c084fc"] },
  { id: "march8", title: "8 марта", range: { start: "01.03", end: "09.03" }, description: "Веточка мимозы рядом с чашкой", logo: ["#f9a8d4", "#f472b6", "#a78bfa"] },
  { id: "halloween", title: "Хэллоуин", range: { start: "20.10", end: "01.11" }, description: "Тыквенная чашка с хитрой улыбкой и фиолетовое свечение", logo: ["#fdba74", "#f97316", "#a855f7"] },
  { id: "spring", title: "Весна", range: { start: "10.03", end: "31.05" }, description: "Зелёный чайный лист и свежие мятные тона", logo: ["#bef264", "#34d399", "#2dd4bf"] },
  { id: "summer", title: "Лето", range: { start: "01.06", end: "31.08" }, description: "Холодный чай со льдом и долькой лимона", logo: ["#22d3ee", "#2dd4bf", "#fde047"] },
  { id: "autumn", title: "Осень", range: { start: "01.09", end: "30.11" }, description: "Падающие кленовые листья и янтарные акценты", logo: ["#fcd34d", "#f59e0b", "#ea580c"] },
  { id: "default", title: "Основной", range: null, description: "Фирменная лаймовая чашка VPN TEA — в остальное время", logo: ["#baf57b", "#baf57b", "#baf57b"] },
];

export const seasonAssets = (id: SeasonId) => {
  const dir = id === "default" ? BASE : `${BASE}/seasons/${id}`;
  return {
    avatarMp4: `${dir}/avatar-animated.mp4`,
    avatarPng: `${dir}/avatar-static.png`,
    welcomeMp4: `${dir}/welcome-animation.mp4`,
    poster: `${dir}/welcome-poster.png`,
  };
};

const toKey = (ddmm: string) => {
  const [d, m] = ddmm.split(".").map(Number);
  return m * 100 + d;
};

const inRange = (key: number, { start, end }: { start: string; end: string }) => {
  const s = toKey(start);
  const e = toKey(end);
  return s <= e ? key >= s && key <= e : key >= s || key <= e;
};

export function seasonFor(date = new Date()): Season {
  const key = (date.getMonth() + 1) * 100 + date.getDate();
  return SEASONS.find((s) => s.range && inRange(key, s.range)) ?? SEASONS[SEASONS.length - 1];
}
