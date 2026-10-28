import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import axios from "axios";
import { motion } from "framer-motion";
import {
  ArrowLeft, Receipt, CheckCircle, XCircle, Clock,
  CreditCard, Calendar, Server, Globe, Home, User, Gift, BookOpen, Users
} from "lucide-react";
import { toast } from "sonner";

import { Card, CardContent } from "../components/ui/card";
import { Button } from "../components/ui/button";
import { Badge } from "../components/ui/badge";
import { Skeleton } from "../components/ui/skeleton";
import { useAuth, API } from "../App";
import { useLanguage } from "../i18n/LanguageProvider";

const PaymentHistoryPage = () => {
  const navigate = useNavigate();
  const { isAuthenticated, login } = useAuth();
  const { t, lang, toggleLanguage } = useLanguage();

  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchOrders();
  }, []);

  const fetchOrders = async () => {
    try {
      if (!isAuthenticated) {
        const tg = window.Telegram?.WebApp;
        const initData = tg?.initData || "dev_mode";
        await login(initData);
      }

      const response = await axios.get(`${API}/user/orders`);
      setOrders(response.data);
    } catch (error) {
      console.error("Failed to fetch orders:", error);
      toast.error(lang === 'ru' ? 'Ошибка загрузки' : 'Failed to load');
    } finally {
      setLoading(false);
    }
  };

  const getStatusBadge = (status) => {
    const statusConfig = {
      paid: {
        icon: CheckCircle,
        variant: "default",
        label: lang === 'ru' ? 'Оплачено' : 'Paid',
        className: "bg-green-500/10 text-green-500 border-green-500/20"
      },
      delivered: {
        icon: CheckCircle,
        variant: "default",
        label: lang === 'ru' ? 'Выполнено' : 'Delivered',
        className: "bg-emerald-500/10 text-emerald-500 border-emerald-500/20"
      },
      pending: {
        icon: Clock,
        variant: "secondary",
        label: lang === 'ru' ? 'Ожидание' : 'Pending',
        className: "bg-yellow-500/10 text-yellow-500 border-yellow-500/20"
      },
      failed: {
        icon: XCircle,
        variant: "destructive",
        label: lang === 'ru' ? 'Ошибка' : 'Failed',
        className: "bg-red-500/10 text-red-500 border-red-500/20"
      },
      cancelled: {
        icon: XCircle,
        variant: "outline",
        label: lang === 'ru' ? 'Отменён' : 'Cancelled',
        className: "bg-gray-500/10 text-gray-500 border-gray-500/20"
      }
    };

    const config = statusConfig[status] || statusConfig.pending;
    const Icon = config.icon;

    return (
      <Badge variant="outline" className={config.className}>
        <Icon className="w-3 h-3 mr-1" />
        {config.label}
      </Badge>
    );
  };

  const formatDate = (isoDate) => {
    if (!isoDate) return '-';
    const date = new Date(isoDate);
    return date.toLocaleDateString(lang === 'ru' ? 'ru-RU' : 'en-US', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    });
  };

  const formatAmount = (amount, currency = 'USD') => new Intl.NumberFormat('ru-RU',{style:'currency',currency}).format(amount);


  return (
    <div className="min-h-screen bg-background pb-24">
      {/* Header */}
      <header className="sticky top-0 z-40 bg-background/80 backdrop-blur-xl border-b border-border/50">
        <div className="container-app py-4 flex items-center gap-4">
          <Button variant="ghost" size="icon" className="rounded-full" onClick={() => navigate("/")} data-testid="back-btn">
            <ArrowLeft className="w-5 h-5" />
          </Button>
          <h1 className="text-xl font-medium flex-1">
            {lang === 'ru' ? 'История платежей' : 'Payment History'}
          </h1>
          <Button variant="ghost" size="sm" onClick={toggleLanguage} className="rounded-full text-muted-foreground">
            <Globe className="w-4 h-4 mr-1" />
            {lang === 'ru' ? 'EN' : 'RU'}
          </Button>
        </div>
      </header>

      {/* Content */}
      <main className="container-app py-6 space-y-4">
        {loading ? (
          <div className="space-y-4">
            {[1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-32 rounded-2xl" />
            ))}
          </div>
        ) : orders.length === 0 ? (
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            className="text-center py-16"
          >
            <Receipt className="w-16 h-16 mx-auto text-muted-foreground/50 mb-4" />
            <h2 className="text-xl font-medium mb-2">
              {lang === 'ru' ? 'Нет платежей' : 'No Payments'}
            </h2>
            <p className="text-muted-foreground mb-6">
              {lang === 'ru'
                ? 'Здесь будет отображаться история ваших покупок'
                : 'Your purchase history will appear here'}
            </p>
            <Button onClick={() => navigate("/")} data-testid="go-shop-btn">
              {lang === 'ru' ? 'Перейти в магазин' : 'Go to Shop'}
            </Button>
          </motion.div>
        ) : (
          <div className="space-y-4">
            {/* Summary */}
            <motion.div
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              className="grid grid-cols-2 gap-3"
            >
              <Card className="bg-primary/5 border-primary/20">
                <CardContent className="p-4 text-center">
                  <p className="text-2xl font-bold text-primary">
                    {orders.filter(o => o.status === 'paid' || o.status === 'delivered').length}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {lang === 'ru' ? 'Успешных' : 'Successful'}
                  </p>
                </CardContent>
              </Card>
              <Card className="bg-muted/50">
                <CardContent className="p-4 text-center">
                  <p className="text-2xl font-bold">
                    {formatAmount(
                      orders
                        .filter(o => o.status === 'paid' || o.status === 'delivered')
                        .reduce((sum, o) => sum + (o.amount || 0), 0)
                    )}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {lang === 'ru' ? 'Всего потрачено' : 'Total Spent'}
                  </p>
                </CardContent>
              </Card>
            </motion.div>

            {/* Orders List */}
            {orders.map((order, index) => (
              <motion.div
                key={order.id}
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: index * 0.05 }}
              >
                <Card className="overflow-hidden" data-testid={`order-${order.id}`}>
                  <CardContent className="p-0">
                    {/* Order Header */}
                    <div className="flex items-center justify-between p-4 border-b border-border/50">
                      <div className="flex items-center gap-3">
                        <div className={`w-10 h-10 rounded-xl flex items-center justify-center ${
                          order.status === 'paid' || order.status === 'delivered'
                            ? 'bg-primary/10'
                            : 'bg-muted'
                        }`}>
                          <CreditCard className={`w-5 h-5 ${
                            order.status === 'paid' || order.status === 'delivered'
                              ? 'text-primary'
                              : 'text-muted-foreground'
                          }`} />
                        </div>
                        <div>
                          <p className="font-medium">{order.plan_name || 'VPN Subscription'}</p>
                          <p className="text-xs text-muted-foreground">
                            #{order.id.slice(0, 8)}
                          </p>
                        </div>
                      </div>
                      {getStatusBadge(order.status)}
                    </div>

                    {/* Order Details */}
                    <div className="p-4 space-y-3">
                      <div className="flex items-center justify-between text-sm">
                        <span className="text-muted-foreground flex items-center gap-2">
                          <Calendar className="w-4 h-4" />
                          {lang === 'ru' ? 'Дата' : 'Date'}
                        </span>
                        <span>{formatDate(order.paid_at || order.created_at)}</span>
                      </div>

                      {order.server_name && (
                        <div className="flex items-center justify-between text-sm">
                          <span className="text-muted-foreground flex items-center gap-2">
                            <Server className="w-4 h-4" />
                            {lang === 'ru' ? 'Сервер' : 'Server'}
                          </span>
                          <span>{order.server_name}</span>
                        </div>
                      )}

                      <div className="flex items-center justify-between text-sm">
                        <span className="text-muted-foreground">
                          {lang === 'ru' ? 'Устройств' : 'Devices'}
                        </span>
                        <span>{order.devices || 1}</span>
                      </div>

                      <div className="flex items-center justify-between pt-2 border-t border-border/50">
                        <span className="font-medium">
                          {lang === 'ru' ? 'Сумма' : 'Amount'}
                        </span>
                        <span className="text-lg font-bold text-primary">
                          {formatAmount(order.amount, order.currency)}
                        </span>
                      </div>
                    </div>
                  </CardContent>
                </Card>
              </motion.div>
            ))}
          </div>
        )}
      </main>

      {/* Bottom Navigation */}
      <nav className="bottom-nav" data-testid="bottom-nav">
        <Button variant="ghost" className="flex-1 flex-col h-auto py-2 gap-1" onClick={() => navigate("/")}>
          <Home className="w-5 h-5" />
          <span className="text-xs">{t('nav.shop')}</span>
        </Button>
        <Button variant="ghost" className="flex-1 flex-col h-auto py-2 gap-1" onClick={() => navigate("/my-vpns")}>
          <User className="w-5 h-5" />
          <span className="text-xs">{t('nav.myVpn')}</span>
        </Button>
        <Button variant="ghost" className="flex-1 flex-col h-auto py-2 gap-1" onClick={() => navigate("/club")}>
          <Users className="w-5 h-5" />
          <span className="text-xs">{lang === 'ru' ? 'Клуб' : 'Club'}</span>
        </Button>
        <Button variant="ghost" className="flex-1 flex-col h-auto py-2 gap-1 text-primary" onClick={() => navigate("/payments")}>
          <Receipt className="w-5 h-5" />
          <span className="text-xs">{lang === 'ru' ? 'Платежи' : 'Payments'}</span>
        </Button>
      </nav>
    </div>
  );
};

export default PaymentHistoryPage;
