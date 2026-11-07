import { Link } from "react-router-dom";
import { ArrowRight, Server } from "lucide-react";
import { ComparisonTable } from "@/components/common/ComparisonTable";
import { FaqAccordion } from "@/components/common/FaqAccordion";
import { LogoMark } from "@/components/common/Logo";
import { SectionHeading } from "@/components/common/SectionHeading";
import { Button } from "@/components/ui/button";
import { SUPPORT_TELEGRAM_URL } from "@/config/brand";

export function ComparisonSection() {
  return (
    <section data-testid="comparison-section" className="relative py-16 lg:py-24">
      <div className="container-x grid gap-10 lg:grid-cols-[0.8fr_1.2fr] lg:gap-16">
        <SectionHeading
          className="lg:sticky lg:top-28 lg:self-start"
          eyebrow="Сравнение"
          title="TEA PLUS или VIP?"
          description="TEA PLUS подходит большинству задач. VIP — для тех, кому важен собственный сервер, свой IP и расширенные опции."
        />
        <ComparisonTable />
      </div>
    </section>
  );
}

export function FaqSection() {
  return (
    <section id="faq" data-testid="faq-section" className="relative scroll-mt-24 py-16 lg:py-24">
      <div className="container-x grid gap-10 lg:grid-cols-[0.8fr_1.2fr] lg:gap-16">
        <div className="lg:sticky lg:top-28 lg:self-start">
          <SectionHeading eyebrow="FAQ" title="Частые вопросы" description="Не нашли ответ? Напишите в поддержку — поможем с настройкой." />
          <div className="mt-8 flex flex-wrap gap-3">
            <Button asChild variant="secondary" data-testid="faq-support-link">
              <a href={SUPPORT_TELEGRAM_URL} target="_blank" rel="noreferrer">Написать в поддержку</a>
            </Button>
            <Button asChild variant="outline" data-testid="faq-help-link">
              <Link to="/help">База знаний</Link>
            </Button>
          </div>
        </div>
        <FaqAccordion />
      </div>
    </section>
  );
}

export function FinalCta() {
  return (
    <section data-testid="final-cta-section" className="relative py-16 lg:py-24">
      <div className="container-x">
        <div className="relative overflow-hidden rounded-[2rem] border border-primary/25 bg-card p-8 sm:p-12 lg:p-16">
          <div className="absolute -left-20 -top-20 size-80 rounded-full bg-primary/20 blur-[100px]" />
          <div className="absolute -bottom-24 right-0 size-80 rounded-full bg-secondary/20 blur-[100px]" />
          <LogoMark className="absolute -right-10 top-1/2 hidden size-72 -translate-y-1/2 opacity-[0.07] lg:block" />
          <div className="relative max-w-2xl">
            <h2 className="text-2xl font-bold leading-tight tracking-tight sm:text-3xl lg:text-4xl">Подключитесь за несколько минут</h2>
            <p className="mt-4 text-sm leading-relaxed text-muted-foreground sm:text-base">
              Выберите подписку, получите ссылку и добавьте её в приложение. Если понадобится помощь — поддержка рядом.
            </p>
            <div className="mt-9 flex flex-col gap-3 sm:flex-row">
              <Button asChild size="lg" data-testid="final-cta-connect-button">
                <Link to="/tariffs">
                  Подключить VPN <ArrowRight />
                </Link>
              </Button>
              <Button asChild size="lg" variant="secondary" data-testid="final-cta-vip-button">
                <Link to="/vip">
                  <Server /> Выбрать личный сервер
                </Link>
              </Button>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
