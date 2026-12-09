import { useState, type FormEvent } from "react";
import { AccountLink as Link } from "@/lib/accountNavigation";
import { toast } from "sonner";
import { Plus, Server } from "lucide-react";
import { DataBoundary } from "@/components/common/DataBoundary";
import { LoadingSkeleton } from "@/components/common/LoadingSkeleton";
import { EmptyState } from "@/components/common/EmptyState";
import { ConfirmDialog } from "@/components/common/ConfirmDialog";
import { DemoLabel } from "@/components/common/DemoLabel";
import { PageHeader } from "@/components/dashboard/PageHeader";
import { DEVICE_ICONS, DEVICE_LABELS, DeviceCard, ServerCard } from "@/components/dashboard/Cards";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";
import { PLATFORMS } from "@/config/apps";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { cn } from "@/lib/utils";
import type { Device, DeviceType, Platform } from "@/types";

const TYPES: DeviceType[] = ["phone", "computer", "tablet"];

function AddDeviceDialog({ open, onOpenChange, onAdded }: { open: boolean; onOpenChange: (o: boolean) => void; onAdded: () => void }) {
  const { service, demoMode } = useDemoMode();
  const [type, setType] = useState<DeviceType>("tablet");
  const [platform, setPlatform] = useState<Platform>("ios");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return setError("Введите название устройства");
    setBusy(true);
    try {
      await service.addDevice({ name, type, platform });
      toast.success("Устройство добавлено (демо)");
      setName("");
      onOpenChange(false);
      onAdded();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Не удалось добавить устройство");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent data-testid="add-device-dialog" closeTestId="add-device-close">
        <div className="pr-8">
          <DialogTitle>Новое устройство</DialogTitle>
          <DialogDescription className="mt-1.5">Добавьте устройство, чтобы отслеживать лимит подключений.</DialogDescription>
        </div>
        <form onSubmit={submit} noValidate className="space-y-5">
          <div role="radiogroup" aria-label="Тип устройства" className="grid grid-cols-3 gap-2">
            {TYPES.map((t) => {
              const Icon = DEVICE_ICONS[t];
              return (
                <button key={t} type="button" role="radio" aria-checked={type === t} data-testid={`add-device-type-${t}`} onClick={() => setType(t)} className={cn("flex flex-col items-center gap-2 rounded-2xl border p-3 text-xs font-semibold transition-colors", type === t ? "border-primary/60 bg-primary/10 text-primary" : "border-border text-muted-foreground hover:text-foreground")}>
                  <Icon className="size-5" />{DEVICE_LABELS[t]}
                </button>
              );
            })}
          </div>
          <div className="grid grid-cols-2 gap-2">
            {PLATFORMS.map((p) => (
              <button key={p.id} type="button" data-testid={`add-device-platform-${p.id}`} onClick={() => setPlatform(p.id)} className={cn("rounded-xl border px-3 py-2 text-xs font-semibold transition-colors", platform === p.id ? "border-primary/60 bg-primary/10 text-primary" : "border-border text-muted-foreground")}>
                {p.label}
              </button>
            ))}
          </div>
          <Field label="Название" htmlFor="device-name" error={error ?? undefined} errorTestId="add-device-error">
            <Input id="device-name" data-testid="add-device-name-input" placeholder="Например, iPad дома" value={name} onChange={(e) => { setName(e.target.value); setError(null); }} aria-invalid={!!error} />
          </Field>
          <Button type="submit" size="lg" className="w-full" disabled={busy} data-testid="add-device-submit">Добавить</Button>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function DevicesPage() {
  const { service, demoMode } = useDemoMode();
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<Device | null>(null);
  const query = useServiceQuery(async (s) => {
    const [devices, usage] = await Promise.all([s.getDevices(), s.getDeviceUsage()]);
    return { devices, usage };
  });

  const remove = async () => {
    if (!removing) return;
    await service.removeDevice(removing.id);
    toast.success(`«${removing.name}» удалено${demoMode?" (демо)":""}`);
    setRemoving(null);
    query.refresh();
  };

  return (
    <>
      <PageHeader path="/dashboard/devices" title="Устройства" description="Телефоны, компьютеры и планшеты, подключённые к вашим подпискам." />
      <DataBoundary query={query} skeleton={<LoadingSkeleton variant="list" count={3} />}>
        {({ devices, usage }) => {
          const full = usage.used >= usage.limit;
          return (
            <div className="space-y-6">
              <div className="glass flex flex-col gap-4 rounded-3xl p-5 sm:flex-row sm:items-center sm:p-6">
                <div className="flex-1">
                  <div className="flex items-center gap-2 text-sm font-semibold">Использовано устройств <DemoLabel /></div>
                  <p data-testid="devices-usage" className="mt-1 font-display text-2xl font-bold">{usage.used} из {usage.limit}</p>
                  <div className="mt-3 h-2 overflow-hidden rounded-full bg-muted">
                    <div className={cn("h-full rounded-full", full ? "bg-warning" : "bg-gradient-to-r from-primary to-accent")} style={{ width: `${usage.limit ? (usage.used / usage.limit) * 100 : 100}%` }} />
                  </div>
                  <p className="mt-2 text-xs text-muted-foreground">Лимит складывается из активных подписок</p>
                </div>
                <div className="flex flex-col items-stretch gap-2 sm:items-end">
                  <Button disabled={full || !demoMode} data-testid="devices-add-button" onClick={() => setAdding(true)}><Plus /> Добавить устройство</Button>
                  {!demoMode && <p className="text-xs text-muted-foreground">Устройства добавляются при входе в приложение TeaVPN.</p>}
                  {full && <p data-testid="devices-limit-reached" className="text-xs font-semibold text-warning">Достигнут лимит устройств</p>}
                </div>
              </div>
              {devices.length ? (
                <div data-testid="devices-list" className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  {devices.map((d) => <DeviceCard key={d.id} device={d} onRemove={setRemoving} />)}
                </div>
              ) : (
                <EmptyState testId="devices-empty" title="Устройств пока нет" description="Добавьте первое устройство или подключитесь по ссылке подписки." />
              )}
            </div>
          );
        }}
      </DataBoundary>
      <AddDeviceDialog open={adding} onOpenChange={setAdding} onAdded={() => query.refresh()} />
      <ConfirmDialog open={!!removing} onOpenChange={(o) => !o && setRemoving(null)} title="Удалить устройство?" description={`Доступ устройства «${removing?.name ?? ""}» будет отозван${demoMode?" (демо)":""}.`} confirmLabel="Удалить" onConfirm={remove} testId="remove-device-dialog" />
    </>
  );
}

export function ServersPage() {
  const query = useServiceQuery((s) => s.getVipServers());
  return (
    <>
      <PageHeader path="/dashboard/servers" title="Мои серверы" description="Персональные VIP-серверы. Управление в демо-режиме только показывает уведомления." />
      <DataBoundary query={query} skeleton={<LoadingSkeleton count={1} />}>
        {(servers) =>
          servers.length ? (
            <div data-testid="servers-list" className="space-y-5">{servers.map((s) => <ServerCard key={s.id} server={s} />)}</div>
          ) : (
            <EmptyState testId="servers-empty" icon={Server} title="У вас пока нет личного сервера" description="Выберите страну и опции — персональный сервер появится здесь." action={<Button asChild data-testid="servers-empty-vip-link"><Link to="/vip">Выбрать сервер</Link></Button>} />
          )
        }
      </DataBoundary>
    </>
  );
}
