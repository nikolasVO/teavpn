import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import axios from "axios";
import { ArrowLeft, CheckCircle2, Loader2, RefreshCw, Router, ShieldCheck } from "lucide-react";

import { API, useAuth } from "../App";
import { Button } from "../components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../components/ui/card";
import { Input } from "../components/ui/input";

const STATUS_LABELS = {
  pending: "Ожидает подключения", active: "Подключён", revoked: "Подключение отозвано", expired: "Подключение истекло",
};

function errorMessage(error, fallback) {
  const status = error.response?.status;
  const detail = error.response?.data?.detail;
  if (status === 401) return "Сессия истекла. Войдите в аккаунт ещё раз.";
  if (status === 429) return "Слишком много попыток. Подождите немного и повторите.";
  const messages = {
    "Invalid router authorization code": "Введите код из интерфейса роутера: восемь символов, например 1234-ABCD.",
    "Router authorization is expired or already used": "Код истёк или уже использован. Получите новый код в интерфейсе роутера.",
    "An eligible purchased VPN device slot is required": "Нужен действующий доступный VPN-профиль, который ещё не подключён к другому роутеру.",
    "VPN device slot is already linked to another router": "Этот VPN-профиль уже подключён к другому роутеру. Выберите другой профиль или отзовите прежнее подключение.",
    "Router not found": "Подключение не найдено. Обновите список роутеров.",
  };
  return messages[detail] || fallback;
}

function formatDate(value) {
  if (!value) return "Срок не указан";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Срок не указан" : date.toLocaleDateString("ru-RU", { timeZone: "Europe/Moscow" });
}

