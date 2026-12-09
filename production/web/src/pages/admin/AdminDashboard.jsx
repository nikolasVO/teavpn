import { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import axios from "axios";
import { motion } from "framer-motion";
import {
  LayoutDashboard, Server, CreditCard, Users, ShoppingCart, Tag,
  LogOut, TrendingUp, Activity, DollarSign, Shield, Bot, Clock, Leaf, Eye,
  Wifi, AlertTriangle, RefreshCw, Router, Network
} from "lucide-react";
import { toast } from "sonner";
import {
  LineChart, Line, AreaChart, Area, XAxis, YAxis, CartesianGrid,
  Tooltip, ResponsiveContainer, Legend
} from "recharts";

import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "../../components/ui/card";
import { Button } from "../../components/ui/button";
import { Progress } from "../../components/ui/progress";
import { Skeleton } from "../../components/ui/skeleton";
import { Badge } from "../../components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../components/ui/tabs";
import { useAdminAuth, API } from "../../App";

const AdminLayout = ({ children, title }) => {
  const { admin, adminLogout } = useAdminAuth();

  const navItems = [
    { icon: LayoutDashboard, label: "Dashboard", href: "/admin" },
    { icon: Leaf, label: "TEA CLUB", href: "/admin/club" },
    { icon: Eye, label: "Мониторинг", href: "/admin/monitoring" },
    { icon: Server, label: "Servers", href: "/admin/servers" },
    { icon: Network, label: "VPN Infrastructure", href: "/admin/infrastructure" },
    { icon: Router, label: "Роутеры", href: "/admin/routers" },
    { icon: CreditCard, label: "Plans", href: "/admin/plans" },
    { icon: ShoppingCart, label: "Orders", href: "/admin/orders" },
    { icon: Users, label: "Users", href: "/admin/users" },
    { icon: Tag, label: "Promo Codes", href: "/admin/promo-codes" },
    { icon: Bot, label: "Telegram Bot", href: "/admin/telegram" },
    { icon: Clock, label: "Scheduler", href: "/admin/scheduler" },
  ];

  return (
    <div className="min-h-screen bg-background">
      {/* Sidebar */}
      <aside className="fixed left-0 top-0 z-40 h-screen w-64 border-r border-border bg-card hidden lg:block">
        <div className="flex h-full flex-col">
          <div className="flex items-center gap-3 p-6 border-b border-border">
            <div className="w-10 h-10 rounded-xl bg-accent flex items-center justify-center">
              <Shield className="w-5 h-5 text-accent-foreground" />
            </div>
            <div>
              <p className="font-semibold">VPN Shop</p>
              <p className="text-xs text-muted-foreground">Admin Panel</p>
            </div>
          </div>

          <nav className="flex-1 p-4 space-y-1">
            <a href="/admin/office/" className="flex items-center gap-3 px-4 py-3 rounded-xl bg-muted text-foreground">
              <LayoutDashboard className="w-5 h-5" /><span>Кабинет бизнеса</span>
            </a>
            {navItems.map((item) => (
              <Link
                key={item.href}
                to={item.href}
                className="flex items-center gap-3 px-4 py-3 rounded-xl text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
              >
                <item.icon className="w-5 h-5" />
                <span>{item.label}</span>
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

      {/* Mobile Header */}
      <header className="lg:hidden sticky top-0 z-50 bg-background/80 backdrop-blur-xl border-b border-border">
        <div className="flex items-center justify-between p-4">
          <div className="flex items-center gap-3">
            <Shield className="w-6 h-6 text-accent" />
            <span className="font-semibold">Admin</span>
          </div>
          <Button variant="ghost" size="sm" onClick={adminLogout}>
            <LogOut className="w-5 h-5" />
          </Button>
        </div>
        <nav className="flex overflow-x-auto p-2 gap-2">
          <a href="/admin/office/" className="flex items-center gap-2 px-4 py-2 rounded-lg bg-muted text-sm whitespace-nowrap">
            Кабинет бизнеса
          </a>
          {navItems.map((item) => (
            <Link
              key={item.href}
              to={item.href}
              className="flex items-center gap-2 px-4 py-2 rounded-lg bg-muted text-sm whitespace-nowrap"
            >
              <item.icon className="w-4 h-4" />
              {item.label}
            </Link>
          ))}
        </nav>
      </header>

      {/* Main Content */}
      <main className="lg:ml-64 min-h-screen">
        <div className="container-admin py-8">
          <h1 className="text-3xl font-bold mb-8">{title}</h1>
          {children}
        </div>
      </main>
    </div>
  );
};

const AdminDashboard = () => {
  const { adminLogout } = useAdminAuth();
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [stabilityData, setStabilityData] = useState(null);
  const [connectedUsersData, setConnectedUsersData] = useState(null);
  const [chartsLoading, setChartsLoading] = useState(true);
  const [selectedPeriod, setSelectedPeriod] = useState(7);

  const token = localStorage.getItem("vpn_admin_token");
  const headers = { Authorization: `Bearer ${token}` };

  useEffect(() => {
    fetchStats();
    fetchChartData();
  }, []);

  useEffect(() => {
    fetchChartData();
  }, [selectedPeriod]);

  const fetchStats = async () => {
    try {
      const response = await axios.get(`${API}/admin/stats`, { headers });
      setStats(response.data);
    } catch (error) {
      if (error.response?.status === 401 || error.response?.status === 403) {
        toast.error("Сессия истекла. Войдите заново.");
        adminLogout();
      } else {
        toast.error("Ошибка загрузки данных");
      }
    } finally {
      setLoading(false);
    }
  };

  const fetchChartData = async () => {
    setChartsLoading(true);
    try {
      const [stabilityRes, usersRes] = await Promise.all([
        axios.get(`${API}/admin/metrics/system-stability`, {
          headers,
          params: { days: selectedPeriod }
        }).catch(() => ({ data: { metrics: [], summary: {} } })),
        axios.get(`${API}/admin/metrics/connected-users`, {
          headers,
          params: { days: selectedPeriod }
        }).catch(() => ({ data: { data_points: [], summary: {} } }))
      ]);

      setStabilityData(stabilityRes.data);
      setConnectedUsersData(usersRes.data);
    } catch (error) {
      console.error("Error fetching chart data:", error);
    } finally {
      setChartsLoading(false);
    }
  };

  // Format data for charts - aggregate by day for cleaner display
  const formatChartData = (metrics, dataPoints) => {
    if (!metrics?.length && !dataPoints?.length) return [];

    const dailyData = {};

    // Process stability metrics
    metrics?.forEach(m => {
      const date = m.hour?.substring(0, 10) || m.timestamp?.substring(0, 10);
      if (!date) return;

      if (!dailyData[date]) {
        dailyData[date] = {
          date,
          uptime: [],
          connections: 0,
          errors: 0,
          connected_users: 0
        };
      }
      dailyData[date].uptime.push(m.uptime || 100);
      dailyData[date].connections += m.connections || 0;
      dailyData[date].errors += m.errors || 0;
    });

    // Process connected users data
    dataPoints?.forEach(d => {
      const date = d.hour?.substring(0, 10) || d.timestamp?.substring(0, 10);
      if (!date) return;

      if (!dailyData[date]) {
        dailyData[date] = {
          date,
          uptime: [100],
          connections: 0,
          errors: 0,
          connected_users: 0
        };
      }
      dailyData[date].connected_users = Math.max(
        dailyData[date].connected_users,
        d.connected_users || 0
      );
    });

    // Convert to array and calculate averages
    return Object.values(dailyData)
      .map(d => ({
        date: d.date,
        displayDate: new Date(d.date).toLocaleDateString("ru", { day: "numeric", month: "short" }),
        uptime: d.uptime.length > 0
          ? Math.round(d.uptime.reduce((a, b) => a + b, 0) / d.uptime.length * 10) / 10
          : 100,
        connections: d.connections,
        errors: d.errors,
        connected_users: d.connected_users
      }))
      .sort((a, b) => a.date.localeCompare(b.date));
  };

  const chartData = formatChartData(
    stabilityData?.metrics,
    connectedUsersData?.data_points
  );

  if (loading) {
    return (
      <AdminLayout title="Dashboard">
        <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-32" />
          ))}
        </div>
      </AdminLayout>
    );
  }

  return (
    <AdminLayout title="Dashboard">
      <div className="space-y-8">
        {/* Stats Cards */}
        <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-4">
          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}>
            <Card>
              <CardHeader className="flex flex-row items-center justify-between pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground">
                  Total Users
                </CardTitle>
                <Users className="w-5 h-5 text-muted-foreground" />
              </CardHeader>
              <CardContent>
                <p className="text-3xl font-bold">{stats?.total_users || 0}</p>
              </CardContent>
            </Card>
          </motion.div>

          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }}>
            <Card>
              <CardHeader className="flex flex-row items-center justify-between pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground">
                  Active Certificates
                </CardTitle>
                <Activity className="w-5 h-5 text-muted-foreground" />
              </CardHeader>
              <CardContent>
                <p className="text-3xl font-bold">{stats?.active_certificates || 0}</p>
              </CardContent>
            </Card>
          </motion.div>

          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 }}>
            <Card>
              <CardHeader className="flex flex-row items-center justify-between pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground">
                  Online Now
                </CardTitle>
                <Wifi className="w-5 h-5 text-green-500" />
              </CardHeader>
              <CardContent>
                <p className="text-3xl font-bold text-green-500">
                  {connectedUsersData?.summary?.current_connected || 0}
                </p>
              </CardContent>
            </Card>
          </motion.div>

          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.3 }}>
            <Card>
              <CardHeader className="flex flex-row items-center justify-between pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground">
                  System Uptime
                </CardTitle>
                <Shield className="w-5 h-5 text-muted-foreground" />
              </CardHeader>
              <CardContent>
                <p className="text-3xl font-bold">
                  {stabilityData?.summary?.average_uptime?.toFixed(1) || "99.9"}%
                </p>
              </CardContent>
            </Card>
          </motion.div>
        </div>

        {/* Charts Section */}
        <div className="space-y-6">
          {/* Period Selector */}
          <div className="flex items-center justify-between">
            <h2 className="text-xl font-semibold">Системные метрики</h2>
            <div className="flex items-center gap-2">
              <Button
                variant={selectedPeriod === 7 ? "default" : "outline"}
                size="sm"
                onClick={() => setSelectedPeriod(7)}
              >
                7 дней
              </Button>
              <Button
                variant={selectedPeriod === 14 ? "default" : "outline"}
                size="sm"
                onClick={() => setSelectedPeriod(14)}
              >
                14 дней
              </Button>
              <Button
                variant={selectedPeriod === 30 ? "default" : "outline"}
                size="sm"
                onClick={() => setSelectedPeriod(30)}
              >
                30 дней
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={fetchChartData}
                disabled={chartsLoading}
              >
                <RefreshCw className={`w-4 h-4 ${chartsLoading ? 'animate-spin' : ''}`} />
              </Button>
            </div>
          </div>

          {/* System Stability Chart */}
          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.4 }}>
            <Card>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="flex items-center gap-2">
                      <Shield className="w-5 h-5 text-green-500" />
                      Стабильность системы
                    </CardTitle>
                    <CardDescription>Uptime и ошибки за период</CardDescription>
                  </div>
                  <div className="flex gap-4 text-sm">
                    <div className="flex items-center gap-2">
                      <div className="w-3 h-3 rounded-full bg-green-500" />
                      <span className="text-muted-foreground">Uptime</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="w-3 h-3 rounded-full bg-red-500" />
                      <span className="text-muted-foreground">Ошибки</span>
                    </div>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                {chartsLoading ? (
                  <Skeleton className="h-[300px] w-full" />
                ) : chartData.length > 0 ? (
                  <ResponsiveContainer width="100%" height={300}>
                    <AreaChart data={chartData}>
                      <defs>
                        <linearGradient id="uptimeGradient" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#22c55e" stopOpacity={0.3}/>
                          <stop offset="95%" stopColor="#22c55e" stopOpacity={0}/>
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="#333" />
                      <XAxis
                        dataKey="displayDate"
                        stroke="#666"
                        tick={{ fill: '#999', fontSize: 12 }}
                      />
                      <YAxis
                        yAxisId="left"
                        stroke="#666"
                        tick={{ fill: '#999', fontSize: 12 }}
                        domain={[90, 100]}
                        tickFormatter={(v) => `${v}%`}
                      />
                      <YAxis
                        yAxisId="right"
                        orientation="right"
                        stroke="#666"
                        tick={{ fill: '#999', fontSize: 12 }}
                      />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#1a1a1a',
                          border: '1px solid #333',
                          borderRadius: '8px'
                        }}
                        labelStyle={{ color: '#fff' }}
                      />
                      <Area
                        yAxisId="left"
                        type="monotone"
                        dataKey="uptime"
                        stroke="#22c55e"
                        fill="url(#uptimeGradient)"
                        strokeWidth={2}
                        name="Uptime %"
                      />
                      <Line
                        yAxisId="right"
                        type="monotone"
                        dataKey="errors"
                        stroke="#ef4444"
                        strokeWidth={2}
                        dot={{ fill: '#ef4444', r: 3 }}
                        name="Ошибки"
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="flex items-center justify-center h-[300px] text-muted-foreground">
                    <div className="text-center">
                      <Activity className="w-12 h-12 mx-auto mb-2 opacity-50" />
                      <p>Нет данных за выбранный период</p>
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          </motion.div>

          {/* Connected Users Chart */}
          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.5 }}>
            <Card>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="flex items-center gap-2">
                      <Users className="w-5 h-5 text-blue-500" />
                      Подключённые пользователи
                    </CardTitle>
                    <CardDescription>Активные VPN подключения по дням</CardDescription>
                  </div>
                  <div className="flex gap-4">
                    <Badge variant="outline" className="gap-2">
                      <Wifi className="w-3 h-3" />
                      Сейчас: {connectedUsersData?.summary?.current_connected || 0}
                    </Badge>
                    <Badge variant="secondary" className="gap-2">
                      <TrendingUp className="w-3 h-3" />
                      Пик: {connectedUsersData?.summary?.peak_users || 0}
                    </Badge>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                {chartsLoading ? (
                  <Skeleton className="h-[300px] w-full" />
                ) : chartData.length > 0 ? (
                  <ResponsiveContainer width="100%" height={300}>
                    <AreaChart data={chartData}>
                      <defs>
                        <linearGradient id="usersGradient" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.4}/>
                          <stop offset="95%" stopColor="#3b82f6" stopOpacity={0}/>
                        </linearGradient>
                        <linearGradient id="connectionsGradient" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#8b5cf6" stopOpacity={0.3}/>
                          <stop offset="95%" stopColor="#8b5cf6" stopOpacity={0}/>
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="#333" />
                      <XAxis
                        dataKey="displayDate"
                        stroke="#666"
                        tick={{ fill: '#999', fontSize: 12 }}
                      />
                      <YAxis
                        stroke="#666"
                        tick={{ fill: '#999', fontSize: 12 }}
                      />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#1a1a1a',
                          border: '1px solid #333',
                          borderRadius: '8px'
                        }}
                        labelStyle={{ color: '#fff' }}
                      />
                      <Legend />
                      <Area
                        type="monotone"
                        dataKey="connected_users"
                        stroke="#3b82f6"
                        fill="url(#usersGradient)"
                        strokeWidth={2}
                        name="Пользователей"
                      />
                      <Area
                        type="monotone"
                        dataKey="connections"
                        stroke="#8b5cf6"
                        fill="url(#connectionsGradient)"
                        strokeWidth={2}
                        name="Подключений"
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="flex items-center justify-center h-[300px] text-muted-foreground">
                    <div className="text-center">
                      <Users className="w-12 h-12 mx-auto mb-2 opacity-50" />
                      <p>Нет данных о подключениях</p>
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          </motion.div>
        </div>

        {/* Server Load */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.6 }}>
          <Card>
            <CardHeader>
              <CardTitle>Server Load</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {stats?.servers?.map((server) => {
                const load = (server.current_clients / server.max_clients) * 100;
                return (
                  <div key={server.name} className="space-y-2">
                    <div className="flex items-center justify-between text-sm">
                      <span className="font-medium">{server.name} ({server.country})</span>
                      <span className="text-muted-foreground">
                        {server.current_clients} / {server.max_clients}
                      </span>
                    </div>
                    <Progress value={load} className="h-2" />
                  </div>
                );
              })}
              {(!stats?.servers || stats.servers.length === 0) && (
                <p className="text-muted-foreground text-center py-4">No servers configured</p>
              )}
            </CardContent>
          </Card>
        </motion.div>

        {/* Revenue Summary */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.7 }}>
          <Card>
            <CardHeader>
              <CardTitle>Revenue Summary</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="grid grid-cols-3 gap-6 text-center">
                <div>
                  <p className="text-2xl font-bold">${stats?.revenue?.today?.toFixed(2) || "0.00"}</p>
                  <p className="text-sm text-muted-foreground">Today</p>
                </div>
                <div>
                  <p className="text-2xl font-bold">${stats?.revenue?.week?.toFixed(2) || "0.00"}</p>
                  <p className="text-sm text-muted-foreground">This Week</p>
                </div>
                <div>
                  <p className="text-2xl font-bold">${stats?.revenue?.month?.toFixed(2) || "0.00"}</p>
                  <p className="text-sm text-muted-foreground">This Month</p>
                </div>
              </div>
            </CardContent>
          </Card>
        </motion.div>
      </div>
    </AdminLayout>
  );
};

export { AdminLayout };
export default AdminDashboard;
