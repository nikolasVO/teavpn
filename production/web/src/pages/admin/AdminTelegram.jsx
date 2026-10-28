import { useState, useEffect } from "react";
import axios from "axios";
import { motion } from "framer-motion";
import { Bot, Webhook, CheckCircle, XCircle, RefreshCw, Trash2, Send, Users, User, MessageSquare, History, Clock } from "lucide-react";
import { toast } from "sonner";

import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "../../components/ui/card";
import { Button } from "../../components/ui/button";
import { Badge } from "../../components/ui/badge";
import { Skeleton } from "../../components/ui/skeleton";
import { Textarea } from "../../components/ui/textarea";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import { Switch } from "../../components/ui/switch";
import { AdminLayout } from "./AdminDashboard";
import { API } from "../../App";

const AdminTelegram = () => {
  const [webhookInfo, setWebhookInfo] = useState(null);
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState(false);

  // Broadcast state
  const [broadcastMessage, setBroadcastMessage] = useState("");
  const [targetTelegramId, setTargetTelegramId] = useState("");
  const [sendToAll, setSendToAll] = useState(true);
  const [broadcasting, setBroadcasting] = useState(false);
  const [broadcastResult, setBroadcastResult] = useState(null);

  // History state
  const [broadcastHistory, setBroadcastHistory] = useState([]);
  const [historyLoading, setHistoryLoading] = useState(false);

  useEffect(() => {
    // Small delay to ensure admin token is set
    const timer = setTimeout(() => {
      fetchWebhookInfo();
      fetchBroadcastHistory();
    }, 100);
    return () => clearTimeout(timer);
  }, []);

  const fetchBroadcastHistory = async () => {
    setHistoryLoading(true);
    try {
      const response = await axios.get(`${API}/admin/telegram/broadcast-history`);
      setBroadcastHistory(response.data || []);
    } catch (error) {
      console.error("History fetch error:", error);
    } finally {
      setHistoryLoading(false);
    }
  };

  const fetchWebhookInfo = async () => {
    try {
      const response = await axios.get(`${API}/telegram/webhook-info`);
      setWebhookInfo(response.data.result);
    } catch (error) {
      console.error("Webhook info error:", error);
      // Only show error if it's not an auth issue
      if (error.response?.status !== 401) {
        toast.error("Failed to load webhook info");
      }
    } finally {
      setLoading(false);
    }
  };

  const handleSetWebhook = async () => {
    setActionLoading(true);
    try {
      const response = await axios.post(`${API}/telegram/set-webhook`);
      if (response.data.success) {
        toast.success("Webhook set successfully!");
        await fetchWebhookInfo();
      } else {
        toast.error("Failed to set webhook");
      }
    } catch (error) {
      toast.error(error.response?.data?.detail || "Failed to set webhook");
    } finally {
      setActionLoading(false);
    }
  };

  const handleDeleteWebhook = async () => {
    setActionLoading(true);
    try {
      const response = await axios.post(`${API}/telegram/delete-webhook`);
      if (response.data.success) {
        toast.success("Webhook deleted");
        await fetchWebhookInfo();
      } else {
        toast.error("Failed to delete webhook");
      }
    } catch (error) {
      toast.error(error.response?.data?.detail || "Failed to delete webhook");
    } finally {
      setActionLoading(false);
    }
  };

  const handleBroadcast = async () => {
    if (!broadcastMessage.trim()) {
      toast.error("Введите текст сообщения");
      return;
    }

    if (!sendToAll && !targetTelegramId.trim()) {
      toast.error("Введите Telegram ID пользователя");
      return;
    }

    setBroadcasting(true);
    setBroadcastResult(null);

    try {
      const payload = {
        message: broadcastMessage.trim()
      };

      if (!sendToAll) {
        payload.target_telegram_id = targetTelegramId.trim();
      }

      const response = await axios.post(`${API}/admin/telegram/broadcast`, payload);

      setBroadcastResult(response.data);

      if (response.data.sent > 0) {
        toast.success(`Отправлено: ${response.data.sent} из ${response.data.total_recipients}`);
      }

      if (response.data.failed > 0) {
        toast.warning(`Не удалось отправить: ${response.data.failed}`);
      }

    } catch (error) {
      toast.error(error.response?.data?.detail || "Ошибка отправки");
    } finally {
      setBroadcasting(false);
      // Refresh history after broadcast
      fetchBroadcastHistory();
    }
  };

  const insertTemplate = (template) => {
    setBroadcastMessage(template);
  };

  const formatDate = (dateStr) => {
    if (!dateStr) return "—";
    try {
      const date = new Date(dateStr);
      return date.toLocaleString("ru-RU", {
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit"
      });
    } catch {
      return "—";
    }
  };

  const getTargetTypeBadge = (type) => {
    switch (type) {
      case "all":
        return <Badge className="bg-blue-500/20 text-blue-500">Всем</Badge>;
      case "single":
        return <Badge className="bg-orange-500/20 text-orange-500">Одному</Badge>;
      case "test":
        return <Badge className="bg-gray-500/20 text-gray-500">Тест</Badge>;
      default:
        return <Badge variant="secondary">{type}</Badge>;
    }
  };

  if (loading) {
    return (
      <AdminLayout title="Telegram Bot">
        <div className="space-y-6">
          <Skeleton className="h-48" />
          <Skeleton className="h-32" />
        </div>
      </AdminLayout>
    );
  }

  const isWebhookActive = webhookInfo?.url && webhookInfo.url.length > 0;

  return (
    <AdminLayout title="Telegram Bot">
      <div className="space-y-6">
        {/* Bot Info */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}>
          <Card>
            <CardHeader>
              <div className="flex items-center gap-4">
                <div className="w-12 h-12 rounded-xl bg-blue-500/10 flex items-center justify-center">
                  <Bot className="w-6 h-6 text-blue-500" />
                </div>
                <div>
                  <CardTitle>@VPNTeaBot</CardTitle>
                  <CardDescription>Telegram Bot для VPN TEA</CardDescription>
                </div>
              </div>
            </CardHeader>
            <CardContent>
              <div className="grid gap-4 md:grid-cols-2">
                <div className="p-4 rounded-xl bg-muted/50">
                  <p className="text-sm text-muted-foreground mb-1">Bot Username</p>
                  <p className="font-mono">@VPNTeaBot</p>
                </div>
                <div className="p-4 rounded-xl bg-muted/50">
                  <p className="text-sm text-muted-foreground mb-1">Status</p>
                  <Badge variant={isWebhookActive ? "default" : "secondary"}>
                    {isWebhookActive ? "Active" : "Inactive"}
                  </Badge>
                </div>
              </div>
            </CardContent>
          </Card>
        </motion.div>

        {/* Webhook Status */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }}>
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <Webhook className="w-5 h-5 text-muted-foreground" />
                  <CardTitle className="text-lg">Webhook Status</CardTitle>
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={fetchWebhookInfo}
                  disabled={actionLoading}
                >
                  <RefreshCw className={`w-4 h-4 ${actionLoading ? 'animate-spin' : ''}`} />
                </Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex items-center gap-3 p-4 rounded-xl bg-muted/50">
                {isWebhookActive ? (
                  <CheckCircle className="w-6 h-6 text-green-500" />
                ) : (
                  <XCircle className="w-6 h-6 text-red-500" />
                )}
                <div className="flex-1">
                  <p className="font-medium">
                    {isWebhookActive ? "Webhook Active" : "Webhook Not Set"}
                  </p>
                  {webhookInfo?.url && (
                    <p className="text-sm text-muted-foreground font-mono break-all">
                      {webhookInfo.url}
                    </p>
                  )}
                </div>
              </div>

              {webhookInfo && (
                <div className="grid gap-3 md:grid-cols-3">
                  <div className="p-3 rounded-lg bg-muted/30">
                    <p className="text-xs text-muted-foreground">Pending Updates</p>
                    <p className="font-semibold">{webhookInfo.pending_update_count || 0}</p>
                  </div>
                  <div className="p-3 rounded-lg bg-muted/30">
                    <p className="text-xs text-muted-foreground">Max Connections</p>
                    <p className="font-semibold">{webhookInfo.max_connections || '-'}</p>
                  </div>
                  <div className="p-3 rounded-lg bg-muted/30">
                    <p className="text-xs text-muted-foreground">IP Address</p>
                    <p className="font-semibold text-xs">{webhookInfo.ip_address || '-'}</p>
                  </div>
                </div>
              )}

              <div className="flex gap-3 pt-2">
                <Button
                  onClick={handleSetWebhook}
                  disabled={actionLoading}
                  className="flex-1"
                >
                  {actionLoading ? (
                    <RefreshCw className="w-4 h-4 animate-spin mr-2" />
                  ) : (
                    <Webhook className="w-4 h-4 mr-2" />
                  )}
                  {isWebhookActive ? "Update Webhook" : "Set Webhook"}
                </Button>
                {isWebhookActive && (
                  <Button
                    variant="destructive"
                    onClick={handleDeleteWebhook}
                    disabled={actionLoading}
                  >
                    <Trash2 className="w-4 h-4 mr-2" />
                    Delete
                  </Button>
                )}
              </div>
            </CardContent>
          </Card>
        </motion.div>

        {/* Broadcast Messages */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.15 }}>
          <Card>
            <CardHeader>
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-green-500/10 flex items-center justify-center">
                  <Send className="w-5 h-5 text-green-500" />
                </div>
                <div>
                  <CardTitle className="text-lg">Рассылка сообщений</CardTitle>
                  <CardDescription>Отправка новостей и уведомлений пользователям</CardDescription>
                </div>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              {/* Target Selection */}
              <div className="flex items-center justify-between p-4 rounded-xl bg-muted/50">
                <div className="flex items-center gap-3">
                  {sendToAll ? (
                    <Users className="w-5 h-5 text-blue-500" />
                  ) : (
                    <User className="w-5 h-5 text-orange-500" />
                  )}
                  <div>
                    <p className="font-medium">
                      {sendToAll ? "Всем пользователям" : "Одному пользователю"}
                    </p>
                    <p className="text-sm text-muted-foreground">
                      {sendToAll
                        ? "Отправить всем с активным Telegram"
                        : "Отправить конкретному пользователю"}
                    </p>
                  </div>
                </div>
                <Switch
                  checked={sendToAll}
                  onCheckedChange={setSendToAll}
                  data-testid="broadcast-toggle"
                />
              </div>

              {/* Target Telegram ID (when not sending to all) */}
              {!sendToAll && (
                <div className="space-y-2">
                  <Label htmlFor="targetId">Telegram ID пользователя</Label>
                  <Input
                    id="targetId"
                    placeholder="Например: 316629757"
                    value={targetTelegramId}
                    onChange={(e) => setTargetTelegramId(e.target.value)}
                    data-testid="target-telegram-id"
                  />
                </div>
              )}

              {/* Message Input */}
              <div className="space-y-2">
                <Label htmlFor="message">Текст сообщения (HTML поддерживается)</Label>
                <Textarea
                  id="message"
                  placeholder="Введите текст сообщения...

