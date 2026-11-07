import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { Reveal } from "@/components/common/Reveal";
import { SectionHeading } from "@/components/common/SectionHeading";
import { Button } from "@/components/ui/button";
import { StepAppVisual, StepLinkVisual, StepTariffVisual } from "@/components/visuals/StepVisuals";

const STEPS = [
  { title: "Выберите подписку", text: "TEA PLUS на общие серверы или VIP с личным сервером — на удобный срок.", Visual: StepTariffVisual },
  { title: "Получите ссылку или QR-код", text: "Сразу после оформления — в личном кабинете и в Telegram-боте.", Visual: StepLinkVisual },
  { title: "Откройте ее в совместимом приложении", text: "Happ и Hiddify добавляют подписку одной кнопкой, другие — через импорт ссылки.", Visual: StepAppVisual },
];

export function HowToConnect() {
  return (
    <section id="how" data-testid="how-to-connect-section" className="relative py-16 lg:py-24">
      <div className="container-x">
        <div className="flex flex-col justify-between gap-6 md:flex-row md:items-end">
          <SectionHeading eyebrow="3 шага" title="Как подключиться" description="Никаких сложных настроек — весь процесс занимает несколько минут." />
          <Button asChild variant="secondary" data-testid="how-to-connect-guides-link">
            <Link to="/connect">
              Инструкции по устройствам <ArrowRight />
            </Link>
          </Button>
        </div>
        <ol className="relative mt-12 grid gap-5 md:grid-cols-3">
          <div className="absolute left-[16%] right-[16%] top-[100px] hidden h-px bg-gradient-to-r from-primary/0 via-primary/40 to-primary/0 md:block" />
          {STEPS.map(({ title, text, Visual }, i) => (
            <Reveal key={title} delay={i * 0.08}>
              <li data-testid={`how-step-${i + 1}`} className="glass card-hover relative h-full rounded-3xl p-4 sm:p-5">
                <Visual />
                <div className="px-1 pb-2 pt-6">
                  <span className="font-display text-xs font-bold text-primary">Шаг {i + 1}</span>
                  <h3 className="mt-2 text-base font-semibold sm:text-lg">{title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{text}</p>
                </div>
              </li>
            </Reveal>
          ))}
        </ol>
      </div>
    </section>
  );
}
