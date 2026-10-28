import { useState, useEffect } from "react";
import { Link, useNavigate, useLocation } from "react-router-dom";
import axios from "axios";
import { motion } from "framer-motion";
import {
  BarChart3, Activity, Clock, Database, Server, Calendar,
  ArrowLeft, Home, User, Users, Receipt, Globe, TrendingUp
} from "lucide-react";
import { toast } from "sonner";

import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "../components/ui/card";
import { Button } from "../components/ui/button";
import { Badge } from "../components/ui/badge";
import { Progress } from "../components/ui/progress";
import { Skeleton } from "../components/ui/skeleton";
import { useAuth, API } from "../App";
import { useLanguage } from "../i18n/LanguageProvider";

const StatsPage = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, login } = useAuth();
  const { lang, toggleLanguage } = useLanguage();

  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchStats();
  }, []);

  const fetchStats = async () => {
    try {
      if (!user) {
        const tg = window.Telegram?.WebApp;
        const initData = tg?.initData || "dev_mode";
        await login(initData);
      }

      const response = await axios.get(`${API}/stats/user/vpn`);
      setStats(response.data);
    } catch (err) {
      console.error("Failed to fetch stats:", err);
      toast.error(lang === 'ru' ? 'Ошибка загрузки статистики' : 'Failed to load statistics');
    } finally {
      setLoading(false);
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-background p-6 space-y-4">
        <Skeleton className="h-12 w-48" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-32 w-full" />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background pb-24">
      {/* Header */}
      <header className="sticky top-0 z-40 bg-background/80 backdrop-blur-lg border-b">
        <div className="container-app flex items-center gap-4 py-4">
          <Button variant="ghost" size="icon" onClick={() => navigate("/my-vpns")} className="shrink-0">
            <ArrowLeft className="w-5 h-5" />
          </Button>
          <h1 className="text-xl font-medium flex-1">
            {lang === 'ru' ? 'Статистика VPN' : 'VPN Statistics'}
          </h1>
          <Button variant="ghost" size="sm" onClick={toggleLanguage} className="rounded-full text-muted-foreground">
            <Globe className="w-4 h-4 mr-1" />
            {lang === 'ru' ? 'EN' : 'RU'}
          </Button>
        </div>
      </header>

      <main className="container-app py-6 space-y-6">
        {/* Certificates Overview */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}>
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-lg flex items-center gap-2">
                <Server className="w-5 h-5 text-primary" />
                {lang === 'ru' ? 'Сертификаты' : 'Certificates'}
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="grid grid-cols-3 gap-4">
                <div className="text-center p-3 rounded-xl bg-muted/50">
                  <p className="text-2xl font-bold text-primary">{stats?.certificates?.total || 0}</p>
                  <p className="text-xs text-muted-foreground">{lang === 'ru' ? 'Всего' : 'Total'}</p>
                </div>
                <div className="text-center p-3 rounded-xl bg-emerald-500/10">
                  <p className="text-2xl font-bold text-emerald-500">{stats?.certificates?.active || 0}</p>
                  <p className="text-xs text-muted-foreground">{lang === 'ru' ? 'Активных' : 'Active'}</p>
                </div>
                <div className="text-center p-3 rounded-xl bg-orange-500/10">
                  <p className="text-2xl font-bold text-orange-500">{stats?.certificates?.expired || 0}</p>
                  <p className="text-xs text-muted-foreground">{lang === 'ru' ? 'Истекших' : 'Expired'}</p>
                </div>
              </div>
            </CardContent>
          </Card>
        </motion.div>

        {/* Usage Stats */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.05 }}>
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-lg flex items-center gap-2">
                <Activity className="w-5 h-5 text-blue-500" />
                {lang === 'ru' ? 'Использование' : 'Usage'}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div className="p-4 rounded-xl bg-muted/50">
                  <div className="flex items-center gap-2 mb-2">
                    <Calendar className="w-4 h-4 text-muted-foreground" />
                    <span className="text-sm text-muted-foreground">
                      {lang === 'ru' ? 'Дней VPN' : 'VPN Days'}
                    </span>
                  </div>
                  <p className="text-2xl font-bold">{stats?.usage?.total_days || 0}</p>
                </div>

                <div className="p-4 rounded-xl bg-muted/50">
                  <div className="flex items-center gap-2 mb-2">
                    <TrendingUp className="w-4 h-4 text-muted-foreground" />
                    <span className="text-sm text-muted-foreground">
                      {lang === 'ru' ? 'Подключений' : 'Connections'}
                    </span>
                  </div>
                  <p className="text-2xl font-bold">{stats?.usage?.total_connections || 0}</p>
                </div>

                <div className="p-4 rounded-xl bg-muted/50">
                  <div className="flex items-center gap-2 mb-2">
                    <Database className="w-4 h-4 text-muted-foreground" />
                    <span className="text-sm text-muted-foreground">
                      {lang === 'ru' ? 'Трафик' : 'Data'}
                    </span>
                  </div>
                  <p className="text-2xl font-bold">
                    {stats?.usage?.total_data_mb > 1024
                      ? `${(stats.usage.total_data_mb / 1024).toFixed(1)} GB`
                      : `${stats?.usage?.total_data_mb || 0} MB`
                    }
                  </p>
                </div>

                <div className="p-4 rounded-xl bg-muted/50">
                  <div className="flex items-center gap-2 mb-2">
                    <Clock className="w-4 h-4 text-muted-foreground" />
                    <span className="text-sm text-muted-foreground">
                      {lang === 'ru' ? 'Время онлайн' : 'Online Time'}
                    </span>
                  </div>
                  <p className="text-2xl font-bold">
                    {stats?.usage?.total_duration_hours?.toFixed(1) || 0} {lang === 'ru' ? 'ч' : 'h'}
                  </p>
                </div>
              </div>
            </CardContent>
          </Card>
        </motion.div>

        {/* Favorite Server */}
        {stats?.favorite_server && (
          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }}>
            <Card className="bg-gradient-to-br from-primary/5 to-primary/10 border-primary/20">
              <CardHeader className="pb-3">
                <CardTitle className="text-lg flex items-center gap-2">
                  <Server className="w-5 h-5 text-primary" />
                  {lang === 'ru' ? 'Любимый сервер' : 'Favorite Server'}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-xl font-bold">{stats.favorite_server.name}</p>
                    <p className="text-sm text-muted-foreground">{stats.favorite_server.country}</p>
                  </div>
                  <Badge variant="secondary" className="text-lg px-3 py-1">
                    {stats.favorite_server.connections} {lang === 'ru' ? 'подкл.' : 'conn.'}
                  </Badge>
                </div>
              </CardContent>
            </Card>
          </motion.div>
        )}

        {/* Spending Stats */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.15 }}>
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-lg flex items-center gap-2">
                <BarChart3 className="w-5 h-5 text-emerald-500" />
                {lang === 'ru' ? 'Расходы' : 'Spending'}
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-3xl font-bold text-emerald-500">
                    {stats?.spending?.total_spent?.toLocaleString() || 0} $
                  </p>
                  <p className="text-sm text-muted-foreground">
                    {stats?.spending?.total_orders || 0} {lang === 'ru' ? 'заказов' : 'orders'}
                  </p>
                </div>
                <Button variant="outline" onClick={() => navigate("/payments")}>
                  {lang === 'ru' ? 'История' : 'History'}
                </Button>
              </div>
            </CardContent>
          </Card>
        </motion.div>

        {/* Recent Connections */}
        {stats?.recent_connections?.length > 0 && (
          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 }}>
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-lg flex items-center gap-2">
                  <Activity className="w-5 h-5 text-blue-500" />
                  {lang === 'ru' ? 'Последние подключения' : 'Recent Connections'}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="space-y-3">
                  {stats.recent_connections.map((conn, idx) => (
                    <div key={idx} className="flex items-center justify-between p-3 rounded-xl bg-muted/50">
                      <div className="flex items-center gap-3">
                        <div className={`w-2 h-2 rounded-full ${conn.action === 'connect' ? 'bg-emerald-500' : 'bg-orange-500'}`} />
                        <div>
                          <p className="text-sm font-medium">
                            {conn.action === 'connect'
                              ? (lang === 'ru' ? 'Подключение' : 'Connect')
                              : (lang === 'ru' ? 'Отключение' : 'Disconnect')
                            }
                          </p>
                          <p className="text-xs text-muted-foreground">
                            {new Date(conn.timestamp).toLocaleString()}
                          </p>
                        </div>
                      </div>
                      {conn.data_transferred_mb > 0 && (
                        <Badge variant="secondary">
                          {conn.data_transferred_mb.toFixed(1)} MB
                        </Badge>
                      )}
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          </motion.div>
        )}
      </main>

      {/* Bottom Navigation */}
      <nav className="bottom-nav">
        <Link to="/" className={`flex flex-col items-center gap-1 ${location.pathname === "/" ? "text-primary" : "text-muted-foreground"}`}>
          <Home className="w-5 h-5" strokeWidth={1.5} />
          <span className="text-xs">{lang === 'ru' ? 'Магазин' : 'Shop'}</span>
        </Link>
        <Link to="/my-vpns" className={`flex flex-col items-center gap-1 ${location.pathname === "/my-vpns" ? "text-primary" : "text-muted-foreground"}`}>
          <User className="w-5 h-5" strokeWidth={1.5} />
          <span className="text-xs">{lang === 'ru' ? 'Мой VPN' : 'My VPN'}</span>
        </Link>
        <Link to="/club" className={`flex flex-col items-center gap-1 ${location.pathname === "/club" ? "text-primary" : "text-muted-foreground"}`}>
          <Users className="w-5 h-5" strokeWidth={1.5} />
          <span className="text-xs">{lang === 'ru' ? 'Клуб' : 'Club'}</span>
        </Link>
        <Link to="/payments" className={`flex flex-col items-center gap-1 ${location.pathname === "/payments" ? "text-primary" : "text-muted-foreground"}`}>
          <Receipt className="w-5 h-5" strokeWidth={1.5} />
          <span className="text-xs">{lang === 'ru' ? 'Платежи' : 'Payments'}</span>
        </Link>
      </nav>
    </div>
  );
};

export default StatsPage;
