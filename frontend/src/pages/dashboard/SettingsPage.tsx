import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { BarChart3, Loader2, Palette, RotateCcw, Save } from "lucide-react";
import { DataBoundary } from "@/components/common/DataBoundary";
import { LoadingSkeleton } from "@/components/common/LoadingSkeleton";
import { DemoModeSwitch } from "@/components/common/DemoBadge";
import { ThemePicker } from "@/components/common/ThemePicker";
import { UserAvatar } from "@/components/common/DemoLabel";
import { PageHeader } from "@/components/dashboard/PageHeader";
import { AutoRenewControl } from "@/components/dashboard/AutoRenew";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { GoogleLogin } from "@/components/auth/GoogleLogin";
import { authProviders } from "@/services/auth/google";
import { apiRequest } from "@/services/api/http";
import { useAuth } from "@/contexts/AuthContext";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { useServiceQuery } from "@/hooks/useServiceQuery";
import type { NotificationSettings, UserSettings } from "@/types";

function Section({ title, description, children, testId }: { title: string; description: string; children: ReactNode; testId: string }) {
  return (
    <section data-testid={testId} className="glass grid grid-cols-1 gap-5 rounded-3xl p-5 sm:p-7 md:grid-cols-[220px_1fr]">
      <div>
        <h2 className="font-display text-sm font-semibold">{title}</h2>
        <p className="mt-1 text-xs text-muted-foreground">{description}</p>
      </div>
      <div className="min-w-0 space-y-4">{children}</div>
    </section>
  );
}

const NOTIFS: { id: keyof NotificationSettings; label: string }[] = [
  { id: "expiry", label: "Напоминать об окончании подписки" },
  { id: "payments", label: "Уведомления о платежах" },
  { id: "news", label: "Новости сервиса" },
];

function DemoStatsLink() {
  const { demoMode } = useDemoMode();
  if (!demoMode) return null;
  return (
    <Button asChild variant="ghost" size="sm" data-testid="settings-help-stats-link">
      <Link to="/help/stats"><BarChart3 /> Демо: статистика базы знаний</Link>
    </Button>
  );
}

function AutoRenewSection() {
  const query = useServiceQuery((s) => s.getSubscriptions());
  return (
    <Section testId="settings-autorenew" title="Автопродление" description="Продлевать подписки автоматически в конце срока">
      <DataBoundary query={query} skeleton={<LoadingSkeleton count={2} />}>
        {(subs) => <div className="space-y-3">{subs.map((s) => <AutoRenewControl key={`${s.id}-${s.status}`} sub={s} showTitle={false} />)}</div>}
      </DataBoundary>
    </Section>
  );
}

function SettingsForm({ initial }: { initial: UserSettings }) {
  const { service } = useDemoMode();
  const { updateUser } = useAuth();
  const [form, setForm] = useState<UserSettings>(initial);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setForm(initial);
  }, [initial]);
  const set = <K extends keyof UserSettings>(k: K, v: UserSettings[K]) => setForm((f) => ({ ...f, [k]: v }));

  const save = async () => {
    setBusy(true);
    try {
      const saved = await service.updateSettings(form);
      updateUser({ name: saved.name, email: saved.email });
      toast.success("Сохранено (демо)");
    } catch {
      toast.error("Функция будет доступна после подключения сервиса");
    } finally {
      setBusy(false);
    }
  };

  const reset = async () => {
    await service.resetDemoData();
    toast.success("Демо-данные сброшены");
    window.location.reload();
  };

  return (
    <div className="space-y-5">
      <Section testId="settings-theme" title="Тема оформления" description="Светлая, тёмная или как в системе. Переключение не сбрасывает данные">
        <div className="max-w-md"><ThemePicker testId="settings-theme-picker" /></div>
      </Section>
      <Section testId="settings-profile" title="Профиль" description="Имя отображается в кабинете и в обращениях">
        <div className="flex items-center gap-4"><UserAvatar name={form.name} className="size-14 text-base" /><p className="text-xs text-muted-foreground">Аватар формируется из инициалов</p></div>
        <Field label="Имя" htmlFor="settings-name"><Input id="settings-name" data-testid="settings-name-input" value={form.name} onChange={(e) => set("name", e.target.value)} /></Field>
      </Section>
      <Section testId="settings-telegram" title="Telegram" description="Аккаунт для входа и управления через бота">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-muted/40 p-4">
          <div>
            <p className="text-sm font-semibold">{form.telegramLinked ? form.telegramUsername : "Не привязан"}</p>
            <p className="text-xs text-muted-foreground">{form.telegramLinked ? "Привязан (демо)" : "Привяжите, чтобы входить через Telegram"}</p>
          </div>
          <Button size="sm" variant="outline" data-testid="settings-telegram-toggle" onClick={() => set("telegramLinked", !form.telegramLinked)}>{form.telegramLinked ? "Отвязать" : "Привязать"}</Button>
        </div>
      </Section>
      <Section testId="settings-email" title="Email" description="Для входа по коду и чеков">
        <Field label="Email" htmlFor="settings-email-input"><Input id="settings-email-input" type="email" data-testid="settings-email-input" value={form.email} onChange={(e) => set("email", e.target.value)} /></Field>
      </Section>
      <Section testId="settings-notifications" title="Уведомления" description="Что присылать в Telegram и на почту">
        {NOTIFS.map((n) => (
          <label key={n.id} className="flex items-center justify-between gap-4 text-sm">
            {n.label}
            <Switch data-testid={`settings-notif-${n.id}`} checked={form.notifications[n.id]} onCheckedChange={(v) => set("notifications", { ...form.notifications, [n.id]: v })} />
          </label>
        ))}
      </Section>
      <AutoRenewSection />
      <Section testId="settings-interface" title="Интерфейс" description="Тема оформления и демо-режим">
        <DemoModeSwitch testId="settings-demo-switch" />
        <Button variant="ghost" size="sm" data-testid="settings-reset-demo" onClick={reset}><RotateCcw /> Сбросить демо-данные</Button>
        <DemoStatsLink />
        <Button asChild variant="ghost" size="sm" data-testid="settings-brand-link">
          <Link to="/brand"><Palette /> Бренд-материалы</Link>
        </Button>
      </Section>
      <div className="sticky bottom-24 z-20 flex justify-end lg:bottom-6">
        <Button size="lg" disabled={busy} data-testid="settings-save-button" onClick={save}>{busy ? <Loader2 className="animate-spin" /> : <Save />} Сохранить</Button>
      </div>
    </div>
  );
}

