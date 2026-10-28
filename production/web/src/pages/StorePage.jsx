import { useState, useEffect } from "react";
import { useNavigate, Link, useLocation } from "react-router-dom";
import axios from "axios";
import { motion, AnimatePresence } from "framer-motion";
import { Leaf, Shield, Zap, Check, Minus, Plus, ArrowRight, Home, User, Gift, BookOpen, Globe, Receipt, Users, CreditCard, Smartphone, X } from "lucide-react";
import { toast } from "sonner";

import { Button } from "../components/ui/button";
import { Card, CardContent } from "../components/ui/card";
import { Input } from "../components/ui/input";
import { Badge } from "../components/ui/badge";
import { Skeleton } from "../components/ui/skeleton";
import { useAuth, API } from "../App";
import { useLanguage } from "../i18n/LanguageProvider";

const StorePage = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, login, loading: authLoading } = useAuth();
  const { t, lang, toggleLanguage } = useLanguage();

  const [servers, setServers] = useState([]);
  const [plans, setPlans] = useState([]);
  const [loading, setLoading] = useState(true);

  const [selectedServer, setSelectedServer] = useState(null);
  const [selectedPlan, setSelectedPlan] = useState(null);
  const [devices, setDevices] = useState(1);
  const [promoCode, setPromoCode] = useState("");
  const [promoDiscount, setPromoDiscount] = useState(0);
  const [promoValid, setPromoValid] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [showPaymentModal, setShowPaymentModal] = useState(false);
  const [paymentMethods, setPaymentMethods] = useState([]);
  const [pendingOrderId, setPendingOrderId] = useState(null);
  const [quote,setQuote]=useState(null);

  useEffect(() => {
    fetchData();
    fetchPaymentMethods();
  }, []);

  const fetchPaymentMethods = async () => {
    try {
      const response = await axios.get(`${API}/payment/methods`);
      setPaymentMethods(response.data.methods || []);
    } catch (error) {
      console.log("Could not fetch payment methods");
    }
  };

  const fetchData = async () => {
    try {
      const [serversRes, plansRes] = await Promise.all([
        axios.get(`${API}/servers`),
        axios.get(`${API}/plans`)
      ]);

      setServers(serversRes.data);
      setPlans(plansRes.data);

      if (serversRes.data.length > 0) {
        setSelectedServer(serversRes.data[0]);
      }

      if (plansRes.data.length > 0) {
        const popular = plansRes.data.find(p => p.popular) || plansRes.data[0];
        setSelectedPlan(popular);
        setDevices(popular.devices_included);
      }
    } catch (error) {
      toast.error(t('errors.loadFailed'));
    } finally {
      setLoading(false);
    }
  };

  const validatePromo = async () => {
    if (!promoCode) {
      toast.error(t('store.enterCode'));
      return;
    }
    if (!selectedPlan) {
      toast.error(t('errors.selectPlan'));
      return;
    }

    try {
      const amount = calculateTotal();
      const response = await axios.post(`${API}/promo/validate`, null, {
        params: { code: promoCode.trim(), amount: amount }
      });
      setPromoDiscount(response.data.discount);
      setPromoValid(true);
      toast.success(t('store.discountApplied', { amount: `${selectedPlan?.currency} ${response.data.discount.toFixed(2)}` }));
    } catch (error) {
      setPromoDiscount(0);
      setPromoValid(false);
      const errorMsg = error.response?.data?.detail || t('errors.invalidPromo');
      console.error('Promo validation error:', error.response?.status, errorMsg);
      toast.error(errorMsg);
    }
  };

  const calculateTotal = () => {
    if (!selectedPlan) return 0;
    let total = selectedPlan.price;
    const extraDevices = Math.max(0, devices - selectedPlan.devices_included);
    total += extraDevices * (selectedPlan.extra_device_price || 0);
    return total;
  };

  const calculateFinalTotal = () => {
    return Math.max(0, calculateTotal() - promoDiscount);
  };

  const handlePurchase = async () => {
    if (!selectedServer || !selectedPlan) {
      toast.error(t('errors.selectPlan'));
      return;
    }

    setProcessing(true);

    try {
      let authToken = localStorage.getItem("vpn_token");

      if (!authToken) {
        const tg = window.Telegram?.WebApp;
        const initData = tg?.initData;
        await login(initData);
        authToken = localStorage.getItem("vpn_token");
      }

      axios.defaults.headers.common['Authorization'] = `Bearer ${authToken}`;

      // Step 1: Create order
      const orderResponse = await axios.post(`${API}/orders`, {
        plan_id: selectedPlan.id,
        server_id: selectedServer.id,
        devices: devices,
        promo_code: promoValid ? promoCode : null
      });

      const orderId = orderResponse.data.id;
      setPendingOrderId(orderId);

      setQuote(orderResponse.data.quote);
      setShowPaymentModal(true);
      setProcessing(false);

    } catch (error) {
      console.error("Purchase error:", error);
      toast.error(t('errors.purchaseFailed'));
      setProcessing(false);
    }
  };

  const processPayment = async (orderId, paymentMethod) => {
    setProcessing(true);
    setShowPaymentModal(false);

    try {
      let authToken = localStorage.getItem("vpn_token");
      axios.defaults.headers.common['Authorization'] = `Bearer ${authToken}`;

      // Try to create real payment
      try {
        const paymentResponse = await axios.post(`${API}/payment/create`, {
          order_id: orderId,
          payment_method: paymentMethod,
          return_url: `${window.location.origin}/payment/callback?order=${orderId}`
        });

        // If payment URL is returned and not mock, redirect to payment page
        if (paymentResponse.data.payment_url && !paymentResponse.data.mock) {
          // For Telegram WebApp, use openLink to open in system browser
          const tg = window.Telegram?.WebApp;
          if (tg && tg.openLink) {
            tg.openLink(paymentResponse.data.payment_url);
          } else {
            window.location.href = paymentResponse.data.payment_url;
          }
          return;
        }

        // If success but no payment_url, payment was processed (e.g., balance payment)
        if (paymentResponse.data.success) {
          // Show success message if paid with balance
          if (paymentResponse.data.message === "Paid with balance") {
            toast.success(lang === 'ru'
              ? `Оплачено с баланса! Остаток: $${paymentResponse.data.balance_remaining?.toFixed(2) || 0}`
              : `Paid with balance! Remaining: $${paymentResponse.data.balance_remaining?.toFixed(2) || 0}`);
          }
          navigate(`/success/${orderId}`);
          return;
        }
      } catch (paymentError) {
        // Payment service error - show to user
        console.error("Payment error:", paymentError);
        const errorMsg = paymentError.response?.data?.detail || paymentError.response?.data?.error || t('errors.paymentFailed');
        toast.error(errorMsg);
        setProcessing(false);
        return;
      }

      toast.error('Платёж не создан. Попробуйте позже.');

    } catch (error) {
      console.error("Payment error:", error);
      toast.error(t('errors.purchaseFailed'));
    } finally {
      setProcessing(false);
    }
  };

  const handlePaymentMethodSelect = (methodId) => {
    if (pendingOrderId) {
      processPayment(pendingOrderId, methodId);
    }
  };

  // Plan names in Russian
  const getPlanName = (plan) => {
    const names = {
      '1 Month': lang === 'ru' ? '1 Месяц' : '1 Month',
      '3 Months': lang === 'ru' ? '3 Месяца' : '3 Months',
      '6 Months': lang === 'ru' ? '6 Месяцев' : '6 Months',
      '12 Months': lang === 'ru' ? '12 Месяцев' : '12 Months',
    };
    return names[plan.name] || plan.name;
  };

  if (loading || authLoading) {
    return (
      <div className="container-app space-y-6">
        <Skeleton className="h-48 w-full rounded-3xl" />
        <Skeleton className="h-32 w-full rounded-3xl" />
        <Skeleton className="h-64 w-full rounded-3xl" />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background">
      <main className="container-app space-y-8">
        {/* Language Toggle */}
        <div className="flex justify-end pt-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={toggleLanguage}
            className="rounded-full text-muted-foreground"
          >
            <Globe className="w-4 h-4 mr-1" />
            {lang === 'ru' ? 'EN' : 'RU'}
          </Button>
        </div>

        {/* Hero Section */}
        <motion.section
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          className="relative text-center pb-4"
        >
          <motion.div
            className="w-20 h-20 mx-auto mb-6 relative"
            animate={{ y: [0, -8, 0] }}
            transition={{ duration: 4, repeat: Infinity, ease: "easeInOut" }}
          >
            <div className="absolute inset-0 bg-primary/20 rounded-full blur-xl" />
            <div className="relative w-full h-full bg-gradient-to-br from-primary to-emerald-600 rounded-full flex items-center justify-center shadow-lg">
              <Leaf className="w-10 h-10 text-white" strokeWidth={1.5} />
            </div>
          </motion.div>

          <h1 className="text-4xl font-medium tracking-tight mb-3">
            VPN <span className="text-gradient-tea">TEA</span>
          </h1>
          <p className="text-muted-foreground text-lg">
            {t('slogan')}
          </p>

          <div className="flex justify-center gap-6 mt-6">
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <Shield className="w-4 h-4 text-primary" strokeWidth={1.5} />
              <span>{t('store.features.encryption')}</span>
            </div>
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <Zap className="w-4 h-4 text-primary" strokeWidth={1.5} />
              <span>{t('store.features.fast')}</span>
            </div>
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <Leaf className="w-4 h-4 text-primary" strokeWidth={1.5} />
              <span>{t('store.features.private')}</span>
            </div>
          </div>
        </motion.section>

        {/* Server Info */}
        {/* Available Locations Info */}
        {servers.length > 0 && (
          <motion.section
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.1 }}
            className="space-y-3"
          >
            <h2 className="text-2xl font-medium">{lang === 'ru' ? 'Доступные локации' : 'Available Locations'}</h2>
            <p className="text-sm text-muted-foreground mb-3">
              {lang === 'ru'
                ? 'Одна подписка — доступ ко всем серверам (VLESS)!'
                : 'One subscription — access to all servers (VLESS)!'}
            </p>

            {/* Group servers by country */}
            {(() => {
              const countryFlags = {
                'KZ': '🇰🇿',
                'DE': '🇩🇪',
                'US': '🇺🇸',
                'NL': '🇳🇱',
                'GB': '🇬🇧',
                'FR': '🇫🇷',
              };
              const countryNames = {
                'Kazakhstan': lang === 'ru' ? 'Казахстан' : 'Kazakhstan',
                'Germany': lang === 'ru' ? 'Германия' : 'Germany',
                'United States': lang === 'ru' ? 'США' : 'United States',
                'Netherlands': lang === 'ru' ? 'Нидерланды' : 'Netherlands',
              };

              // Group by country
              const byCountry = {};
              servers.forEach(s => {
                const cc = s.country_code || 'XX';
                if (!byCountry[cc]) {
                  byCountry[cc] = { country: s.country, servers: [] };
                }
                byCountry[cc].servers.push(s);
              });

              return (
                <div className="grid gap-3">
                  {Object.entries(byCountry).map(([code, data]) => {
                    const flag = countryFlags[code] || '🌍';
                    const countryName = countryNames[data.country] || data.country;
                    const hasUDP = data.servers.some(s => s.protocol === 'UDP');
                    const hasTCP = data.servers.some(s => s.protocol === 'TCP');

                    return (
                      <Card
                        key={code}
                        className="bg-primary/5 border-primary/20"
                        data-testid={`country-${code}`}
                      >
                        <CardContent className="p-4">
                          <div className="flex items-center gap-4">
                            <span className="text-3xl">{flag}</span>
                            <div className="flex-1">
                              <h3 className="font-semibold">{countryName}</h3>
                              <div className="flex gap-2 mt-1">
                                {hasUDP && (
                                  <span className="text-xs px-2 py-0.5 bg-green-500/20 text-green-600 rounded-full">
                                    UDP {lang === 'ru' ? '— быстрый' : '— fast'}
                                  </span>
                                )}
                                {hasTCP && (
                                  <span className="text-xs px-2 py-0.5 bg-blue-500/20 text-blue-600 rounded-full">
                                    TCP {lang === 'ru' ? '— стабильный' : '— stable'}
                                  </span>
                                )}
                              </div>
                            </div>
                          </div>
                        </CardContent>
                      </Card>
                    );
                  })}
                </div>
              );
            })()}
          </motion.section>
        )}

        {/* Plans */}
        <motion.section
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.2 }}
          className="space-y-4"
        >
          <h2 className="text-2xl font-medium">{t('store.choosePlan')}</h2>

          <div className="space-y-3">
            {plans.map((plan, index) => (
              <motion.div
                key={plan.id}
                initial={{ opacity: 0, x: -20 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: 0.1 * index }}
              >
                <Card
                  className={`plan-card ${selectedPlan?.id === plan.id ? "selected" : ""} ${plan.popular ? "popular" : ""}`}
                  onClick={() => {
                    setSelectedPlan(plan);
                    setDevices(plan.devices_included);
                  }}
                  data-testid={`plan-${plan.id}`}
                >
                  {plan.popular && (
                    <div className="absolute top-0 right-0">
                      <Badge className="rounded-none rounded-bl-2xl rounded-tr-3xl bg-primary text-primary-foreground px-4 py-1">
                        {t('store.bestValue')}
                      </Badge>
                    </div>
                  )}

                  <CardContent className="p-0">
                    <div className="flex items-start justify-between">
                      <div>
                        <h3 className="text-xl font-semibold font-sans">{getPlanName(plan)}</h3>
                        <p className="text-sm text-muted-foreground mt-1">
                          {plan.devices_included} {plan.devices_included > 1
                            ? (lang === 'ru' ? 'устройства' : 'devices')
                            : (lang === 'ru' ? 'устройство' : 'device')} {t('store.included')}
                        </p>
                      </div>
                      <div className="text-right">
                        <p className="text-3xl font-semibold font-sans">{plan.currency} {plan.price}</p>
                        <p className="text-xs text-muted-foreground">
                          {plan.currency} {(plan.price / (plan.duration_days / 30)).toFixed(2)}/{t('store.month')}
                        </p>
                      </div>
                    </div>

                    {selectedPlan?.id === plan.id && (
                      <motion.div
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1 }}
                        className="absolute bottom-4 right-4"
                      >
                        <div className="w-6 h-6 rounded-full bg-primary flex items-center justify-center">
                          <Check className="w-4 h-4 text-primary-foreground" strokeWidth={2} />
                        </div>
                      </motion.div>
                    )}
                  </CardContent>
                </Card>
              </motion.div>
            ))}
          </div>
        </motion.section>

        {/* Devices */}
        {selectedPlan && (
          <motion.section
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            className="space-y-4"
          >
            <h2 className="text-2xl font-medium">{t('store.devices')}</h2>
            <Card className="card-tea">
              <CardContent className="p-0 flex items-center justify-between">
                <div>
                  <p className="font-semibold font-sans">{t('store.devicesCount')}</p>
                  <p className="text-sm text-muted-foreground">
                    {t('store.extraDevice', { price: `${selectedPlan.currency} ${selectedPlan.extra_device_price}`, count: selectedPlan.devices_included })}
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <Button
                    variant="outline"
                    size="icon"
                    className="rounded-full h-10 w-10"
                    onClick={() => setDevices(Math.max(1, devices - 1))}
                    disabled={devices <= 1}
                    data-testid="devices-minus"
                  >
                    <Minus className="w-4 h-4" />
                  </Button>
                  <span className="text-xl font-semibold w-8 text-center font-sans">{devices}</span>
                  <Button
                    variant="outline"
                    size="icon"
                    className="rounded-full h-10 w-10"
                    onClick={() => setDevices(devices + 1)}
                    disabled={devices >= 10}
                    data-testid="devices-plus"
                  >
                    <Plus className="w-4 h-4" />
                  </Button>
                </div>
              </CardContent>
            </Card>
          </motion.section>
        )}

        <Card className="card-tea"><CardContent className="p-4 space-y-3"><h2 className="font-semibold">Как подключиться</h2><p className="text-sm text-muted-foreground">Оплатите подписку, дождитесь готовности профиля в «Мой VPN» и импортируйте ссылку в совместимый клиент VLESS / Xray.</p><Link className="text-primary" to="/instructions">Инструкция подключения →</Link></CardContent></Card>

        {/* Promo Code */}
        <motion.section
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          className="space-y-4"
        >
          <h2 className="text-2xl font-medium">{t('store.promoCode')}</h2>
          <div className="flex gap-3">
            <Input
              placeholder={t('store.enterCode')}
              value={promoCode}
              onChange={(e) => {
                setPromoCode(e.target.value.toUpperCase());
                setPromoValid(false);
                setPromoDiscount(0);
              }}
              className="input-tea flex-1 font-mono"
              data-testid="promo-input"
            />
            <Button
              variant="outline"
              className="rounded-full px-6"
              onClick={validatePromo}
              disabled={!promoCode || promoValid}
              data-testid="apply-promo-btn"
            >
              {t('store.apply')}
            </Button>
          </div>
          {promoValid && (
            <p className="text-sm text-primary flex items-center gap-2">
              <Check className="w-4 h-4" />
              {t('store.discountApplied', { amount: `${selectedPlan?.currency} ${promoDiscount.toFixed(2)}` })}
            </p>
          )}
        </motion.section>

        <div className="h-8" />
      </main>

      {/* Payment Method Selection Modal */}
      <AnimatePresence>
        {showPaymentModal && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black/60 backdrop-blur-sm z-[100] flex items-end justify-center"
            onClick={() => setShowPaymentModal(false)}
          >
            <motion.div
              initial={{ y: "100%" }}
              animate={{ y: 0 }}
              exit={{ y: "100%" }}
              transition={{ type: "spring", damping: 25, stiffness: 300 }}
              className="w-full max-w-md bg-background rounded-t-3xl p-6 pb-8"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex items-center justify-between mb-6">
                <h3 className="text-xl font-semibold">
                  {lang === 'ru' ? 'Выберите способ оплаты' : 'Choose Payment Method'}
                </h3>
                <Button
                  variant="ghost"
                  size="icon"
                  className="rounded-full"
                  onClick={() => setShowPaymentModal(false)}
                >
                  <X className="w-5 h-5" />
                </Button>
              </div>

              <div className="space-y-3">
                {quote && <p className="text-sm text-muted-foreground">К оплате: {(quote.provider_minor/100).toFixed(2)} RUB. С баланса: {(quote.wallet_minor/100).toFixed(2)} USD. Наценка конвертации: {quote.conversion_markup_percent}%.</p>}
                {[...paymentMethods,{id:'balance',name:'Баланс USD',name_en:'USD wallet',description:'Оплата с внутреннего баланса',icon:'wallet'}].map((method) => (
                  <Card
                    key={method.id}
                    className="cursor-pointer hover:border-primary transition-colors"
                    onClick={() => handlePaymentMethodSelect(method.id)}
                    data-testid={`payment-method-${method.id}`}
                  >
                    <CardContent className="p-4 flex items-center gap-4">
                      <div className="w-12 h-12 rounded-xl bg-primary/10 flex items-center justify-center">
                        {method.id === 'sbp' ? (
                          <Smartphone className="w-6 h-6 text-primary" />
                        ) : (
                          <CreditCard className="w-6 h-6 text-primary" />
                        )}
                      </div>
                      <div className="flex-1">
                        <h4 className="font-semibold">
                          {lang === 'ru' ? method.name : method.name_en}
                        </h4>
                        <p className="text-sm text-muted-foreground">
                          {method.description}
                        </p>
                      </div>
                      <ArrowRight className="w-5 h-5 text-muted-foreground" />
                    </CardContent>
                  </Card>
                ))}
              </div>

              <p className="text-xs text-center text-muted-foreground mt-4">
                {lang === 'ru'
                  ? 'Выберите удобный способ оплаты'
                  : 'Select your preferred payment method'}
              </p>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Bottom Purchase Bar */}
      <div className="fixed bottom-20 left-0 right-0 bg-background/80 backdrop-blur-xl border-t border-border p-4 z-50">
        <div className="max-w-md mx-auto">
          <div className="flex items-center justify-between mb-3">
            <span className="text-muted-foreground">{t('store.total')}</span>
            <div className="text-right">
              {promoDiscount > 0 && (
                <span className="text-sm text-muted-foreground line-through mr-2">
                  {selectedPlan?.currency} {calculateTotal().toFixed(2)}
                </span>
              )}
              <span className="text-2xl font-semibold font-sans">{selectedPlan?.currency} {calculateFinalTotal().toFixed(2)}</span>
            </div>
          </div>
          <div className="flex gap-2">
            <Button
              variant="outline"
              className="flex-shrink-0 gap-2"
              onClick={() => navigate("/gift")}
              data-testid="gift-btn"
            >
              <Gift className="w-5 h-5" />
              {lang === 'ru' ? 'Подарить' : 'Gift'}
            </Button>
            <Button
              className="flex-1 btn-primary"
              onClick={handlePurchase}
              disabled={!selectedServer || !selectedPlan || processing}
              data-testid="purchase-btn"
            >
              {processing ? (
                t('store.processing')
              ) : (
                <>
                  {t('store.getVpn')}
                  <ArrowRight className="w-5 h-5 ml-2" />
                </>
              )}
            </Button>
          </div>
          <p className="text-xs text-center text-muted-foreground mt-2">
            {lang === 'ru' ? 'Нажимая кнопку, вы соглашаетесь с ' : 'By clicking, you agree to the '}
            <Link to="/privacy" className="text-primary hover:underline">
              {lang === 'ru' ? 'политикой конфиденциальности' : 'privacy policy'}
            </Link>
          </p>
        </div>
      </div>

      {/* Bottom Navigation */}
      <nav className="bottom-nav">
        <Link to="/" className={`flex flex-col items-center gap-1 ${location.pathname === "/" ? "text-primary" : "text-muted-foreground"}`}>
          <Home className="w-5 h-5" strokeWidth={1.5} />
          <span className="text-xs">{t('nav.shop')}</span>
        </Link>
        <Link to="/my-vpns" className={`flex flex-col items-center gap-1 ${location.pathname === "/my-vpns" ? "text-primary" : "text-muted-foreground"}`}>
          <Globe className="w-5 h-5" strokeWidth={1.5} />
          <span className="text-xs">{t('nav.myVpn')}</span>
        </Link>
        <Link to="/gifts/history" className={`flex flex-col items-center gap-1 ${location.pathname.includes("/gift") ? "text-primary" : "text-muted-foreground"}`}>
          <Gift className="w-5 h-5" strokeWidth={1.5} />
          <span className="text-xs">{lang === 'ru' ? 'Подарки' : 'Gifts'}</span>
        </Link>
        <Link to="/club" className={`flex flex-col items-center gap-1 ${location.pathname === "/club" ? "text-primary" : "text-muted-foreground"}`}>
          <User className="w-5 h-5" strokeWidth={1.5} />
          <span className="text-xs">{lang === 'ru' ? 'Профиль' : 'Profile'}</span>
        </Link>
      </nav>
    </div>
  );
};

export default StorePage;
