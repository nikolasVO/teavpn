import { Download, ExternalLink, FileImage, Film, Palette } from "lucide-react";
import { LogoMark } from "@/components/common/Logo";
import { LimeVersion, SeasonGallery } from "@/components/brand/SeasonGallery";
import { DocsCard } from "@/components/brand/DocsCard";
import { Seo } from "@/components/common/Seo";
import { SectionHeading } from "@/components/common/SectionHeading";
import { Button } from "@/components/ui/button";
import { CONTACTS } from "@/config/brand";

const T = "/brand/telegram";

const ASSETS = [
  { id: "avatar-mp4", file: `${T}/avatar-animated.mp4`, label: "Анимированная аватарка", meta: "MP4 · 800×800 · 4 с · H.264 Main · без звука", icon: Film },
  { id: "avatar-png", file: `${T}/avatar-static.png`, label: "Статичная аватарка", meta: "PNG · 640×640", icon: FileImage },
  { id: "welcome-mp4", file: `${T}/welcome-animation.mp4`, label: "Приветственная анимация", meta: "MP4 · 640×360 · для описания бота и /start", icon: Film },
  { id: "welcome-gif", file: `${T}/welcome-animation.gif`, label: "Приветственная анимация (GIF)", meta: "GIF · 480×270 · запасной вариант", icon: FileImage },
  { id: "logo-svg", file: "/brand/vpn-tea-logo.svg", label: "Логотип", meta: "SVG · вектор", icon: Palette },
  { id: "logo-png", file: "/brand/vpn-tea-logo-512.png", label: "Логотип", meta: "PNG · 512×512", icon: Palette },
];

const BOTFATHER_STEPS = [
  "Откройте @BotFather и отправьте /mybots.",
  `Выберите @${CONTACTS.botUsername} → Edit Bot → Edit Description Picture.`,
  "Скачайте новый лаймовый welcome-animation.mp4 (кнопка «Приветственная анимация» выше).",
  "Загрузите его — он заменит старую бирюзовую картинку над описанием бота до нажатия «Начать». Через Bot API это сделать нельзя.",
];

const DOMAIN_STEPS = [
  "Купите домен и направьте его на сервер фронтенда.",
  "Выполните: python3 /app/scripts/switch_domain.py https://<домен>. Скрипт обновит REACT_APP_SITE_URL, sitemap.xml, robots.txt и PDF.",
  "С флагом --bot (токен в TG_BOT_TOKEN) скрипт обновит и кнопку меню бота на <домен>/tg, а также покажет кнопки приветствия для замены.",
  "Перезапустите фронтенд и укажите домен в @BotFather → Bot Settings → Domain.",
];

const SUPPORT_STEPS = [
  "В @BotFather отправьте /mybots.",
  `Выберите @${CONTACTS.supportTelegram} → Edit Bot → Edit Botpic.`,
  "Загрузите avatar-animated.mp4 — аватарка будет такой же, как у основного бота.",
  "Либо пришлите нам токен бота поддержки — установим аватарку через Bot API. Токен храните только на сервере.",
];

function Preview({ src, poster, title, testId, aspect }: { src: string; poster: string; title: string; testId: string; aspect: string }) {
  return (
    <figure className="glass overflow-hidden rounded-3xl p-3">
      <video data-testid={testId} src={src} poster={poster} autoPlay muted loop playsInline className={`w-full rounded-2xl bg-black object-cover ${aspect}`} />
      <figcaption className="px-2 pb-1 pt-3 text-sm font-semibold">{title}</figcaption>
    </figure>
  );
}

function AssetList() {
  return (
    <ul className="glass divide-y divide-border/50 rounded-3xl">
      {ASSETS.map(({ id, file, label, meta, icon: Icon }) => (
        <li key={id} className="flex items-center justify-between gap-4 p-4">
          <div className="flex min-w-0 items-center gap-3">
            <Icon className="size-5 shrink-0 text-primary" />
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold">{label}</p>
              <p className="text-xs text-muted-foreground">{meta}</p>
            </div>
          </div>
          <Button asChild size="sm" variant="outline" data-testid={`brand-download-${id}`}>
            <a href={file} download><Download /> Скачать</a>
          </Button>
        </li>
      ))}
    </ul>
  );
}

function Steps({ title, steps, testId }: { title: string; steps: string[]; testId: string }) {
  return (
    <div data-testid={testId} className="glass rounded-3xl p-6">
      <h3 className="font-display text-base font-semibold">{title}</h3>
      <ol className="mt-4 space-y-3">
        {steps.map((s, i) => (
          <li key={s} className="flex gap-3 text-sm text-foreground/85">
            <span className="grid size-6 shrink-0 place-items-center rounded-full bg-primary/15 text-xs font-bold text-primary">{i + 1}</span>
            {s}
          </li>
        ))}
      </ol>
    </div>
  );
}

export default function BrandPage() {
  return (
    <>
      <Seo title="Бренд-материалы" path="/brand" description="Логотип и анимации VPN TEA для Telegram-ботов." noindex />
      <section className="brand-page pb-16 pt-28 sm:pt-36">
        <div className="container-x max-w-5xl space-y-12">
          <LogoMark animated className="size-20" />
          <SectionHeading as="h1" testId="brand-title" eyebrow="Бренд" title="Бренд-материалы VPN TEA" description="Аватарки и анимации для Telegram-ботов, логотип в SVG и PNG." />
          <DocsCard />
          <div className="grid gap-5 sm:grid-cols-[1fr_1.6fr]">
            <Preview src={`${T}/avatar-animated.mp4`} poster={`${T}/avatar-static.png`} title="Аватарка бота (лайм, установлена)" testId="brand-preview-avatar" aspect="aspect-square" />
            <Preview src={`${T}/welcome-animation.mp4`} poster={`${T}/welcome-poster.png`} title="Картинка описания и приветствие /start" testId="brand-preview-welcome" aspect="aspect-video" />
          </div>
          <div className="space-y-4">
            <h2 className="font-display text-lg font-semibold">Файлы</h2>
            <AssetList />
          </div>
          <div className="grid gap-5 md:grid-cols-2">
            <Steps testId="brand-steps-description" title={`Картинка описания для @${CONTACTS.botUsername}`} steps={BOTFATHER_STEPS} />
            <Steps testId="brand-steps-support" title={`Аватарка для @${CONTACTS.supportTelegram}`} steps={SUPPORT_STEPS} />
            <Steps testId="brand-steps-domain" title="Смена домена — 1 команда" steps={DOMAIN_STEPS} />
          </div>
          <LimeVersion />
          <SeasonGallery />
          <Button asChild variant="ghost" data-testid="brand-open-botfather">
            <a href="https://t.me/BotFather" target="_blank" rel="noreferrer"><ExternalLink /> Открыть @BotFather</a>
          </Button>
        </div>
      </section>
    </>
  );
}
