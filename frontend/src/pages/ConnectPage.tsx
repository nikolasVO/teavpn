import { useParams } from "react-router-dom";
import { AccountLink as Link } from "@/lib/accountNavigation";
import { Apple, ArrowLeft, ChevronRight, Info, Laptop, MonitorSmartphone, Smartphone, type LucideIcon } from "lucide-react";
import { Seo } from "@/components/common/Seo";
import { SectionHeading } from "@/components/common/SectionHeading";
import { EmptyState } from "@/components/common/EmptyState";
import { ConnectionInstructions } from "@/components/connect/ConnectionInstructions";
import { Button } from "@/components/ui/button";
import { PLATFORMS, appsForPlatform, getApp, getPlatform } from "@/config/apps";
import type { Platform, PlatformInfo } from "@/types";
import { cn } from "@/lib/utils";

const ICONS: Record<Platform, LucideIcon> = { ios: Smartphone, android: MonitorSmartphone, windows: Laptop, macos: Apple };

function Stepper({ step }: { step: 1 | 2 | 3 }) {
  const items = ["Устройство", "Приложение", "Инструкция"];
  return (
    <ol data-testid="connect-stepper" className="flex flex-wrap items-center gap-2 text-xs font-semibold">
      {items.map((label, i) => (
        <li key={label} className="flex items-center gap-2">
          <span className={cn("rounded-full px-3 py-1.5", i + 1 <= step ? "bg-primary/15 text-primary" : "bg-muted text-muted-foreground")}>
            {i + 1}. {label}
          </span>
          {i < items.length - 1 && <ChevronRight className="size-3.5 text-muted-foreground" />}
        </li>
      ))}
    </ol>
  );
}

function DevicePicker({ current }: { current?: string }) {
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {PLATFORMS.map((p) => {
        const Icon = ICONS[p.id];
        const active = p.id === current;
        return (
          <Link
            key={p.id}
            to={`/connect/${p.id}#apps`}
            data-testid={`device-option-${p.id}`}
            className={cn("glass card-hover flex flex-col gap-4 rounded-3xl p-4 sm:p-6", active && "border-primary/60 ring-1 ring-primary/40")}
          >
            <span className={cn("grid size-11 place-items-center rounded-2xl", active ? "btn-glow text-primary-foreground" : "bg-primary/10 text-primary")}>
              <Icon className="size-5" />
            </span>
            <span>
              <span className="block font-display text-sm font-semibold sm:text-base">{p.label}</span>
              <span className="mt-1 block text-xs text-muted-foreground">{p.hint}</span>
            </span>
          </Link>
        );
      })}
    </div>
  );
}

function AppPicker({ platform, current }: { platform: PlatformInfo; current?: string }) {
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {appsForPlatform(platform.id).map((a) => {
        const unconfirmed = a.platforms[platform.id] === "unconfirmed";
        return (
          <Link
            key={a.id}
            to={`/connect/${platform.id}/${a.id}#guide`}
            data-testid={`app-option-${a.id}`}
            className={cn("glass card-hover flex min-w-0 items-center gap-4 rounded-2xl p-4", a.id === current && "border-primary/60 ring-1 ring-primary/40")}
          >
            <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-primary/20 to-secondary/20 font-display text-xs font-bold">{a.short}</span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-semibold">{a.name}</span>
              <span className="block truncate text-xs text-muted-foreground">{unconfirmed ? "Совместимость уточняется" : a.description}</span>
            </span>
            {a.importMethod === "deeplink" && !unconfirmed && (
              <span className="shrink-0 rounded-full bg-success/10 px-2 py-0.5 text-[10px] font-bold text-success">1 клик</span>
            )}
          </Link>
        );
      })}
    </div>
  );
}

function NeutralInfo({ platform, title, text }: { platform?: PlatformInfo; title: string; text: string }) {
  return (
    <EmptyState
      testId="connect-neutral-info"
      icon={Info}
      title={title}
      description={text}
      action={
        <>
          {platform && (
            <Button asChild variant="secondary" size="sm" data-testid="neutral-info-other-app">
              <Link to={`/connect/${platform.id}`}>Выбрать другое приложение</Link>
            </Button>
          )}
          <Button asChild variant="ghost" size="sm" data-testid="neutral-info-back">
            <Link to="/connect">К выбору устройства</Link>
          </Button>
        </>
      }
    />
  );
}

function ConnectBody() {
  const { device, app: appId } = useParams();
  const platform = getPlatform(device);
  const app = getApp(appId);

  if (device && !platform)
    return <NeutralInfo title="Устройство не найдено" text="Для этого устройства пока нет инструкции. Выберите одну из поддерживаемых платформ." />;

  if (!platform)
    return (
      <>
        <Stepper step={1} />
        <div className="mt-8"><DevicePicker /></div>
      </>
    );

  const compat = app ? app.platforms[platform.id] : undefined;

  return (
    <>
      <Stepper step={appId ? 3 : 2} />
      <div className="mt-8"><DevicePicker current={platform.id} /></div>
      <h2 id="apps" className="mb-5 mt-12 scroll-mt-24 font-display text-base font-semibold sm:text-lg">Приложение для {platform.label}</h2>
      <AppPicker platform={platform} current={appId} />
      {appId && (
        <div id="guide" className="mt-12 scroll-mt-24">
          {!app || !compat ? (
            <NeutralInfo platform={platform} title="Инструкция недоступна" text="Для этой комбинации устройства и приложения инструкции пока нет. Выберите приложение из списка выше." />
          ) : compat === "unconfirmed" ? (
            <NeutralInfo
              platform={platform}
              title={`${app.name} для ${platform.label}: совместимость не подтверждена`}
              text="Мы пока не проверили эту комбинацию и не можем дать точную инструкцию. Выберите приложение с подтверждённой совместимостью или обратитесь в поддержку."
            />
          ) : (
            <>
              <h2 className="mb-5 font-display text-base font-semibold sm:text-lg">
                {app.name} · {platform.label}
              </h2>
              <ConnectionInstructions app={app} platform={platform} />
            </>
          )}
        </div>
      )}
    </>
  );
}

export default function ConnectPage() {
  const { device, app } = useParams();
  const p = getPlatform(device);
  const a = getApp(app);
  const title = p ? (a ? `Подключение ${a.name} на ${p.label}` : `Подключение на ${p.label}`) : "Инструкции по подключению";
  const path = `/connect${device ? `/${device}` : ""}${app ? `/${app}` : ""}`;

  return (
    <>
      <Seo title={title} path={path} description="Пошаговые инструкции по подключению VPN на iPhone, iPad, Android, Windows и macOS через Happ, Hiddify, v2rayNG и другие приложения." />
      <section className="connection-page pb-16 pt-28 sm:pt-36">
        <div className="container-x">
          {device && (
            <Link to="/connect" data-testid="connect-back-link" className="mb-6 inline-flex items-center gap-2 text-sm text-muted-foreground transition-colors hover:text-primary">
              <ArrowLeft className="size-4" /> Все устройства
            </Link>
          )}
          <SectionHeading
            as="h1"
            testId="connect-page-title"
            eyebrow="Подключение"
            title={p ? `Подключение на ${p.label}` : "Как подключить VPN"}
            description="Выберите устройство и приложение — покажем шаги и кнопки для быстрого импорта подписки."
          />
          <div className="mt-10">
            <ConnectBody />
          </div>
        </div>
      </section>
    </>
  );
}
