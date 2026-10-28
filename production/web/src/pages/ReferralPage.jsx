import { useState, useEffect } from "react";
import { Link, useNavigate, useLocation } from "react-router-dom";
import axios from "axios";
import { motion } from "framer-motion";
import { ArrowLeft, Copy, Gift, Users, DollarSign, Share2, Home, User, BookOpen, Globe, Receipt } from "lucide-react";
import { toast } from "sonner";

import { Button } from "../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../components/ui/card";
import { Input } from "../components/ui/input";
import { Skeleton } from "../components/ui/skeleton";
import { useAuth, API } from "../App";
import { useLanguage } from "../i18n/LanguageProvider";

const ReferralPage = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, login, loading: authLoading } = useAuth();
  const { t, lang, toggleLanguage } = useLanguage();

  const [referralData, setReferralData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [applyCode, setApplyCode] = useState("");
  const [applying, setApplying] = useState(false);

  useEffect(() => {
    initAndFetch();
  }, []);

  const initAndFetch = async () => {
    try {
      if (!user) {
        const tg = window.Telegram?.WebApp;
        const initData = tg?.initData || "dev_mode";
        await login(initData);
      }

      await fetchReferralData();
    } catch (error) {
      console.error("Init error:", error);
    } finally {
      setLoading(false);
    }
  };

  const fetchReferralData = async () => {
    try {
      const response = await axios.get(`${API}/user/referrals`);
      setReferralData(response.data);
    } catch (error) {
      toast.error(t('errors.loadFailed'));
    }
  };

  const copyReferralCode = () => {
    if (referralData?.referral_code) {
      navigator.clipboard.writeText(referralData.referral_code);
      toast.success(t('common.copy'));
    }
  };

  const shareReferral = () => {
    const text = lang === 'ru'
      ? `Попробуй VPN TEA с моим кодом: ${referralData?.referral_code} и получи 10% бонус!`
      : `Try VPN TEA with my code: ${referralData?.referral_code} and get 10% bonus!`;

    if (navigator.share) {
      navigator.share({ title: "VPN TEA", text });
    } else {
      navigator.clipboard.writeText(text);
      toast.success(t('common.copy'));
    }
  };

  const applyReferralCode = async () => {
    if (!applyCode) return;

    setApplying(true);
    try {
      await axios.post(`${API}/user/apply-referral?code=${applyCode}`);
      toast.success(t('common.success'));
      setApplyCode("");
      await fetchReferralData();
    } catch (error) {
      toast.error(t('errors.invalidPromo'));
    } finally {
      setApplying(false);
    }
  };

  if (loading || authLoading) {
    return (
      <div className="container-app py-8 space-y-6">
        <Skeleton className="h-12 w-48" />
        <Skeleton className="h-32 w-full rounded-3xl" />
        <Skeleton className="h-48 w-full rounded-3xl" />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background">
      {/* Header */}
      <header className="sticky top-0 z-40 bg-background/80 backdrop-blur-xl border-b border-border/50">
        <div className="container-app py-4 flex items-center gap-4">
          <Button variant="ghost" size="icon" className="rounded-full" onClick={() => navigate("/")} data-testid="back-btn">
            <ArrowLeft className="w-5 h-5" />
          </Button>
          <h1 className="text-xl font-medium flex-1">{t('referral.title')}</h1>
          <Button variant="ghost" size="sm" onClick={toggleLanguage} className="rounded-full text-muted-foreground">
            <Globe className="w-4 h-4 mr-1" />
            {lang === 'ru' ? 'EN' : 'RU'}
          </Button>
        </div>
      </header>

      <main className="container-app py-6 space-y-6">
        {/* Hero */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          className="text-center space-y-4 pt-4"
        >
          <motion.div
            className="w-20 h-20 mx-auto relative"
            animate={{ y: [0, -8, 0] }}
            transition={{ duration: 4, repeat: Infinity }}
          >
            <div className="absolute inset-0 bg-amber-500/20 rounded-full blur-xl" />
            <div className="relative w-full h-full bg-gradient-to-br from-amber-500 to-orange-500 rounded-full flex items-center justify-center shadow-lg">
              <Gift className="w-10 h-10 text-white" strokeWidth={1.5} />
            </div>
          </motion.div>
          <h2 className="text-2xl font-medium">{t('referral.shareTheTea')}</h2>
          <p className="text-muted-foreground">
            {t('referral.earnPercent')}
          </p>
        </motion.div>

        {/* Stats */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.1 }}
          className="grid grid-cols-2 gap-4"
        >
          <Card className="card-tea">
            <CardContent className="p-4 text-center">
              <Users className="w-6 h-6 text-primary mx-auto mb-2" strokeWidth={1.5} />
              <p className="text-2xl font-semibold font-sans">{referralData?.total_referrals || 0}</p>
              <p className="text-sm text-muted-foreground">{t('referral.friends')}</p>
            </CardContent>
          </Card>
          <Card className="card-tea">
            <CardContent className="p-4 text-center">
              <DollarSign className="w-6 h-6 text-primary mx-auto mb-2" strokeWidth={1.5} />
              <p className="text-2xl font-semibold font-sans">${(referralData?.total_bonus || 0).toFixed(2)}</p>
              <p className="text-sm text-muted-foreground">{t('referral.earned')}</p>
            </CardContent>
          </Card>
        </motion.div>

        {/* Balance */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.15 }}
        >
          <Card className="card-tea bg-primary/5 border-primary/20">
            <CardContent className="p-6 text-center">
              <p className="text-sm text-muted-foreground mb-1">{t('referral.balance')}</p>
              <p className="text-4xl font-semibold text-primary font-sans">${(referralData?.balance || 0).toFixed(2)}</p>
              <p className="text-sm text-muted-foreground mt-2">
                {t('referral.appliedToNext')}
              </p>
            </CardContent>
          </Card>
        </motion.div>

        {/* Your Code */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.2 }}
        >
          <Card className="card-tea">
            <CardHeader className="pb-2">
              <CardTitle className="text-base font-sans">{t('referral.yourCode')}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex items-center gap-3">
                <div className="flex-1 p-4 rounded-xl bg-muted font-mono text-xl text-center tracking-widest">
                  {referralData?.referral_code || "------"}
                </div>
                <Button variant="outline" size="icon" className="rounded-full h-12 w-12" onClick={copyReferralCode} data-testid="copy-code-btn">
                  <Copy className="w-5 h-5" strokeWidth={1.5} />
                </Button>
              </div>
              <Button className="w-full btn-primary" onClick={shareReferral} data-testid="share-btn">
                <Share2 className="w-5 h-5 mr-2" strokeWidth={1.5} />
                {t('referral.share')}
              </Button>
            </CardContent>
          </Card>
        </motion.div>

        {/* Apply Code */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.25 }}
        >
          <Card className="card-tea">
            <CardHeader className="pb-2">
              <CardTitle className="text-base font-sans">{t('referral.gotCode')}</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="flex gap-3">
                <Input
                  placeholder={t('store.enterCode')}
                  value={applyCode}
                  onChange={(e) => setApplyCode(e.target.value.toUpperCase())}
                  className="input-tea flex-1 font-mono"
                  data-testid="apply-code-input"
                />
                <Button
                  variant="outline"
                  className="rounded-full px-6"
                  onClick={applyReferralCode}
                  disabled={!applyCode || applying}
                  data-testid="apply-code-btn"
                >
                  {t('store.apply')}
                </Button>
              </div>
            </CardContent>
          </Card>
        </motion.div>

        {/* How it Works */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.3 }}
        >
          <Card className="card-tea">
            <CardHeader className="pb-2">
              <CardTitle className="text-base font-sans">{t('referral.howItWorks')}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {[
                { step: 1, title: t('referral.step1'), desc: t('referral.step1desc') },
                { step: 2, title: t('referral.step2'), desc: t('referral.step2desc') },
                { step: 3, title: t('referral.step3'), desc: t('referral.step3desc') }
              ].map((item) => (
                <div key={item.step} className="flex items-start gap-4">
                  <div className="w-8 h-8 rounded-full bg-primary/10 flex items-center justify-center flex-shrink-0">
                    <span className="text-sm font-semibold text-primary">{item.step}</span>
                  </div>
                  <div>
                    <p className="font-medium font-sans">{item.title}</p>
                    <p className="text-sm text-muted-foreground">{item.desc}</p>
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        </motion.div>
      </main>

      {/* Bottom Navigation */}
      <nav className="bottom-nav">
        <Link to="/" className={`flex flex-col items-center gap-1 ${location.pathname === "/" ? "text-primary" : "text-muted-foreground"}`}>
          <Home className="w-5 h-5" strokeWidth={1.5} />
          <span className="text-xs">{t('nav.shop')}</span>
        </Link>
        <Link to="/my-vpns" className={`flex flex-col items-center gap-1 ${location.pathname === "/my-vpns" ? "text-primary" : "text-muted-foreground"}`}>
          <User className="w-5 h-5" strokeWidth={1.5} />
          <span className="text-xs">{t('nav.myVpn')}</span>
        </Link>
        <Link to="/payments" className={`flex flex-col items-center gap-1 ${location.pathname === "/payments" ? "text-primary" : "text-muted-foreground"}`}>
          <Receipt className="w-5 h-5" strokeWidth={1.5} />
          <span className="text-xs">{lang === 'ru' ? 'Платежи' : 'Payments'}</span>
        </Link>
        <Link to="/referral" className={`flex flex-col items-center gap-1 ${location.pathname === "/referral" ? "text-primary" : "text-muted-foreground"}`}>
          <Gift className="w-5 h-5" strokeWidth={1.5} />
          <span className="text-xs">{t('nav.invite')}</span>
        </Link>
      </nav>
    </div>
  );
};

export default ReferralPage;