export default function RouterActivatePage() {
  const { token, user, logout } = useAuth();
  const routerApi = `${API}/router/v1`;
  const [searchParams, setSearchParams] = useSearchParams();
  const [code, setCode] = useState(() => searchParams.get("code") || "");
  const [clients, setClients] = useState([]);
  const [devices, setDevices] = useState([]);
  const [selectedClient, setSelectedClient] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [revoking, setRevoking] = useState("");
  const [confirmRevoke, setConfirmRevoke] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const headers = useMemo(() => ({ Authorization: `Bearer ${token}` }), [token]);

  const refreshAccount = useCallback(async (signal) => {
    const [clientResponse, deviceResponse] = await Promise.all([
      axios.get(`${routerApi}/account/clients`, { headers, signal }),
      axios.get(`${routerApi}/account/devices`, { headers, signal }),
    ]);
    setClients(clientResponse.data.clients || []);
    setDevices(deviceResponse.data.devices || []);
  }, [headers, routerApi]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    refreshAccount(controller.signal)
      .catch((requestError) => {
        if (!controller.signal.aborted) setError(errorMessage(requestError, "Не удалось загрузить VPN-профили и роутеры. Попробуйте обновить список."));
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [refreshAccount]);

  const availableClients = useMemo(() => {
    const reserved = new Set(devices.filter((device) => ["active", "pending"].includes(device.status)).map((device) => device.xray_client_id));
    return clients.filter((client) => !reserved.has(client.id));
  }, [clients, devices]);

  useEffect(() => {
    setSelectedClient((previous) => availableClients.some((client) => client.id === previous) ? previous : availableClients[0]?.id || "");
  }, [availableClients]);

  const refresh = async () => {
    setLoading(true);
    setError("");
    try { await refreshAccount(); }
    catch (requestError) { setError(errorMessage(requestError, "Не удалось обновить список роутеров.")); }
    finally { setLoading(false); }
  };

  const approve = async (event) => {
    event.preventDefault();
    const normalized = code.replace(/[-\s]/g, "").toUpperCase();
    if (!/^[0-9A-F]{8}$/.test(normalized)) {
      setError("Введите код из интерфейса роутера: восемь символов, например 1234-ABCD.");
      return;
    }
    if (!availableClients.some((client) => client.id === selectedClient)) {
      setError("Выберите действующий доступный VPN-профиль для роутера.");
      return;
    }
    setBusy(true);
    setError("");
    setSuccess("");
    try {
      const response = await axios.post(`${routerApi}/pair/approve`, {
        user_code: normalized, xray_client_id: selectedClient,
      }, { headers });
      if (response.data.status !== "approved") throw new Error("Unexpected authorization response");
      setSuccess("Подключение подтверждено. Вернитесь в интерфейс роутера: он получит настройки автоматически.");
      setCode("");
      const updatedParams = new URLSearchParams(searchParams);
      updatedParams.delete("code");
      setSearchParams(updatedParams, { replace: true });
      try { await refreshAccount(); }
      catch { setError("Подключение подтверждено, но список роутеров не обновился. Нажмите «Обновить»."); }
    } catch (requestError) {
      setError(errorMessage(requestError, "Не удалось подтвердить подключение. Проверьте код и повторите попытку."));
    } finally { setBusy(false); }
  };

  const revoke = async (device) => {
    setRevoking(device.id);
    setError("");
    setSuccess("");
    try {
      await axios.delete(`${routerApi}/account/devices/${encodeURIComponent(device.id)}`, { headers });
      setDevices((current) => current.map((entry) => entry.id === device.id ? { ...entry, status: "revoked" } : entry));
      setConfirmRevoke("");
      setSuccess(`Подключение «${device.name || "TeaVPN Router"}» отозвано.`);
    } catch (requestError) {
      setError(errorMessage(requestError, "Не удалось отозвать подключение. Повторите попытку."));
    } finally { setRevoking(""); }
  };

  return (
    <div className="min-h-screen bg-background pb-12">
      <header className="border-b border-border/50">
        <div className="container-app max-w-3xl mx-auto px-4 py-4 flex items-center gap-3">
          <Button asChild variant="ghost" size="icon" aria-label="На главную"><Link to="/" reloadDocument><ArrowLeft className="w-5 h-5" /></Link></Button>
          <h1 className="text-xl font-medium flex-1">Роутер TeaVPN</h1>
          <Router className="w-6 h-6 text-primary" aria-hidden="true" />
        </div>
      </header>
      <main className="container-app max-w-3xl mx-auto px-4 py-6 space-y-6">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><ShieldCheck className="w-5 h-5" />Подключение к аккаунту</CardTitle>
            <CardDescription>Введите код, который показывает ваш роутер, и выберите доступный VPN-профиль.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {user?.email && <p className="text-sm text-muted-foreground">Аккаунт: {user.email}</p>}
            {success && <div role="status" className="rounded-xl border border-green-500/20 bg-green-500/10 p-4 text-sm flex items-start gap-2"><CheckCircle2 className="w-5 h-5 shrink-0" /><span>{success}</span></div>}
            {error && <div role="alert" className="rounded-xl border border-destructive/20 bg-destructive/10 p-4 text-sm space-y-2"><p>{error}</p>{error.includes("Сессия истекла") && <Button variant="outline" onClick={logout}>Войти ещё раз</Button>}</div>}
            {loading ? <p className="text-sm text-muted-foreground flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" />Загружаем ваши профили…</p> : (
              <form onSubmit={approve} className="space-y-4">
                <div className="space-y-2">
                  <label htmlFor="router-code" className="text-sm font-medium">Код из интерфейса роутера</label>
                  <Input id="router-code" value={code} onChange={(event) => setCode(event.target.value.toUpperCase())} placeholder="1234-ABCD" autoComplete="off" spellCheck={false} maxLength={16} required disabled={busy} aria-describedby="router-code-help" className="font-mono" />
                  <p id="router-code-help" className="text-xs text-muted-foreground">Сверьте код с экраном вашего роутера. Код действует 10 минут.</p>
                </div>
                {availableClients.length > 0 ? (
                  <div className="space-y-2">
                    <label htmlFor="router-client" className="text-sm font-medium">VPN-профиль</label>
                    <select id="router-client" value={selectedClient} onChange={(event) => setSelectedClient(event.target.value)} disabled={busy} className="w-full h-10 rounded-md border border-input bg-background px-3 text-sm">
                      {availableClients.map((client) => <option key={client.id} value={client.id}>{client.access_type === "operator_test" ? client.access_label || "Тестовый MAX" : client.name || "VPN"}{client.expires_at ? ` · до ${formatDate(client.expires_at)}` : ""}</option>)}
                    </select>
                    <p className="text-xs text-muted-foreground">{availableClients.find((client) => client.id === selectedClient)?.access_type === "operator_test" ? "Временный тестовый доступ оператора. Это не покупка и не оплата подписки." : "Роутер займёт одно устройство в вашей подписке."}</p>
                  </div>
                ) : (
                  <div className="rounded-xl bg-muted p-4 text-sm space-y-2">
                    <p>{clients.length ? "Все действующие VPN-профили уже подключены к роутерам. Отзовите прежнее подключение ниже или выберите подписку для ещё одного устройства." : "У вас пока нет доступного VPN-профиля. Оплаченная подписка появится здесь после её выдачи."}</p>
                    <Button asChild variant="outline" size="sm"><Link to="/" reloadDocument>Выбрать подписку</Link></Button>
                  </div>
                )}
                <Button type="submit" disabled={busy || !availableClients.length || !code.trim()} className="w-full">{busy ? <><Loader2 className="w-4 h-4 animate-spin" />Подтверждаем…</> : "Подтвердить подключение роутера"}</Button>
              </form>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between gap-3">
            <CardTitle>Мои роутеры</CardTitle>
            <Button type="button" variant="outline" size="sm" onClick={refresh} disabled={loading || busy || Boolean(revoking)}><RefreshCw className="w-4 h-4" />Обновить</Button>
          </CardHeader>
          <CardContent className="space-y-4">
            {!devices.length ? <p className="text-sm text-muted-foreground">{loading ? "Загружаем подключения…" : "Подключённых роутеров пока нет."}</p> : devices.map((device) => (
              <div key={device.id} className="rounded-xl border border-border p-4 space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0"><p className="font-medium">{device.name || "TeaVPN Router"}</p><p className="text-sm text-muted-foreground">{device.model}</p></div>
                  <span className="text-xs text-muted-foreground">{STATUS_LABELS[device.status] || "Статус неизвестен"}</span>
                </div>
                {device.last_seen_at && <p className="text-xs text-muted-foreground">Последнее обращение: {formatDate(device.last_seen_at)}</p>}
                {["active", "pending"].includes(device.status) && (confirmRevoke === device.id ? (
                  <div className="space-y-2">
                    <p className="text-sm">Роутер перестанет получать новые настройки TeaVPN. Отозвать подключение?</p>
                    <div className="flex flex-wrap gap-2"><Button type="button" variant="destructive" size="sm" onClick={() => revoke(device)} disabled={Boolean(revoking)}>{revoking === device.id ? "Отзываем…" : "Отозвать подключение"}</Button><Button type="button" variant="outline" size="sm" onClick={() => setConfirmRevoke("")} disabled={Boolean(revoking)}>Отмена</Button></div>
                  </div>
                ) : <Button type="button" variant="outline" size="sm" onClick={() => setConfirmRevoke(device.id)} disabled={busy || Boolean(revoking)}>Отозвать подключение</Button>)}
              </div>
            ))}
          </CardContent>
        </Card>
      </main>
    </div>
  );
}
