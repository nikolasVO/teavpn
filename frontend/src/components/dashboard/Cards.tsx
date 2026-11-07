import { useState } from "react";
import { toast } from "sonner";
import { Laptop, Plug, RefreshCcw, RotateCw, Smartphone, Tablet, Trash2, Repeat2, type LucideIcon } from "lucide-react";
import { CountryBadge } from "@/components/common/CountryBadge";
import { DemoLabel } from "@/components/common/DemoLabel";
import { StatusIndicator } from "@/components/common/StatusIndicator";
import { Button } from "@/components/ui/button";
import { PLATFORMS } from "@/config/apps";
import { VIP_LOCATIONS, VIP_PLAN } from "@/config/pricing";
import { daysLeft, formatDate } from "@/lib/utils";
import type { Device, DeviceType, VipServer } from "@/types";

export const DEVICE_ICONS: Record<DeviceType, LucideIcon> = { phone: Smartphone, computer: Laptop, tablet: Tablet };
export const DEVICE_LABELS: Record<DeviceType, string> = { phone: "Телефон", computer: "Компьютер", tablet: "Планшет" };

export function DeviceCard({ device, onRemove }: { device: Device; onRemove: (d: Device) => void }) {
  const Icon = DEVICE_ICONS[device.type];
  const platform = PLATFORMS.find((p) => p.id === device.platform)?.label;
  return (
    <article data-testid={`device-card-${device.id}`} className="glass card-hover flex items-center gap-4 rounded-2xl p-4 sm:p-5">
      <span className="grid size-12 shrink-0 place-items-center rounded-2xl bg-primary/10 text-primary"><Icon className="size-5" /></span>
      <div className="min-w-0 flex-1">
        <p className="truncate font-semibold">{device.name}</p>
        <p className="truncate text-xs text-muted-foreground">
          {DEVICE_LABELS[device.type]} · {platform}{device.appName ? ` · ${device.appName}` : ""}
        </p>
        <p className="mt-0.5 text-[11px] text-muted-foreground">Активность: {formatDate(device.lastActiveAt)}</p>
      </div>
      <Button size="icon" variant="ghost" aria-label={`Удалить ${device.name}`} data-testid={`device-remove-${device.id}`} disabled={device.canRevoke === false} onClick={() => onRemove(device)} className="text-muted-foreground hover:text-destructive">
        <Trash2 />
      </Button>
    </article>
  );
}

const ACTIONS: { id: string; label: string; icon: LucideIcon }[] = [
  { id: "reboot", label: "Перезагрузить", icon: RotateCw },
  { id: "renew", label: "Продлить", icon: RefreshCcw },
  { id: "relocate", label: "Сменить локацию", icon: Repeat2 },
  { id: "connections", label: "Подключения", icon: Plug },
];

export function ServerCard({ server }: { server: VipServer }) {
  const [notice, setNotice] = useState<string | null>(null);
  const code = VIP_LOCATIONS.find((l) => l.id === server.locationId)?.code ?? "··";
  const act = (label: string) => {
    const text = `«${label}» — демо: команда не отправляется. Управление сервером станет доступно после подключения сервиса.`;
    setNotice(text);
    toast.info(text);
  };
  return (
    <article data-testid={`server-card-${server.id}`} className="glass ring-highlight rounded-3xl p-5 sm:p-7">
      <div className="flex flex-wrap items-center gap-3">
        <CountryBadge code={code} className="size-11 text-xs" />
        <div className="min-w-0 flex-1">
          <p data-testid={`server-country-${server.id}`} className="font-display font-semibold">{server.country}</p>
          <p className="text-xs text-muted-foreground">{server.city} · {VIP_PLAN.name}</p>
        </div>
        <StatusIndicator status={server.status} testId={`server-status-${server.id}`} />
        <DemoLabel />
      </div>
      <dl className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-2xl bg-muted/40 p-3.5"><dt className="text-[11px] text-muted-foreground">IP-адрес</dt><dd data-testid={`server-ip-${server.id}`} className="mt-1 font-mono text-sm font-semibold">{server.ip}</dd></div>
        <div className="rounded-2xl bg-muted/40 p-3.5"><dt className="text-[11px] text-muted-foreground">Аренда до</dt><dd className="mt-1 text-sm font-semibold">{formatDate(server.rentedUntil)}</dd></div>
        <div className="rounded-2xl bg-muted/40 p-3.5"><dt className="text-[11px] text-muted-foreground">Осталось</dt><dd className="mt-1 text-sm font-semibold">{daysLeft(server.rentedUntil)} дн.</dd></div>
        <div className="rounded-2xl bg-muted/40 p-3.5"><dt className="text-[11px] text-muted-foreground">Подключения</dt><dd data-testid={`server-connections-${server.id}`} className="mt-1 text-sm font-semibold">{server.connectionsCount} из {server.devicesLimit}</dd></div>
      </dl>
      <div className="mt-5 grid grid-cols-2 gap-2 sm:flex sm:flex-wrap">
        {ACTIONS.map((a) => (
          <Button key={a.id} size="sm" variant="outline" data-testid={`server-action-${a.id}-${server.id}`} onClick={() => act(a.label)}>
            <a.icon /> {a.label}
          </Button>
        ))}
      </div>
      {notice && <p data-testid={`server-demo-notice-${server.id}`} className="mt-4 rounded-xl bg-warning/10 px-3.5 py-2.5 text-xs font-medium text-warning">{notice}</p>}
    </article>
  );
}
