import { Clock3, Layers, MapPin, Server } from "lucide-react";
import { Reveal } from "@/components/common/Reveal";
import { SectionHeading } from "@/components/common/SectionHeading";
import { STANDARD_LOCATIONS } from "@/config/pricing";
import { CLIENT_APPS } from "@/config/apps";

const apps = CLIENT_APPS.filter((a) => a.id !== "other").map((a) => a.name);

export function ConditionsSection() {
  return (
    <section data-testid="conditions-section" className="relative py-16 lg:py-24">
      <div className="container-x">
        <SectionHeading
          eyebrow="Гибкость"
          title="Разные условия подключения"
          description="Сети и устройства бывают разными, поэтому у вас есть выбор: несколько серверных локаций и конфигурации для совместимых приложений."
        />
        <div className="mt-12 grid gap-5 md:grid-cols-2 lg:grid-cols-3">
          <Reveal className="lg:row-span-2">
            <article data-testid="conditions-locations-card" className="glass card-hover h-full rounded-3xl p-6 sm:p-8">
              <span className="grid size-12 place-items-center rounded-2xl bg-primary/10 text-primary">
                <MapPin className="size-5" />
              </span>
              <h3 className="mt-5 text-base font-semibold sm:text-lg">Серверные локации</h3>
              <p className="mt-2 text-sm leading-relaxed text-muted-foreground">Выбирайте страну в приложении — список обновляется автоматически вместе с подпиской.</p>
              <ul className="mt-6 grid grid-cols-2 gap-2">
                {STANDARD_LOCATIONS.map((l) => (
                  <li key={l} className="flex items-center gap-2 rounded-xl border border-border/70 bg-muted/40 px-3 py-2.5 text-xs font-medium">
                    <span className="size-1.5 rounded-full bg-success" /> {l}
                  </li>
                ))}
              </ul>
            </article>
          </Reveal>
          <Reveal delay={0.05}>
            <article data-testid="conditions-configs-card" className="glass card-hover h-full rounded-3xl p-6 sm:p-8">
              <span className="grid size-12 place-items-center rounded-2xl bg-primary/10 text-primary">
                <Layers className="size-5" />
              </span>
              <h3 className="mt-5 text-base font-semibold sm:text-lg">Конфигурации для приложений</h3>
              <p className="mt-2 text-sm leading-relaxed text-muted-foreground">Одна подписка содержит несколько конфигураций — приложение покажет совместимые.</p>
              <div className="mt-5 flex flex-wrap gap-2">
                {apps.map((a) => (
                  <span key={a} className="rounded-full border border-border px-3 py-1 text-xs font-semibold">{a}</span>
                ))}
              </div>
            </article>
          </Reveal>
          <Reveal delay={0.1}>
            <article data-testid="conditions-vip-card" className="glass card-hover h-full rounded-3xl p-6 sm:p-8">
              <span className="grid size-12 place-items-center rounded-2xl bg-secondary/15 text-secondary">
                <Server className="size-5" />
              </span>
              <h3 className="mt-5 text-base font-semibold sm:text-lg">Личный сервер</h3>
              <p className="mt-2 text-sm leading-relaxed text-muted-foreground">В VIP — отдельный сервер с собственным IP-адресом в стране, которую вы выберете.</p>
            </article>
          </Reveal>
          <Reveal delay={0.15} className="md:col-span-2">
            <article data-testid="conditions-soon-card" className="relative h-full overflow-hidden rounded-3xl border border-dashed border-secondary/40 bg-secondary/[0.05] p-6 sm:p-8">
              <div className="flex flex-col gap-5 sm:flex-row sm:items-start">
                <span className="grid size-12 shrink-0 place-items-center rounded-2xl bg-secondary/15 text-secondary">
                  <Clock3 className="size-5" />
                </span>
                <div>
                  <div className="flex flex-wrap items-center gap-3">
                    <h3 className="text-base font-semibold sm:text-lg">Режимы для мобильных сетей с ограничениями</h3>
                    <span data-testid="conditions-soon-badge" className="rounded-full bg-secondary px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-secondary-foreground">Скоро</span>
                  </div>
                  <p className="mt-2 max-w-2xl text-sm leading-relaxed text-muted-foreground">
                    Готовим дополнительные режимы подключения для мобильных сетей. Раздел появится позже — о запуске сообщим в Telegram.
                    Работа зависит от оператора и региона, поэтому мы не обещаем доступность при любых ограничениях.
                  </p>
                </div>
              </div>
            </article>
          </Reveal>
        </div>
      </div>
    </section>
  );
}