Поддерживаемые теги:
<b>жирный</b>
<i>курсив</i>
<code>код</code>
<a href='url'>ссылка</a>"
                  value={broadcastMessage}
                  onChange={(e) => setBroadcastMessage(e.target.value)}
                  className="min-h-[150px] font-mono text-sm"
                  data-testid="broadcast-message"
                />
              </div>

              {/* Quick Templates */}
              <div className="space-y-2">
                <Label className="text-xs text-muted-foreground">Быстрые шаблоны:</Label>
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => insertTemplate(`🍵 <b>VPN TEA — Новости!</b>

✨ Текст новости здесь...

#VPNTea`)}
                  >
                    📰 Новость
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => insertTemplate(`⚠️ <b>Техническое обслуживание</b>

Сегодня с XX:XX до XX:XX (МСК) возможны кратковременные перебои в работе VPN.

Приносим извинения за неудобства!`)}
                  >
                    🔧 Техработы
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => insertTemplate(`🎉 <b>Акция!</b>

🔥 Скидка XX% на все тарифы!

Промокод: <code>PROMO</code>

Действует до XX.XX.XXXX`)}
                  >
                    🎁 Акция
                  </Button>
                </div>
              </div>

              {/* Send Button */}
              <Button
                className="w-full"
                onClick={handleBroadcast}
                disabled={broadcasting || !broadcastMessage.trim()}
                data-testid="send-broadcast-btn"
              >
                {broadcasting ? (
                  <>
                    <RefreshCw className="w-4 h-4 animate-spin mr-2" />
                    Отправка...
                  </>
                ) : (
                  <>
                    <Send className="w-4 h-4 mr-2" />
                    {sendToAll ? "Отправить всем" : "Отправить"}
                  </>
                )}
              </Button>

              {/* Result */}
              {broadcastResult && (
                <div className="p-4 rounded-xl bg-muted/50 space-y-3">
                  <div className="flex items-center gap-2">
                    <MessageSquare className="w-5 h-5 text-muted-foreground" />
                    <span className="font-medium">Результат рассылки</span>
                  </div>
                  <div className="grid grid-cols-3 gap-3 text-center">
                    <div className="p-3 rounded-lg bg-background">
                      <p className="text-2xl font-bold">{broadcastResult.total_recipients}</p>
                      <p className="text-xs text-muted-foreground">Всего</p>
                    </div>
                    <div className="p-3 rounded-lg bg-green-500/10">
                      <p className="text-2xl font-bold text-green-500">{broadcastResult.sent}</p>
                      <p className="text-xs text-muted-foreground">Отправлено</p>
                    </div>
                    <div className="p-3 rounded-lg bg-red-500/10">
                      <p className="text-2xl font-bold text-red-500">{broadcastResult.failed}</p>
                      <p className="text-xs text-muted-foreground">Ошибок</p>
                    </div>
                  </div>

                  {broadcastResult.errors && broadcastResult.errors.length > 0 && (
                    <div className="mt-3">
                      <p className="text-sm text-muted-foreground mb-2">Ошибки:</p>
                      <div className="max-h-32 overflow-auto space-y-1">
                        {broadcastResult.errors.slice(0, 5).map((err, idx) => (
                          <div key={idx} className="text-xs p-2 rounded bg-red-500/5 text-red-500">
                            {err.telegram_id}: {err.error}
                          </div>
                        ))}
                        {broadcastResult.errors.length > 5 && (
                          <p className="text-xs text-muted-foreground">
                            ...и ещё {broadcastResult.errors.length - 5} ошибок
                          </p>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </CardContent>
          </Card>
        </motion.div>

        {/* Commands Info */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 }}>
          <Card>
            <CardHeader>
              <CardTitle className="text-lg">Bot Commands</CardTitle>
              <CardDescription>Available commands for users</CardDescription>
            </CardHeader>
            <CardContent>
              <div className="space-y-3">
                {[
                  { cmd: "/start", desc: "Показать главное меню с WebApp кнопками" },
                  { cmd: "/help", desc: "Справка по использованию VPN" },
                  { cmd: "/status", desc: "Показать статус активных VPN подписок" },
                ].map((item) => (
                  <div key={item.cmd} className="flex items-start gap-3 p-3 rounded-lg bg-muted/30">
                    <code className="px-2 py-1 rounded bg-muted font-mono text-sm">{item.cmd}</code>
                    <p className="text-sm text-muted-foreground pt-0.5">{item.desc}</p>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </motion.div>

        {/* Broadcast History */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.25 }}>
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-xl bg-purple-500/10 flex items-center justify-center">
                    <History className="w-5 h-5 text-purple-500" />
                  </div>
                  <div>
                    <CardTitle className="text-lg">История рассылок</CardTitle>
                    <CardDescription>Последние отправленные сообщения</CardDescription>
                  </div>
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={fetchBroadcastHistory}
                  disabled={historyLoading}
                >
                  <RefreshCw className={`w-4 h-4 ${historyLoading ? 'animate-spin' : ''}`} />
                </Button>
              </div>
            </CardHeader>
            <CardContent>
              {historyLoading ? (
                <div className="space-y-3">
                  <Skeleton className="h-16" />
                  <Skeleton className="h-16" />
                  <Skeleton className="h-16" />
                </div>
              ) : broadcastHistory.length === 0 ? (
                <div className="text-center py-8 text-muted-foreground">
                  <History className="w-12 h-12 mx-auto mb-3 opacity-30" />
                  <p>История рассылок пуста</p>
                  <p className="text-sm">Отправьте первое сообщение выше</p>
                </div>
              ) : (
                <div className="space-y-3 max-h-[400px] overflow-auto">
                  {broadcastHistory.map((item, idx) => (
                    <div
                      key={item.id || idx}
                      className="p-4 rounded-xl bg-muted/30 space-y-2"
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex-1 min-w-0">
                          <p className="text-sm font-medium line-clamp-2">
                            {item.message?.replace(/<[^>]*>/g, '').substring(0, 100)}
                            {item.message?.length > 100 ? '...' : ''}
                          </p>
                        </div>
                        {getTargetTypeBadge(item.target_type)}
                      </div>

                      <div className="flex items-center gap-4 text-xs text-muted-foreground">
                        <div className="flex items-center gap-1">
                          <Clock className="w-3 h-3" />
                          {formatDate(item.created_at)}
                        </div>
                        <div className="flex items-center gap-1">
                          <Users className="w-3 h-3" />
                          {item.total_recipients}
                        </div>
                        <div className="flex items-center gap-1 text-green-500">
                          <CheckCircle className="w-3 h-3" />
                          {item.sent}
                        </div>
                        {item.failed > 0 && (
                          <div className="flex items-center gap-1 text-red-500">
                            <XCircle className="w-3 h-3" />
                            {item.failed}
                          </div>
                        )}
                        {item.target_telegram_id && (
                          <div className="font-mono text-xs">
                            ID: {item.target_telegram_id}
                          </div>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </motion.div>

        {/* Notifications Info */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.3 }}>
          <Card>
            <CardHeader>
              <CardTitle className="text-lg">Automated Notifications</CardTitle>
              <CardDescription>Bot sends these messages automatically</CardDescription>
            </CardHeader>
            <CardContent>
              <div className="space-y-3">
                {[
                  { event: "Certificate Ready", desc: "Когда VPN сертификат создан" },
                  { event: "Payment Success", desc: "После успешной оплаты" },
                  { event: "Payment Failed", desc: "Если оплата не прошла" },
                  { event: "Expiry Reminder", desc: "За 7, 3 и 1 день до истечения" },
                  { event: "Subscription Expired", desc: "Когда подписка истекла" },
                ].map((item) => (
                  <div key={item.event} className="flex items-start gap-3 p-3 rounded-lg bg-muted/30">
                    <Badge variant="outline">{item.event}</Badge>
                    <p className="text-sm text-muted-foreground">{item.desc}</p>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </motion.div>
      </div>
    </AdminLayout>
  );
};

export default AdminTelegram;
