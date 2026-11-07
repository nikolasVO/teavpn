import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import { ArrowRight, Check, QrCode, Server } from "lucide-react";
import { PhoneMockup } from "@/components/common/PhoneMockup";
import { HeroScreen } from "@/components/visuals/HeroScreen";
import { Button } from "@/components/ui/button";

const FACTS = ["iPhone, Android, Windows, macOS", "Ссылка или QR-код", "Продление в Telegram"];

function Orbit() {
  return (
    <svg viewBox="0 0 520 520" className="absolute left-1/2 top-1/2 size-[520px] -translate-x-1/2 -translate-y-1/2 opacity-70" aria-hidden="true">
      <circle cx="260" cy="260" r="200" fill="none" stroke="hsl(var(--primary) / 0.18)" strokeDasharray="2 8" />
      <circle cx="260" cy="260" r="250" fill="none" stroke="hsl(var(--secondary) / 0.14)" />
      <g className="animate-spin-slow" style={{ transformOrigin: "260px 260px" }}>
        <circle cx="460" cy="260" r="4" fill="hsl(var(--primary))" />
        <circle cx="60" cy="260" r="3" fill="hsl(var(--secondary))" />
      </g>
    </svg>
  );
}

function FloatingChip({ icon: Icon, title, text, className }: { icon: typeof QrCode; title: string; text: string; className: string }) {
  return (
    <div className={`glass absolute z-20 hidden w-max items-center gap-3 rounded-2xl px-4 py-3 sm:flex animate-float ${className}`}>
      <span className="grid size-9 place-items-center rounded-xl bg-primary/10 text-primary">
        <Icon className="size-4" />
      </span>
      <span>
        <span className="block text-xs font-bold">{title}</span>
        <span className="block text-[11px] text-muted-foreground">{text}</span>
      </span>
    </div>
  );
}

export function Hero() {
  return (
    <section data-testid="hero-section" className="relative pb-4 pt-28 sm:pb-16 sm:pt-36 lg:pb-28 lg:pt-40">
      <div className="container-x grid items-center gap-14 lg:grid-cols-[1.08fr_0.92fr] lg:gap-10">
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}>
          <p className="eyebrow mb-6">
            <span className="h-px w-6 bg-primary/60" /> TEA PLUS · VIP · Telegram
          </p>
          <h1 data-testid="hero-headline" className="max-w-[14ch] text-[2.2rem] font-extrabold leading-[1.04] tracking-[-0.03em] sm:text-5xl lg:text-[3.1rem] xl:text-[3.5rem]">
            Ваш интернет. <span className="text-gradient">Ваши правила подключения</span>
          </h1>
          <p data-testid="hero-subheadline" className="mt-6 max-w-xl text-base leading-relaxed text-muted-foreground sm:text-lg">
            VPN для ваших устройств — простая настройка, удобные подписки и персональные серверы для тех, кому нужен полный контроль
          </p>
          <div className="mt-9 flex flex-col gap-3 sm:flex-row">
            <Button asChild size="lg" data-testid="hero-connect-button">
              <Link to="/tariffs">
                Подключить VPN <ArrowRight />
              </Link>
            </Button>
            <Button asChild size="lg" variant="secondary" data-testid="hero-vip-button">
              <Link to="/vip">
                <Server /> Выбрать личный сервер
              </Link>
            </Button>
          </div>
          <ul className="mt-9 flex flex-wrap gap-x-6 gap-y-3">
            {FACTS.map((f) => (
              <li key={f} className="flex items-center gap-2 text-sm text-muted-foreground">
                <Check className="size-4 text-primary" strokeWidth={3} /> {f}
              </li>
            ))}
          </ul>
        </motion.div>

        <motion.div
          className="relative flex justify-center pt-2 sm:py-6"
          initial={{ opacity: 0, scale: 0.96 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ duration: 0.8, delay: 0.15, ease: [0.22, 1, 0.36, 1] }}
        >
          <div className="pointer-events-none absolute inset-0 overflow-hidden">
            <Orbit />
          </div>
          <div className="absolute left-1/2 top-1/2 size-72 -translate-x-1/2 -translate-y-1/2 rounded-full bg-primary/20 blur-[90px]" />
          <PhoneMockup testId="hero-phone" className="z-10">
            <HeroScreen />
          </PhoneMockup>
          <FloatingChip icon={QrCode} title="QR-код готов" text="Отсканируйте в приложении" className="right-[calc(50%+128px)] top-28" />
          <FloatingChip icon={Server} title="Личный сервер" text="Свой IP в выбранной стране" className="bottom-24 left-[calc(50%+128px)] [animation-delay:-3s]" />
        </motion.div>
      </div>
    </section>
  );
}
