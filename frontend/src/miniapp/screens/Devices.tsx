import { useState, type FormEvent } from "react";
import { toast } from "sonner";
import { Plus, Trash2 } from "lucide-react";
import { DataBoundary } from "@/components/common/DataBoundary";
import { LoadingSkeleton } from "@/components/common/LoadingSkeleton";
import { DEVICE_ICONS, DEVICE_LABELS } from "@/components/dashboard/Cards";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";
import { PLATFORMS } from "@/config/apps";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import { cn, formatDate } from "@/lib/utils";
import { telegram } from "@/telegram";
import type { Device, DeviceType, Platform } from "@/types";
import { BottomSheet, TgScreen } from "../TgLayout";

const TYPES: DeviceType[] = ["phone", "computer", "tablet"];

function DeviceRow({ device, onRemove }: { device: Device; onRemove: (d: Device) => void }) {
  const Icon = DEVICE_ICONS[device.type];
  const platform = PLATFORMS.find((p) => p.id === device.platform)?.label;
  return (
    <div data-testid={`tg-device-${device.id}`} className="row-item">
      <span className="icon-tile"><Icon className="size-5" strokeWidth={1.8} /></span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[15px] font-semibold">{device.name}</span>
        <span className="block truncate text-xs text-muted-foreground">{platform} · {formatDate(device.lastActiveAt)}</span>
      </span>
      <button type="button" data-testid={`tg-device-remove-${device.id}`} aria-label={`Удалить ${device.name}`} onClick={() => onRemove(device)} className="grid size-11 place-items-center rounded-full text-muted-foreground transition-colors hover:bg-muted hover:text-destructive">
        <Trash2 className="size-[18px]" />
      </button>
    </div>
  );
}

function AddDeviceSheet({ open, onClose, onAdded }: { open: boolean; onClose: () => void; onAdded: () => void }) {
  const { service } = useDemoMode();
  const [type, setType] = useState<DeviceType>("phone");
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
      telegram.haptic.notification("success");
      toast.success("Устройство добавлено (демо)");
      setName("");
      onClose();
      onAdded();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Не удалось добавить устройство");
    } finally {
      setBusy(false);
    }
  };

  return (
    <BottomSheet open={open} onClose={onClose} title="Новое устройство" testId="tg-add-device-sheet">
      <form onSubmit={submit} noValidate className="space-y-4">
        <div role="radiogroup" aria-label="Тип устройства" className="grid grid-cols-3 gap-2">
          {TYPES.map((t) => {
            const Icon = DEVICE_ICONS[t];
            return (
              <button key={t} type="button" role="radio" aria-checked={type === t} data-testid={`tg-add-device-type-${t}`} onClick={() => setType(t)} className={cn("flex flex-col items-center gap-2 rounded-2xl p-3 text-xs font-semibold ring-2 transition-colors", type === t ? "bg-primary/10 ring-primary" : "bg-muted ring-transparent text-muted-foreground")}>
                <Icon className="size-5" />{DEVICE_LABELS[t]}
              </button>
            );
          })}
        </div>
        <div className="grid grid-cols-2 gap-2">
          {PLATFORMS.map((p) => (
            <button key={p.id} type="button" data-testid={`tg-add-device-platform-${p.id}`} onClick={() => setPlatform(p.id)} className={cn("h-10 rounded-xl text-xs font-semibold ring-2 transition-colors", platform === p.id ? "bg-primary/10 ring-primary" : "bg-muted ring-transparent text-muted-foreground")}>
              {p.label}
            </button>
          ))}
        </div>
        <Field label="Название" htmlFor="tg-device-name" error={error ?? undefined} errorTestId="tg-add-device-error">
          <Input id="tg-device-name" data-testid="tg-add-device-name-input" placeholder="Например, iPad дома" value={name} onChange={(e) => { setName(e.target.value); setError(null); }} aria-invalid={!!error} />
        </Field>
        <Button type="submit" size="lg" className="w-full" disabled={busy} data-testid="tg-add-device-submit">Добавить</Button>
      </form>
    </BottomSheet>
  );
}

export function TgDevicesScreen() {
  const { service } = useDemoMode();
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<Device | null>(null);
  const query = useServiceQuery(async (s) => {
    const [devices, usage] = await Promise.all([s.getDevices(), s.getDeviceUsage()]);
    return { devices, usage };
  });

  const remove = async () => {
    if (!removing) return;
    await service.removeDevice(removing.id);
    telegram.haptic.impact("medium");
    toast.success(`«${removing.name}» удалено (демо)`);
    setRemoving(null);
    query.refresh();
  };

  return (
    <TgScreen title="Мои устройства" back="/tg/profile" testId="tg-devices">
      <DataBoundary query={query} skeleton={<LoadingSkeleton count={2} />}>
        {({ devices, usage }) => {
          const full = usage.used >= usage.limit;
          return (
            <>
              <p data-testid="tg-devices-usage" className="text-sm text-muted-foreground">Использовано <b className="text-foreground">{usage.used} из {usage.limit}</b> доступных</p>
              {devices.length ? (
                <div data-testid="tg-devices-list" className="grid grid-cols-[minmax(0,1fr)] gap-3">{devices.map((d) => <DeviceRow key={d.id} device={d} onRemove={setRemoving} />)}</div>
              ) : (
                <p data-testid="tg-devices-empty" className="rounded-[22px] bg-card p-5 text-sm text-muted-foreground">Устройств пока нет. Добавьте первое или подключитесь по ссылке подписки.</p>
              )}
              <div className="rounded-[22px] bg-card p-5">
                <p className="text-[17px] font-bold">Управление устройствами</p>
                <p className="mt-1.5 text-sm text-muted-foreground">Удаляйте устройства, которые больше не используете. Лимит складывается из активных подписок.</p>
              </div>
              {full && <p data-testid="tg-devices-limit-reached" className="rounded-2xl bg-warning/10 p-3.5 text-sm font-semibold text-warning">Достигнут лимит устройств — удалите одно или оформите ещё подписку</p>}
              <Button size="lg" className="w-full" disabled={full} data-testid="tg-devices-add-button" onClick={() => setAdding(true)}><Plus /> Добавить устройство</Button>
            </>
          );
        }}
      </DataBoundary>
      <AddDeviceSheet open={adding} onClose={() => setAdding(false)} onAdded={() => query.refresh()} />
      <BottomSheet open={!!removing} onClose={() => setRemoving(null)} title="Удалить устройство?" testId="tg-remove-device-sheet">
        <p className="text-sm text-muted-foreground">«{removing?.name}» будет удалено из списка (демо).</p>
        <div className="mt-5 grid grid-cols-2 gap-2">
          <Button size="lg" variant="secondary" data-testid="tg-remove-device-cancel" onClick={() => setRemoving(null)}>Отмена</Button>
          <Button size="lg" className="bg-destructive text-white hover:bg-destructive/90" data-testid="tg-remove-device-confirm" onClick={remove}>Удалить</Button>
        </div>
      </BottomSheet>
    </TgScreen>
  );
}
