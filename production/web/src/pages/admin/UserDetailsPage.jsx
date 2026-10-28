import { useState, useEffect } from "react";
import { useParams, useNavigate } from "react-router-dom";
import axios from "axios";
import { toast } from "sonner";
import {
  ArrowLeft, User, Shield, Activity, Globe, AlertTriangle,
  Clock, Wifi, Calendar, TrendingUp, Eye, Download
} from "lucide-react";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../components/ui/tabs";
import { Badge } from "../../components/ui/badge";
import { Progress } from "../../components/ui/progress";
import { AdminLayout } from "./AdminDashboard";

const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

const UserDetailsPage = () => {
  const { userId } = useParams();
  const navigate = useNavigate();
  const [loading, setLoading] = useState(true);
  const [userDetails, setUserDetails] = useState(null);
  const [activity, setActivity] = useState(null);
  const [dnsLogs, setDnsLogs] = useState(null);
  const [riskAnalysis, setRiskAnalysis] = useState(null);
  const [stats, setStats] = useState(null);
  const [activeTab, setActiveTab] = useState("overview");
  const [daysFilter, setDaysFilter] = useState(30);

  useEffect(() => {
    fetchUserData();
  }, [userId, daysFilter]);

  const fetchUserData = async () => {
    setLoading(true);
    const token = localStorage.getItem("vpn_admin_token");
    const headers = { Authorization: `Bearer ${token}` };

    try {
      // Fetch each request separately to avoid one failure blocking all
      try {
        const detailsRes = await axios.get(`${API}/admin/users/${userId}/details`, { headers });
        setUserDetails(detailsRes.data);
      } catch (e) { console.error("Details error:", e); }

      try {
        const activityRes = await axios.get(`${API}/admin/users/${userId}/activity?days=${daysFilter}`, { headers });
        setActivity(activityRes.data);
      } catch (e) { console.error("Activity error:", e); }

      try {
        const riskRes = await axios.get(`${API}/admin/users/${userId}/risk-analysis?days=${daysFilter}`, { headers });
        setRiskAnalysis(riskRes.data);
      } catch (e) { console.error("Risk error:", e); }

      try {
        const statsRes = await axios.get(`${API}/admin/users/${userId}/stats?days=${daysFilter}`, { headers });
        setStats(statsRes.data);
      } catch (e) { console.error("Stats error:", e); }
    } catch (error) {
      console.error("Fetch error:", error);
      toast.error("Ошибка загрузки данных пользователя");
    } finally {
      setLoading(false);
    }
  };

  const fetchDnsLogs = async () => {
    try {
      const token = localStorage.getItem("vpn_admin_token");
      const res = await axios.get(`${API}/admin/users/${userId}/dns?days=${daysFilter}&limit=500`, {
        headers: { Authorization: `Bearer ${token}` }
      });
      setDnsLogs(res.data);
    } catch (error) {
      toast.error("Ошибка загрузки DNS логов");
    }
  };

  const getRiskColor = (level) => {
    switch (level) {
      case "high": return "bg-red-500";
      case "medium": return "bg-yellow-500";
      default: return "bg-green-500";
    }
  };

  const getRiskBadge = (level) => {
    switch (level) {
      case "high": return <Badge variant="destructive">Высокий риск</Badge>;
      case "medium": return <Badge className="bg-yellow-500">Средний риск</Badge>;
      default: return <Badge className="bg-green-500">Низкий риск</Badge>;
    }
  };

  const getCategoryIcon = (category) => {
    switch (category) {
      case "high_risk": return "🔴";
      case "medium_risk": return "🟡";
      case "social": return "🔵";
      case "streaming": return "🟣";
      case "work": return "🟢";
      default: return "⚪";
    }
  };

  if (loading) {
    return (
      <AdminLayout>
        <div className="flex items-center justify-center h-64">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary"></div>
        </div>
      </AdminLayout>
    );
  }

  const user = userDetails?.user;

  return (
    <AdminLayout>
      <div className="space-y-6">
        {/* Header */}
        <div className="flex items-center gap-4">
          <Button variant="ghost" onClick={() => navigate("/admin/users")} data-testid="back-btn">
            <ArrowLeft className="w-4 h-4 mr-2" />
            Назад
          </Button>
          <div className="flex-1">
            <h1 className="text-2xl font-bold flex items-center gap-2">
              <User className="w-6 h-6" />
              {user?.first_name || user?.telegram_username || "Пользователь"}
            </h1>
            <p className="text-muted-foreground">ID: {user?.telegram_id}</p>
          </div>
          {riskAnalysis && getRiskBadge(riskAnalysis.risk_level)}
        </div>

        {/* Period Filter */}
        <div className="flex gap-2">
          {[7, 14, 30, 90].map((days) => (
            <Button
              key={days}
              variant={daysFilter === days ? "default" : "outline"}
              size="sm"
              onClick={() => setDaysFilter(days)}
            >
              {days} дней
            </Button>
          ))}
        </div>

        {/* Risk Score Card */}
        {riskAnalysis && (
          <Card className={`border-2 ${riskAnalysis.risk_level === 'high' ? 'border-red-500' : riskAnalysis.risk_level === 'medium' ? 'border-yellow-500' : 'border-green-500'}`}>
            <CardContent className="pt-6">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-sm text-muted-foreground">Оценка риска</p>
                  <p className="text-4xl font-bold">{riskAnalysis.risk_score}</p>
                </div>
                <div className="text-right">
                  <p className="text-sm text-muted-foreground">Всего запросов</p>
                  <p className="text-2xl font-semibold">{riskAnalysis.total_queries}</p>
                </div>
              </div>
              <Progress
                value={riskAnalysis.risk_score}
                className={`mt-4 h-2 ${getRiskColor(riskAnalysis.risk_level)}`}
              />
            </CardContent>
          </Card>
        )}

        {/* Alerts */}
        {riskAnalysis?.alerts?.length > 0 && (
          <Card className="border-red-500/50 bg-red-500/10">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-red-500">
                <AlertTriangle className="w-5 h-5" />
                Предупреждения
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {riskAnalysis.alerts.map((alert, idx) => (
                <div key={idx} className="p-3 bg-background rounded-lg border border-red-500/30">
                  <p className="font-medium">{alert.message}</p>
                  {alert.domains?.length > 0 && (
                    <p className="text-sm text-muted-foreground mt-1">
                      Домены: {alert.domains.join(", ")}
                    </p>
                  )}
                </div>
              ))}
            </CardContent>
          </Card>
        )}

        {/* Tabs */}
        <Tabs value={activeTab} onValueChange={setActiveTab}>
          <TabsList className="grid w-full grid-cols-4">
            <TabsTrigger value="overview" data-testid="tab-overview">
              <TrendingUp className="w-4 h-4 mr-2" />
              Обзор
            </TabsTrigger>
            <TabsTrigger value="activity" data-testid="tab-activity">
              <Activity className="w-4 h-4 mr-2" />
              Активность
            </TabsTrigger>
            <TabsTrigger value="dns" onClick={fetchDnsLogs} data-testid="tab-dns">
              <Globe className="w-4 h-4 mr-2" />
              Сайты
            </TabsTrigger>
            <TabsTrigger value="info" data-testid="tab-info">
              <User className="w-4 h-4 mr-2" />
              Информация
            </TabsTrigger>
          </TabsList>

          {/* Overview Tab */}
          <TabsContent value="overview" className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {/* Categories */}
              <Card>
                <CardHeader>
                  <CardTitle className="text-lg">Категории сайтов</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  {riskAnalysis?.categories?.length > 0 ? (
                    riskAnalysis.categories.map((cat) => (
                      <div key={cat.category} className="flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          <span>{getCategoryIcon(cat.category)}</span>
                          <span>{cat.label}</span>
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="text-muted-foreground">{cat.unique_domains} сайтов</span>
                          <Badge variant="secondary">{cat.count}</Badge>
                        </div>
                      </div>
                    ))
                  ) : (
                    <p className="text-muted-foreground text-center py-4">Нет данных за период</p>
                  )}
                </CardContent>
              </Card>

              {/* Top Domains */}
              <Card>
                <CardHeader>
                  <CardTitle className="text-lg">Топ посещаемых сайтов</CardTitle>
                </CardHeader>
                <CardContent className="space-y-2 max-h-64 overflow-y-auto">
                  {riskAnalysis?.top_domains?.length > 0 ? (
                    riskAnalysis.top_domains.slice(0, 10).map((d, idx) => (
                      <div key={idx} className="flex items-center justify-between py-1 border-b border-border/50">
                        <div className="flex items-center gap-2">
                          <span>{getCategoryIcon(d.category)}</span>
                          <span className="text-sm truncate max-w-[200px]">{d.domain}</span>
                        </div>
                        <Badge variant="outline">{d.count}</Badge>
                      </div>
                    ))
                  ) : (
                    <p className="text-muted-foreground text-center py-4">Нет данных</p>
                  )}
                </CardContent>
              </Card>
            </div>

            {/* Activity Chart Placeholder */}
            <Card>
              <CardHeader>
                <CardTitle className="text-lg">Активность по дням</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex items-end gap-1 h-32">
                  {stats?.daily_activity?.map((day, idx) => (
                    <div
                      key={idx}
                      className="flex-1 bg-primary/80 rounded-t hover:bg-primary transition-colors"
                      style={{ height: `${Math.min(100, (day.queries / Math.max(...stats.daily_activity.map(d => d.queries))) * 100)}%` }}
                      title={`${day.date}: ${day.queries} запросов`}
                    />
                  ))}
                </div>
                <div className="flex justify-between text-xs text-muted-foreground mt-2">
                  <span>{stats?.daily_activity?.[0]?.date}</span>
                  <span>{stats?.daily_activity?.[stats?.daily_activity?.length - 1]?.date}</span>
                </div>
              </CardContent>
            </Card>
          </TabsContent>

          {/* Activity Tab */}
          <TabsContent value="activity" className="space-y-4">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Wifi className="w-5 h-5" />
                  Активные сессии
                </CardTitle>
              </CardHeader>
              <CardContent>
                {activity?.active_sessions?.length > 0 ? (
                  <div className="space-y-2">
                    {activity.active_sessions.map((session, idx) => (
                      <div key={idx} className="flex items-center justify-between p-3 bg-green-500/10 rounded-lg border border-green-500/30">
                        <div>
                          <p className="font-medium">{session.certificate}</p>
                          <p className="text-sm text-muted-foreground">IP: {session.client_ip}</p>
                        </div>
                        <Badge className="bg-green-500">Онлайн</Badge>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-muted-foreground">Нет активных сессий</p>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Clock className="w-5 h-5" />
                  История подключений ({activity?.total_connections || 0})
                </CardTitle>
              </CardHeader>
              <CardContent className="max-h-96 overflow-y-auto">
                {activity?.connections?.length > 0 ? (
                  <div className="space-y-2">
                    {activity.connections.slice(0, 50).map((conn, idx) => (
                      <div key={idx} className="flex items-center justify-between py-2 border-b border-border/50">
                        <div>
                          <p className="text-sm">{conn.certificate}</p>
                          <p className="text-xs text-muted-foreground">{conn.client_ip}</p>
                        </div>
                        <div className="text-right">
                          <Badge variant={conn.event === "connect" ? "default" : "secondary"}>
                            {conn.event === "connect" ? "Подключение" : "Отключение"}
                          </Badge>
                          <p className="text-xs text-muted-foreground mt-1">
                            {new Date(conn.timestamp).toLocaleString()}
                          </p>
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-muted-foreground">Нет данных о подключениях</p>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          {/* DNS Tab */}
          <TabsContent value="dns" className="space-y-4">
            <Card>
              <CardHeader className="flex flex-row items-center justify-between">
                <CardTitle className="flex items-center gap-2">
                  <Globe className="w-5 h-5" />
                  DNS запросы ({dnsLogs?.total || 0})
                </CardTitle>
                <Button variant="outline" size="sm">
                  <Download className="w-4 h-4 mr-2" />
                  Экспорт
                </Button>
              </CardHeader>
              <CardContent className="max-h-[500px] overflow-y-auto">
                {dnsLogs?.dns_logs?.length > 0 ? (
                  <div className="space-y-1">
                    {dnsLogs.dns_logs.map((log, idx) => (
                      <div key={idx} className="flex items-center justify-between py-2 px-3 hover:bg-muted/50 rounded border-b border-border/30">
                        <div className="flex items-center gap-2">
                          <span>{getCategoryIcon(log.category)}</span>
                          <div>
                            <p className="text-sm font-mono">{log.domain}</p>
                            <p className="text-xs text-muted-foreground">{log.client_ip}</p>
                          </div>
                        </div>
                        <div className="text-right">
                          <Badge
                            variant={log.risk_level === "high" ? "destructive" : log.risk_level === "medium" ? "warning" : "secondary"}
                            className="text-xs"
                          >
                            {log.category}
                          </Badge>
                          <p className="text-xs text-muted-foreground mt-1">
                            {new Date(log.timestamp).toLocaleTimeString()}
                          </p>
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-muted-foreground text-center py-8">
                    Нет DNS логов за выбранный период
                  </p>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          {/* Info Tab */}
          <TabsContent value="info" className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <Card>
                <CardHeader>
                  <CardTitle className="text-lg">Информация о пользователе</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">Telegram ID</span>
                    <span className="font-mono">{user?.telegram_id}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">Username</span>
                    <span>@{user?.telegram_username || "—"}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">Имя</span>
                    <span>{user?.first_name || "—"}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">Баланс</span>
                    <span className="font-semibold">${user?.balance?.toFixed(2) || "0.00"}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">Регистрация</span>
                    <span>{user?.created_at ? new Date(user.created_at).toLocaleDateString() : "—"}</span>
                  </div>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="text-lg">Подписка</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  {user?.subscription ? (
                    <>
                      <div className="flex justify-between">
                        <span className="text-muted-foreground">Статус</span>
                        <Badge className={user.subscription.status === "active" ? "bg-green-500" : "bg-red-500"}>
                          {user.subscription.status === "active" ? "Активна" : "Неактивна"}
                        </Badge>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-muted-foreground">Тариф</span>
                        <span>{user.subscription.plan_name}</span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-muted-foreground">Действует до</span>
                        <span>{new Date(user.subscription.expires_at).toLocaleDateString()}</span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-muted-foreground">Устройств</span>
                        <span>{user.subscription.devices_limit}</span>
                      </div>
                    </>
                  ) : (
                    <p className="text-muted-foreground">Нет активной подписки</p>
                  )}
                </CardContent>
              </Card>

              <Card className="md:col-span-2">
                <CardHeader>
                  <CardTitle className="text-lg flex items-center gap-2">
                    <Shield className="w-5 h-5" />
                    Сертификаты ({userDetails?.certificates_count || 0})
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="grid gap-2">
                    {userDetails?.certificates?.map((cert, idx) => (
                      <div key={idx} className="flex items-center justify-between p-3 bg-muted/50 rounded-lg">
                        <div>
                          <p className="font-medium font-mono">{cert.common_name}</p>
                          <p className="text-sm text-muted-foreground">
                            Истекает: {cert.expires_at ? new Date(cert.expires_at).toLocaleDateString() : "—"}
                          </p>
                        </div>
                        <Badge className={cert.status === "active" ? "bg-green-500" : "bg-gray-500"}>
                          {cert.status}
                        </Badge>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>
            </div>
          </TabsContent>
        </Tabs>
      </div>
    </AdminLayout>
  );
};

export default UserDetailsPage;
