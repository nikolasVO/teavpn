import { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import axios from "axios";
import { motion, AnimatePresence } from "framer-motion";
import {
  LayoutDashboard, Server, CreditCard, Users, ShoppingCart, Tag,
  LogOut, Shield, Bot, Clock, Leaf, Eye, Globe, AlertTriangle,
  Search, Filter, ChevronRight, Bell, CheckCircle, XCircle, RefreshCw
} from "lucide-react";
import { toast } from "sonner";

import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "../../components/ui/card";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { Badge } from "../../components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../components/ui/tabs";
import { Progress } from "../../components/ui/progress";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../../components/ui/table";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "../../components/ui/dialog";
import { useAdminAuth, API } from "../../App";

const AdminLayout = ({ children, title, alertsCount = 0 }) => {
  const { admin, adminLogout } = useAdminAuth();

  const navItems = [
    { icon: LayoutDashboard, label: "Dashboard", href: "/admin" },
    { icon: Leaf, label: "TEA CLUB", href: "/admin/club" },
    { icon: Eye, label: "Мониторинг", href: "/admin/monitoring", badge: alertsCount },
    { icon: Server, label: "Servers", href: "/admin/servers" },
    { icon: CreditCard, label: "Plans", href: "/admin/plans" },
    { icon: ShoppingCart, label: "Orders", href: "/admin/orders" },
    { icon: Users, label: "Users", href: "/admin/users" },
    { icon: Tag, label: "Promo Codes", href: "/admin/promo-codes" },
    { icon: Bot, label: "Telegram Bot", href: "/admin/telegram" },
    { icon: Clock, label: "Scheduler", href: "/admin/scheduler" },
  ];

  return (
    <div className="min-h-screen bg-background">
      <aside className="fixed left-0 top-0 z-40 h-screen w-64 border-r border-border bg-card hidden lg:block">
        <div className="flex h-full flex-col">
          <div className="flex items-center gap-3 p-6 border-b border-border">
            <div className="w-10 h-10 rounded-xl bg-accent flex items-center justify-center">
              <Shield className="w-5 h-5 text-accent-foreground" />
            </div>
            <div>
              <p className="font-semibold">VPN TEA</p>
              <p className="text-xs text-muted-foreground">Admin Panel</p>
            </div>
          </div>

          <nav className="flex-1 p-4 space-y-1">
            {navItems.map((item) => (
              <Link
                key={item.href}
                to={item.href}
                className="flex items-center gap-3 px-4 py-3 rounded-xl text-muted-foreground hover:text-foreground hover:bg-muted transition-colors relative"
              >
                <item.icon className="w-5 h-5" />
                <span>{item.label}</span>
                {item.badge > 0 && (
                  <Badge variant="destructive" className="ml-auto text-xs px-2">
                    {item.badge}
                  </Badge>
                )}
              </Link>
            ))}
          </nav>

          <div className="p-4 border-t border-border">
            <Button variant="ghost" className="w-full justify-start" onClick={adminLogout}>
              <LogOut className="w-5 h-5 mr-3" />
              Logout
            </Button>
          </div>
        </div>
      </aside>

      <main className="lg:pl-64">
        <header className="sticky top-0 z-30 bg-background/80 backdrop-blur-xl border-b border-border">
          <div className="flex items-center justify-between p-6">
            <h1 className="text-2xl font-bold">{title}</h1>
          </div>
        </header>
        <div className="p-6">
          {children}
        </div>
      </main>
    </div>
  );
};

const RiskZoneBadge = ({ zone, percent }) => {
  const colors = {
    green: "bg-green-500/20 text-green-500 border-green-500/30",
    yellow: "bg-yellow-500/20 text-yellow-500 border-yellow-500/30",
    red: "bg-red-500/20 text-red-500 border-red-500/30"
  };

  const names = {
    green: "Зелёная",
    yellow: "Жёлтая",
    red: "Красная"
  };

  return (
    <Badge variant="outline" className={`${colors[zone]} border`}>
      {names[zone]} ({percent}%)
    </Badge>
  );
};

const UserVisitsDialog = ({ userId, userName, onClose }) => {
  const [visits, setVisits] = useState(null);
  const [loading, setLoading] = useState(true);
  const [blockedOnly, setBlockedOnly] = useState(false);

  useEffect(() => {
    fetchVisits();
  }, [userId, blockedOnly]);

  const fetchVisits = async () => {
    try {
      const token = localStorage.getItem("vpn_admin_token");
      const res = await axios.get(`${API}/admin/users/${userId}/visits`, {
        headers: { Authorization: `Bearer ${token}` },
        params: { blocked_only: blockedOnly, limit: 200 }
      });
      setVisits(res.data);
    } catch (err) {
      toast.error("Ошибка загрузки данных");
    } finally {
      setLoading(false);
    }
  };

  if (loading) {
    return <div className="p-8 text-center">Загрузка...</div>;
  }

  return (
    <div className="space-y-6 max-h-[70vh] overflow-y-auto">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-lg font-semibold">{userName}</h3>
          <p className="text-sm text-muted-foreground">ID: {userId}</p>
        </div>
        {visits?.risk_zone && (
          <RiskZoneBadge zone={visits.risk_zone.zone} percent={visits.risk_zone.percent} />
        )}
      </div>

      <div className="grid grid-cols-3 gap-4">
        <Card>
          <CardContent className="pt-4">
            <p className="text-2xl font-bold">{visits?.risk_zone?.total_visits || 0}</p>
            <p className="text-sm text-muted-foreground">Всего запросов</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="pt-4">
            <p className="text-2xl font-bold text-red-500">{visits?.risk_zone?.blocked_visits || 0}</p>
            <p className="text-sm text-muted-foreground">Запрещённых</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="pt-4">
            <p className="text-2xl font-bold">{visits?.top_domains?.length || 0}</p>
            <p className="text-sm text-muted-foreground">Уникальных доменов</p>
          </CardContent>
        </Card>
      </div>

      <div className="flex items-center gap-2">
        <Button
          variant={blockedOnly ? "default" : "outline"}
          size="sm"
          onClick={() => setBlockedOnly(!blockedOnly)}
        >
          <AlertTriangle className="w-4 h-4 mr-1" />
          Только запрещённые
        </Button>
      </div>

      <div>
        <h4 className="font-semibold mb-3">Топ посещаемых доменов</h4>
        <div className="space-y-2 max-h-60 overflow-y-auto">
          {visits?.top_domains?.map((domain, i) => (
            <div key={i} className="flex items-center justify-between p-2 rounded-lg bg-muted/50">
              <div className="flex items-center gap-2">
                <Globe className="w-4 h-4 text-muted-foreground" />
                <span className={domain.is_blocked ? "text-red-500" : ""}>{domain._id}</span>
                {domain.is_blocked && (
                  <Badge variant="destructive" className="text-xs">Заблокирован</Badge>
                )}
              </div>
              <span className="text-muted-foreground">{domain.count} запросов</span>
            </div>
          ))}
        </div>
      </div>

      <div>
        <h4 className="font-semibold mb-3">Последние посещения</h4>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Домен</TableHead>
              <TableHead>Статус</TableHead>
              <TableHead>Время</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {visits?.recent_visits?.slice(0, 50).map((visit, i) => (
              <TableRow key={i}>
                <TableCell className={visit.is_blocked ? "text-red-500" : ""}>
                  {visit.domain}
                </TableCell>
                <TableCell>
                  {visit.is_blocked ? (
                    <Badge variant="destructive">Заблокирован</Badge>
                  ) : (
                    <Badge variant="outline">OK</Badge>
                  )}
                </TableCell>
                <TableCell className="text-muted-foreground">
                  {new Date(visit.timestamp).toLocaleString("ru")}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  );
};

const AdminMonitoring = () => {
  const [activeTab, setActiveTab] = useState("zones");
  const [riskZones, setRiskZones] = useState(null);
  const [topSites, setTopSites] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const [alertsCount, setAlertsCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [selectedUser, setSelectedUser] = useState(null);
  const [searchDomain, setSearchDomain] = useState("");
  const [checkingDomain, setCheckingDomain] = useState(false);
  const [domainResult, setDomainResult] = useState(null);
  const [rknStats, setRknStats] = useState(null);
  const [importing, setImporting] = useState(false);
  const [wsConnected, setWsConnected] = useState(false);

  const token = localStorage.getItem("vpn_admin_token");
  const headers = { Authorization: `Bearer ${token}` };

  // WebSocket connection for real-time alerts
  useEffect(() => {
    if (!token) return;

    const wsUrl = `${API.replace('https://', 'wss://').replace('http://', 'ws://')}/ws/admin?token=${token}`;
    let ws = null;
    let reconnectTimeout = null;

    const connect = () => {
      try {
        ws = new WebSocket(wsUrl);

        ws.onopen = () => {
          console.log("Admin WebSocket connected");
          setWsConnected(true);
        };

        ws.onmessage = (event) => {
          try {
            const message = JSON.parse(event.data);
            console.log("WS message:", message);

            if (message.type === "red_zone_alert") {
              // Add new alert to the list
              const newAlert = {
                id: message.data.alert_id,
                user_id: message.data.user_id,
                user_name: message.data.user_name,
                message: message.data.message,
                type: "red_zone",
                status: "pending",
                created_at: message.timestamp
              };
              setAlerts(prev => [newAlert, ...prev]);
              setAlertsCount(prev => prev + 1);
              toast.error(
                <div>
                  <strong>🚨 Красная зона</strong>
                  <p>{message.data.user_name} - {message.data.risk_percent}%</p>
                </div>,
                { duration: 10000 }
              );
            } else if (message.type === "device_limit_blocked") {
              toast.warning(
                <div>
                  <strong>🚫 Заблокировано подключение</strong>
                  <p>{message.data.user_name} - {message.data.reason}</p>
                </div>,
                { duration: 8000 }
              );
            }
          } catch (e) {
            console.error("WS parse error:", e);
          }
        };

        ws.onclose = () => {
          console.log("Admin WebSocket disconnected");
          setWsConnected(false);
          // Reconnect after 5 seconds
          reconnectTimeout = setTimeout(connect, 5000);
        };

        ws.onerror = (error) => {
          console.error("Admin WebSocket error:", error);
        };
      } catch (e) {
        console.error("WS connection error:", e);
      }
    };

    connect();

    return () => {
      if (ws) {
        ws.close();
      }
      if (reconnectTimeout) {
        clearTimeout(reconnectTimeout);
      }
    };
  }, [token]);

  useEffect(() => {
    if (token) {
      fetchData();
    }
  }, [token]);

  const fetchData = async () => {
    if (!token) {
      console.error("No admin token available");
      setLoading(false);
      return;
    }

    setLoading(true);
    try {
      const [zonesRes, sitesRes, alertsRes, rknRes] = await Promise.all([
        axios.get(`${API}/admin/risk-zones`, { headers }).catch(e => { console.error("risk-zones error:", e); return { data: [] }; }),
        axios.get(`${API}/admin/stats/top-sites`, { headers }).catch(e => { console.error("top-sites error:", e); return { data: [] }; }),
        axios.get(`${API}/admin/alerts`, { headers, params: { status: "pending" } }).catch(e => { console.error("alerts error:", e); return { data: [] }; }),
        axios.get(`${API}/admin/rkn/stats`, { headers }).catch(e => { console.error("rkn/stats error:", e); return { data: { blocked_domains: 0, cache_size: 0 } }; })
      ]);

      console.log("RKN Stats Response:", rknRes.data);

      setRiskZones(zonesRes.data || []);
      setTopSites(sitesRes.data || []);
      // alertsRes.data is array directly, not {alerts: [], pending_count: N}
      const alertsData = Array.isArray(alertsRes.data) ? alertsRes.data : (alertsRes.data?.alerts || []);
      setAlerts(alertsData);
      setAlertsCount(alertsData.length);
      setRknStats(rknRes.data);
    } catch (err) {
      console.error("fetchData error:", err);
      toast.error("Ошибка загрузки данных");
    } finally {
      setLoading(false);
    }
  };

  const checkDomain = async () => {
    if (!searchDomain.trim()) return;

    setCheckingDomain(true);
    try {
      const res = await axios.post(`${API}/admin/rkn/check-domain`, null, {
        headers,
        params: { domain: searchDomain }
      });
      setDomainResult(res.data);
    } catch (err) {
      toast.error("Ошибка проверки домена");
    } finally {
      setCheckingDomain(false);
    }
  };

  const resolveAlert = async (alertId, action) => {
    try {
      await axios.post(`${API}/admin/alerts/${alertId}/resolve`, null, {
        headers,
        params: { action }
      });
      toast.success("Уведомление обработано");
      fetchData();
    } catch (err) {
      toast.error("Ошибка");
    }
  };

  const addBlockedDomain = async () => {
    if (!searchDomain.trim()) return;

    try {
      await axios.post(`${API}/admin/rkn/add-blocked`, null, {
        headers,
        params: { domain: searchDomain, reason: "Добавлено вручную" }
      });
      toast.success("Домен добавлен в список заблокированных");
      setDomainResult({ ...domainResult, is_blocked: true });
      fetchData(); // Refresh stats
    } catch (err) {
      toast.error("Ошибка");
    }
  };

  const importRkn = async (source = "auto") => {
    setImporting(true);
    try {
      const res = await axios.post(`${API}/admin/rkn/import`, null, {
        headers,
        params: { source }
      });
      if (res.data.success) {
        toast.success(`Импортировано ${res.data.imported} доменов`);
        fetchData(); // Refresh stats
      } else {
        toast.error(res.data.error || "Ошибка импорта");
      }
    } catch (err) {
      toast.error("Ошибка импорта РКН");
    } finally {
      setImporting(false);
    }
  };

  if (loading) {
    return (
      <AdminLayout title="DNS Мониторинг" alertsCount={alertsCount}>
        <div className="flex items-center justify-center h-64">
          <RefreshCw className="w-8 h-8 animate-spin text-muted-foreground" />
        </div>
      </AdminLayout>
    );
  }

  return (
    <AdminLayout title="DNS Мониторинг" alertsCount={alertsCount}>
      <div className="space-y-6">
        {/* WebSocket Status */}
        <div className="flex justify-end">
          <Badge
            variant={wsConnected ? "default" : "secondary"}
            className={`gap-2 ${wsConnected ? "bg-green-500/20 text-green-500" : "bg-gray-500/20 text-gray-400"}`}
          >
            <span className={`w-2 h-2 rounded-full ${wsConnected ? "bg-green-500 animate-pulse" : "bg-gray-400"}`} />
            {wsConnected ? "Live" : "Offline"}
          </Badge>
        </div>

        {/* Alerts Banner */}
        {alerts.length > 0 && (
          <motion.div
            initial={{ opacity: 0, y: -20 }}
            animate={{ opacity: 1, y: 0 }}
          >
            <Card className="border-red-500/50 bg-red-500/10">
              <CardHeader className="pb-3">
                <div className="flex items-center gap-2">
                  <Bell className="w-5 h-5 text-red-500" />
                  <CardTitle className="text-red-500">
                    Требуется внимание ({alerts.length})
                  </CardTitle>
                </div>
              </CardHeader>
              <CardContent>
                <div className="space-y-3">
                  {alerts.slice(0, 5).map((alert) => (
                    <div key={alert.id} className="flex items-center justify-between p-3 rounded-lg bg-background/50">
                      <div>
                        <p className="font-medium">{alert.user_name}</p>
                        <p className="text-sm text-muted-foreground">{alert.message}</p>
                      </div>
                      <div className="flex gap-2">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => setSelectedUser({ id: alert.user_id, name: alert.user_name })}
                        >
                          <Eye className="w-4 h-4 mr-1" />
                          Подробнее
                        </Button>
                        <Button
                          size="sm"
                          variant="destructive"
                          onClick={() => resolveAlert(alert.id, "user_blocked")}
                        >
                          Заблокировать
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => resolveAlert(alert.id, "dismissed")}
                        >
                          <XCircle className="w-4 h-4" />
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          </motion.div>
        )}

        {/* Stats Cards */}
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <Card>
            <CardContent className="pt-6">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-2xl font-bold">{topSites?.stats?.total_queries || 0}</p>
                  <p className="text-sm text-muted-foreground">Всего DNS запросов</p>
                </div>
                <Globe className="w-8 h-8 text-muted-foreground" />
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-6">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-2xl font-bold text-red-500">{topSites?.stats?.blocked_queries || 0}</p>
                  <p className="text-sm text-muted-foreground">Запрещённых ({topSites?.stats?.blocked_percent || 0}%)</p>
                </div>
                <AlertTriangle className="w-8 h-8 text-red-500" />
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-6">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-2xl font-bold">{topSites?.stats?.unique_domains || 0}</p>
                  <p className="text-sm text-muted-foreground">Уникальных доменов</p>
                </div>
                <Search className="w-8 h-8 text-muted-foreground" />
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-6">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-2xl font-bold text-red-500">{riskZones?.counts?.red || 0}</p>
                  <p className="text-sm text-muted-foreground">Пользователей в красной зоне</p>
                </div>
                <Users className="w-8 h-8 text-red-500" />
              </div>
            </CardContent>
          </Card>
        </div>

        {/* RKN Blocklist Stats */}
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <div>
                <CardTitle>Реестр Роскомнадзора</CardTitle>
                <CardDescription>
                  Локальная база запрещённых доменов
                  {rknStats?.last_import && (
                    <span className="ml-2">
                      • Последний импорт: {new Date(rknStats.last_import.created_at).toLocaleString("ru")}
                    </span>
                  )}
                </CardDescription>
              </div>
              <Button onClick={() => importRkn("auto")} disabled={importing}>
                {importing ? (
                  <><RefreshCw className="w-4 h-4 mr-2 animate-spin" /> Импорт...</>
                ) : (
                  <><RefreshCw className="w-4 h-4 mr-2" /> Обновить реестр</>
                )}
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-3 gap-4">
              <div className="p-4 rounded-lg bg-muted">
                <p className="text-2xl font-bold">{rknStats?.blocked_domains || rknStats?.total_blocked_domains || 0}</p>
                <p className="text-sm text-muted-foreground">Заблокированных доменов</p>
              </div>
              <div className="p-4 rounded-lg bg-muted">
                <p className="text-2xl font-bold">{rknStats?.cache_size || rknStats?.cached_domains || 0}</p>
                <p className="text-sm text-muted-foreground">В кэше проверок</p>
              </div>
              <div className="p-4 rounded-lg bg-muted">
                <p className="text-2xl font-bold">{rknStats?.last_import?.imported_count || 0}</p>
                <p className="text-sm text-muted-foreground">Последний импорт</p>
              </div>
            </div>
            {rknStats?.by_source && Object.keys(rknStats.by_source).length > 0 && (
              <div className="mt-4">
                <p className="text-sm text-muted-foreground mb-2">По источникам:</p>
                <div className="flex gap-2 flex-wrap">
                  {Object.entries(rknStats.by_source).map(([source, count]) => (
                    <Badge key={source} variant="outline">
                      {source}: {count}
                    </Badge>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Domain Check */}
        <Card>
          <CardHeader>
            <CardTitle>Проверка домена (РКН)</CardTitle>
            <CardDescription>Проверить сайт на наличие в реестре Роскомнадзора</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="flex gap-2">
              <Input
                placeholder="example.com"
                value={searchDomain}
                onChange={(e) => setSearchDomain(e.target.value)}
                onKeyPress={(e) => e.key === "Enter" && checkDomain()}
              />
              <Button onClick={checkDomain} disabled={checkingDomain}>
                {checkingDomain ? <RefreshCw className="w-4 h-4 animate-spin" /> : "Проверить"}
              </Button>
            </div>

            {domainResult && (
              <motion.div
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                className="mt-4 p-4 rounded-lg bg-muted"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    {domainResult.is_blocked ? (
                      <XCircle className="w-6 h-6 text-red-500" />
                    ) : (
                      <CheckCircle className="w-6 h-6 text-green-500" />
                    )}
                    <div>
                      <p className="font-medium">{domainResult.domain}</p>
                      <p className="text-sm text-muted-foreground">
                        {domainResult.is_blocked ? "Заблокирован" : "Не заблокирован"}
                        {domainResult.block_reason && ` — ${domainResult.block_reason}`}
                      </p>
                    </div>
                  </div>
                  {!domainResult.is_blocked && (
                    <Button variant="destructive" size="sm" onClick={addBlockedDomain}>
                      Добавить в чёрный список
                    </Button>
                  )}
                </div>
              </motion.div>
            )}
          </CardContent>
        </Card>

        {/* Tabs */}
        <Tabs value={activeTab} onValueChange={setActiveTab}>
          <TabsList className="grid w-full grid-cols-3">
            <TabsTrigger value="zones">Зоны риска</TabsTrigger>
            <TabsTrigger value="top-sites">Топ-50 сайтов</TabsTrigger>
            <TabsTrigger value="blocked">Запрещённые сайты</TabsTrigger>
          </TabsList>

          {/* Risk Zones Tab */}
          <TabsContent value="zones" className="space-y-6">
            {/* Red Zone */}
            <Card className="border-red-500/30">
              <CardHeader>
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded-full bg-red-500" />
                  <CardTitle>Красная зона ({riskZones?.counts?.red || 0})</CardTitle>
                </div>
                <CardDescription>Более 15% запрещённых сайтов — требуется внимание</CardDescription>
              </CardHeader>
              <CardContent>
                {riskZones?.zones?.red?.length > 0 ? (
                  <div className="space-y-2">
                    {riskZones.zones.red.map((user) => (
                      <div
                        key={user.id}
                        className="flex items-center justify-between p-3 rounded-lg bg-red-500/10 hover:bg-red-500/20 cursor-pointer transition-colors"
                        onClick={() => setSelectedUser(user)}
                      >
                        <div>
                          <p className="font-medium">{user.name}</p>
                          <p className="text-sm text-muted-foreground">
                            {user.blocked_visits} из {user.total_visits} запросов ({user.risk_percent}%)
                          </p>
                        </div>
                        <ChevronRight className="w-5 h-5 text-muted-foreground" />
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-muted-foreground text-center py-4">Нет пользователей</p>
                )}
              </CardContent>
            </Card>

            {/* Yellow Zone */}
            <Card className="border-yellow-500/30">
              <CardHeader>
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded-full bg-yellow-500" />
                  <CardTitle>Жёлтая зона ({riskZones?.counts?.yellow || 0})</CardTitle>
                </div>
                <CardDescription>5-15% запрещённых сайтов — наблюдение</CardDescription>
              </CardHeader>
              <CardContent>
                {riskZones?.zones?.yellow?.length > 0 ? (
                  <div className="space-y-2">
                    {riskZones.zones.yellow.map((user) => (
                      <div
                        key={user.id}
                        className="flex items-center justify-between p-3 rounded-lg bg-yellow-500/10 hover:bg-yellow-500/20 cursor-pointer transition-colors"
                        onClick={() => setSelectedUser(user)}
                      >
                        <div>
                          <p className="font-medium">{user.name}</p>
                          <p className="text-sm text-muted-foreground">
                            {user.blocked_visits} из {user.total_visits} запросов ({user.risk_percent}%)
                          </p>
                        </div>
                        <ChevronRight className="w-5 h-5 text-muted-foreground" />
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-muted-foreground text-center py-4">Нет пользователей</p>
                )}
              </CardContent>
            </Card>

            {/* Green Zone */}
            <Card className="border-green-500/30">
              <CardHeader>
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded-full bg-green-500" />
                  <CardTitle>Зелёная зона ({riskZones?.counts?.green || 0})</CardTitle>
                </div>
                <CardDescription>Менее 5% запрещённых сайтов — норма</CardDescription>
              </CardHeader>
              <CardContent>
                {riskZones?.zones?.green?.length > 0 ? (
                  <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
                    {riskZones.zones.green.slice(0, 12).map((user) => (
                      <div
                        key={user.id}
                        className="flex items-center justify-between p-3 rounded-lg bg-green-500/10 hover:bg-green-500/20 cursor-pointer transition-colors"
                        onClick={() => setSelectedUser(user)}
                      >
                        <div>
                          <p className="font-medium text-sm">{user.name}</p>
                          <p className="text-xs text-muted-foreground">{user.total_visits} запросов</p>
                        </div>
                        <ChevronRight className="w-4 h-4 text-muted-foreground" />
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-muted-foreground text-center py-4">Нет пользователей</p>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          {/* Top Sites Tab */}
          <TabsContent value="top-sites">
            <Card>
              <CardHeader>
                <CardTitle>Топ-50 посещаемых сайтов</CardTitle>
              </CardHeader>
              <CardContent>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>#</TableHead>
                      <TableHead>Домен</TableHead>
                      <TableHead>Посещений</TableHead>
                      <TableHead>Пользователей</TableHead>
                      <TableHead>Статус</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {topSites?.top_sites?.map((site, i) => (
                      <TableRow key={i}>
                        <TableCell className="font-medium">{i + 1}</TableCell>
                        <TableCell className={site.is_blocked ? "text-red-500" : ""}>
                          {site.domain}
                        </TableCell>
                        <TableCell>{site.visit_count}</TableCell>
                        <TableCell>{site.unique_users_count}</TableCell>
                        <TableCell>
                          {site.is_blocked ? (
                            <Badge variant="destructive">Заблокирован</Badge>
                          ) : (
                            <Badge variant="outline">OK</Badge>
                          )}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          </TabsContent>

          {/* Blocked Sites Tab */}
          <TabsContent value="blocked">
            <Card>
              <CardHeader>
                <CardTitle>Запрещённые сайты</CardTitle>
                <CardDescription>Сайты из реестра Роскомнадзора, посещаемые пользователями</CardDescription>
              </CardHeader>
              <CardContent>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Домен</TableHead>
                      <TableHead>Посещений</TableHead>
                      <TableHead>Пользователей</TableHead>
                      <TableHead>Последний визит</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {topSites?.top_sites?.filter(s => s.is_blocked).map((site, i) => (
                      <TableRow key={i}>
                        <TableCell className="text-red-500 font-medium">{site.domain}</TableCell>
                        <TableCell>{site.visit_count}</TableCell>
                        <TableCell>{site.unique_users_count}</TableCell>
                        <TableCell className="text-muted-foreground">
                          {site.last_visit ? new Date(site.last_visit).toLocaleDateString("ru") : "-"}
                        </TableCell>
                      </TableRow>
                    ))}
                    {topSites?.top_sites?.filter(s => s.is_blocked).length === 0 && (
                      <TableRow>
                        <TableCell colSpan={4} className="text-center text-muted-foreground py-8">
                          Нет данных о посещении запрещённых сайтов
                        </TableCell>
                      </TableRow>
                    )}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>

        {/* User Visits Dialog */}
        <Dialog open={!!selectedUser} onOpenChange={(open) => !open && setSelectedUser(null)}>
          <DialogContent className="max-w-3xl">
            <DialogHeader>
              <DialogTitle>История посещений</DialogTitle>
            </DialogHeader>
            {selectedUser && (
              <UserVisitsDialog
                userId={selectedUser.id}
                userName={selectedUser.name}
                onClose={() => setSelectedUser(null)}
              />
            )}
          </DialogContent>
        </Dialog>
      </div>
    </AdminLayout>
  );
};

export default AdminMonitoring;
