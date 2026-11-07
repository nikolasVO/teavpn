import { Globe2, MonitorSmartphone, MousePointerClick, RefreshCcw, Send, ServerCog, type LucideIcon } from "lucide-react";
import { Reveal } from "@/components/common/Reveal";
import { SectionHeading } from "@/components/common/SectionHeading";
import { cn } from "@/lib/utils";

const ITEMS: { icon: LucideIcon; title: string; text: string; span: string }[] = [
  { icon: MousePointerClick, title: "Простое подключение", text: "Одна ссылка подписки — и приложение само получает настройки. Без ручного ввода серверов и портов.", span: "lg:col-span-4" },
  { icon: MonitorSmartphone, title: "Поддержка популярных устройств", text: "iPhone, iPad, Android, Windows и macOS с понятными инструкциями под каждое приложение.", span: "lg:col-span-2" },
  { icon: Send, title: "Управление через Telegram", text: "Срок подписки, устройства и продление — в боте и мини-приложении.", span: "lg:col-span-2" },
  { icon: RefreshCcw, title: "Удобное продление подписки", text: "Продлевайте в пару касаний: ссылка остаётся прежней, перенастраивать ничего не нужно.", span: "lg:col-span-2" },
  { icon: Globe2, title: "Выбор серверных локаций", text: "Несколько стран на выбор — переключайтесь в приложении в зависимости от задачи.", span: "lg:col-span-2" },
  { icon: ServerCog, title: "Индивидуальные серверы для VIP", text: "Личный сервер с собственным IP-адресом в выбранной стране и дополнительными опциями.", span: "lg:col-span-6" },
];

export function Advantages() {
  return (
    <section data-testid="advantages-section" className="relative py-16 lg:py-24">
      <div className="container-x">
        <SectionHeading eyebrow="Преимущества" title="Всё, что нужно для спокойного подключения" />
        <div className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-6 lg:gap-5">
          {ITEMS.map((it, i) => (
            <Reveal key={it.title} delay={i * 0.05} className={cn(it.span, i === 0 && "sm:col-span-2")}>
              <article
                data-testid={`advantage-card-${i}`}
                className={cn(
                  "glass card-hover group relative h-full overflow-hidden rounded-3xl p-6 sm:p-7",
                  i === 5 && "sm:col-span-2 lg:flex lg:items-center lg:gap-8",
                )}
              >
                <span className="absolute right-6 top-6 font-display text-xs font-bold text-muted-foreground/40">0{i + 1}</span>
                <span className="grid size-12 shrink-0 place-items-center rounded-2xl border border-primary/20 bg-primary/10 text-primary transition-transform duration-300 group-hover:scale-110">
                  <it.icon className="size-5" />
                </span>
                <div className={cn(i === 5 ? "mt-5 lg:mt-0" : "mt-5")}>
                  <h3 className="text-base font-semibold sm:text-lg">{it.title}</h3>
                  <p className="mt-2 max-w-xl text-sm leading-relaxed text-muted-foreground">{it.text}</p>
                </div>
              </article>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}
