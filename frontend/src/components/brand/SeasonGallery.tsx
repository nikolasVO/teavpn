import { CalendarDays, Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import { SEASONS, seasonAssets, seasonFor, type Season } from "@/config/seasons";
import { cn } from "@/lib/utils";

type Assets = ReturnType<typeof seasonAssets>;

function SeasonCard({ season, current, assets, note, badge }: { season: Season; current: boolean; assets?: Assets; note?: string; badge?: string }) {
  const a = assets ?? seasonAssets(season.id);
  const files = [
    { id: "avatar-mp4", href: a.avatarMp4, label: "Аватар MP4" },
    { id: "avatar-png", href: a.avatarPng, label: "PNG 640" },
    { id: "welcome-mp4", href: a.welcomeMp4, label: "Приветствие MP4" },
  ];
  return (
    <article data-testid={`season-card-${season.id}`} className={cn("glass flex flex-col overflow-hidden rounded-3xl p-3", current && "ring-2 ring-primary/60")}>
      <div className="grid grid-cols-[1fr_1.78fr] gap-2">
        <video src={a.avatarMp4} poster={a.avatarPng} autoPlay muted loop playsInline preload="none" className="aspect-square w-full rounded-full bg-black object-cover" data-testid={`season-preview-avatar-${season.id}`} />
        <video src={a.welcomeMp4} poster={a.poster} autoPlay muted loop playsInline preload="none" className="aspect-video w-full self-center rounded-xl bg-black object-cover" data-testid={`season-preview-welcome-${season.id}`} />
      </div>
      <div className="flex flex-1 flex-col px-2 pb-1 pt-4">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="font-display text-base font-semibold">{season.title}</h3>
          {current && <span data-testid={`season-current-${season.id}`} className="rounded-full bg-primary/15 px-2 py-0.5 text-[11px] font-bold text-primary">{badge ?? "Сейчас по календарю"}</span>}
        </div>
        <p data-testid={`season-range-${season.id}`} className="mt-1 inline-flex items-center gap-1.5 text-xs text-muted-foreground">
          <CalendarDays className="size-3.5" /> {note ?? (season.range ? `${season.range.start}–${season.range.end}` : season.id === "default" ? "В остальное время" : "По решению клиента")}
        </p>
        <p className="mt-2 text-sm text-foreground/80">{season.description}</p>
        <div className="mt-4 flex flex-wrap gap-2">
          {files.map((f) => (
            <Button key={f.id} asChild size="sm" variant="outline" data-testid={`season-download-${season.id}-${f.id}`}>
              <a href={f.href} download={`vpn-tea-${season.id}-${f.href.split("/").pop()}`}><Download /> {f.label}</a>
            </Button>
          ))}
        </div>
      </div>
    </article>
  );
}

const PREV = "/brand/telegram/previous";

export function LimeVersion() {
  const lime = { id: "lime", title: "Основная (лайм)", range: null, description: "Тёмная чашка на лаймовой плитке, как в новом дизайне. Установлена у бота как анимированная аватарка", logo: ["#baf57b", "#baf57b", "#baf57b"] } as unknown as Season;
  const prev = { id: "previous", title: "Предыдущая версия", range: null, description: "Бирюзово-фиолетовая чашка на тёмном фоне. Использовалась до ноября 2026, хранится для истории", logo: ["#22d3ee", "#2dd4bf", "#a78bfa"] } as unknown as Season;
  const prevAssets = { avatarMp4: `${PREV}/avatar-animated.mp4`, avatarPng: `${PREV}/avatar-static.png`, welcomeMp4: `${PREV}/welcome-animation.mp4`, poster: `${PREV}/welcome-poster.png` };
  return (
    <div data-testid="brand-lime-version" className="space-y-4">
      <h2 className="text-lg font-semibold">Версии логотипа бота</h2>
      <div className="grid gap-5 md:grid-cols-2">
        <SeasonCard season={lime} current badge="Установлена" assets={seasonAssets("default")} note="Сейчас у @oficialteavpnbot" />
        <SeasonCard season={prev} current={false} assets={prevAssets} note="Архив" />
      </div>
    </div>
  );
}

export function SeasonGallery() {
  const current = seasonFor().id;
  return (
    <div data-testid="season-gallery" className="space-y-4">
      <h2 className="font-display text-lg font-semibold">Сезонные аватарки</h2>
      <p className="max-w-2xl text-sm text-muted-foreground">
        Сейчас у бота стоит основная лаймовая аватарка. Сезонные варианты в том же лаймовом стиле можно ставить вручную в @BotFather или скриптом <code className="rounded bg-muted px-1.5 py-0.5 text-xs">tg_set_avatar.py</code> по расписанию. Подробности — в BOT_WELCOME.md.
      </p>
      <div className="grid gap-5 md:grid-cols-2">
        {SEASONS.map((s) => <SeasonCard key={s.id} season={s} current={s.id === current} />)}
      </div>
    </div>
  );
}