function PreviewSettingsPage() {
  const query = useServiceQuery((s) => s.getSettings());
  return (
    <>
      <PageHeader path="/dashboard/settings" title="Настройки" description="Изменения сохраняются только в демо-данных этого браузера." />
      <DataBoundary query={query} skeleton={<LoadingSkeleton count={3} />}>{(s) => <SettingsForm initial={s} />}</DataBoundary>
    </>
  );
}

interface GoogleLinkStatus { linked: boolean }
function GoogleAccountSection() {
  const [enabled,setEnabled]=useState(false);const [linked,setLinked]=useState(false);const [open,setOpen]=useState(false);
  useEffect(()=>{let alive=true;Promise.all([authProviders(),apiRequest<GoogleLinkStatus>("/auth/google/link")]).then(([providers,result])=>{if(alive){setEnabled(providers.google.enabled);setLinked(result.linked);}}).catch(()=>undefined);return()=>{alive=false;};},[]);
  return <Section testId="settings-google" title="Вход через Google" description="Ещё один способ открыть ваш аккаунт с теми же подписками и устройствами.">
    {linked?<p className="terminal-green">[ ✓ ] Google привязан к вашему аккаунту.</p>:open?<GoogleLogin link onLinked={()=>{setLinked(true);setOpen(false);}}/>:<><p className="terminal-muted">{enabled?"Привяжите Google, подтвердив свой аккаунт в его окне входа.":"Вход через Google скоро появится. Telegram и email уже доступны."}</p><button className="terminal-button secondary" disabled={!enabled} onClick={()=>setOpen(true)}>ПРИВЯЗАТЬ GOOGLE ↗</button></>}
  </Section>;
}

function AccountSettingsPage() {
  const query=useServiceQuery(s=>s.getProfile());
  return <><PageHeader path="/dashboard/settings" title="Настройки" description="Оформление и данные вашего аккаунта."/><div className="space-y-6"><Section testId="settings-theme" title="Оформление" description="Тема хранится только в этом браузере."><ThemePicker testId="settings-theme-picker"/></Section><Section testId="settings-profile" title="Аккаунт" description="Данные, полученные с сервера."><DataBoundary query={query} skeleton={<LoadingSkeleton count={1}/>}>{profile=><dl className="grid gap-4"><div><dt className="terminal-muted">Имя</dt><dd>{profile.name}</dd></div><div><dt className="terminal-muted">Email</dt><dd>{profile.email||'Не указан'}</dd></div><div><dt className="terminal-muted">Telegram</dt><dd>{profile.telegramUsername||'Не указан'}</dd></div></dl>}</DataBoundary><p className="terminal-notice">Для изменения данных аккаунта обратитесь в поддержку. Сервер пока не предоставляет редактирование профиля на сайте.</p><Link to="/dashboard/support" className="terminal-link">Поддержка ↗</Link></Section><GoogleAccountSection/><AutoRenewSection/></div></>;
}
export function SettingsPage(){const{demoMode}=useDemoMode();return demoMode?<PreviewSettingsPage/>:<AccountSettingsPage/>;}
