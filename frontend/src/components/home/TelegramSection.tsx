import { Link } from "react-router-dom";
import { BellRing, CalendarClock, Send, Smartphone } from "lucide-react";
import { PhoneMockup } from "@/components/common/PhoneMockup";
import { Reveal } from "@/components/common/Reveal";
import { TelegramScreen } from "@/components/visuals/TelegramScreen";
import { Button } from "@/components/ui/button";
import { TELEGRAM_MINI_APP_URL } from "@/config/brand";

const POINTS = [
  { icon: CalendarClock, text: "Срок подписки и дата окончания всегда под рукой" },
  { icon: Smartphone, text: "Список подключённых устройств и ссылка подписки" },
  { icon: BellRing, text: "Напоминание о продлении заранее" },
];

export function TelegramSection() {
  return (
    <section data-testid="telegram-section" className="relative py-16 lg:py-24">
      <div className="container-x">
        <div className="glass relative overflow-hidden rounded-[2rem] p-6 sm:p-10 lg:p-14">
          <div className="absolute -right-24 -top-24 size-80 rounded-full bg-secondary/20 blur-[100px]" />
          <div className="relative grid items-center gap-12 lg:grid-cols-[1fr_auto] lg:gap-16">
            <Reveal>
              <p className="eyebrow mb-4">
                <span className="h-px w-6 bg-primary/60" /> Telegram
              </p>
              <h2 data-testid="telegram-headline" className="text-2xl font-bold leading-tight tracking-tight sm:text-3xl lg:text-4xl">
                Весь ваш VPN прямо в Telegram
              </h2>
              <p data-testid="telegram-text" className="mt-4 max-w-lg text-sm leading-relaxed text-muted-foreground sm:text-base">
                Проверяйте срок подписки, управляйте подключениями и продлевайте доступ в привычном интерфейсе
              </p>
              <ul className="mt-8 space-y-4">
                {POINTS.map(({ icon: Icon, text }) => (
                  <li key={text} className="flex items-center gap-3 text-sm">
                    <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-primary/10 text-primary">
                      <Icon className="size-4" />
                    </span>
                    {text}
                  </li>
                ))}
              </ul>
              <div className="mt-10 flex flex-col gap-3 sm:flex-row">
                <Button asChild size="lg" className="w-full sm:w-auto" data-testid="telegram-open-button">
                  <a href={TELEGRAM_MINI_APP_URL} target="_blank" rel="noreferrer">
                    <Send /> Открыть в Telegram
                  </a>
                </Button>
                <Button asChild size="lg" variant="secondary" className="w-full sm:w-auto" data-testid="telegram-demo-miniapp-link">
                  <Link to="/tg">Открыть демо Mini App</Link>
                </Button>
              </div>
            </Reveal>
            <div className="flex justify-center">
              <PhoneMockup testId="telegram-phone" className="rotate-[3deg] transition-transform duration-500 hover:rotate-0">
                <TelegramScreen />
              </PhoneMockup>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
