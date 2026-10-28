import { useState, useEffect } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import axios from "axios";
import { motion } from "framer-motion";
import {
  User, Shield, Users, Link2, Copy, Clock, CheckCircle,
  AlertTriangle, Star, ChevronRight, Home, Gift, Receipt, Globe, Leaf, Wallet, Plus, X
} from "lucide-react";
import { toast } from "sonner";

import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "../components/ui/card";
import { Button } from "../components/ui/button";
import { Badge } from "../components/ui/badge";
import { Progress } from "../components/ui/progress";
import { Skeleton } from "../components/ui/skeleton";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "../components/ui/dialog";
import { Input } from "../components/ui/input";
import { useAuth, API } from "../App";
import { useLanguage } from "../i18n/LanguageProvider";

const ClubProfilePage = () => {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { user, token, login } = useAuth();
  const { lang, toggleLanguage } = useLanguage();

  const [profile, setProfile] = useState(null);
  const [invitees, setInvitees] = useState([]);
  const [guaranteeChain, setGuaranteeChain] = useState([]);
  const [balanceData, setBalanceData] = useState({ balance: 0, bonus_history: [] });
  const [loading, setLoading] = useState(true);
  const [creatingInvite, setCreatingInvite] = useState(false);
  const [newInviteLink, setNewInviteLink] = useState(null);

  // Top-up modal state
  const [showTopUpModal, setShowTopUpModal] = useState(false);
  const [topUpAmount, setTopUpAmount] = useState("");
  const [topUpLoading, setTopUpLoading] = useState(false);

  useEffect(() => {
    fetchData();

    // Check for topup result in URL
    const topupResult = searchParams.get('topup');
    if (topupResult === 'success') {
      toast.success(lang === 'ru' ? 'Баланс успешно пополнен!' : 'Balance topped up successfully!');
      // Remove param from URL
      navigate('/club', { replace: true });
    } else if (topupResult === 'fail') {
      toast.error(lang === 'ru' ? 'Ошибка пополнения баланса' : 'Balance top-up failed');
      navigate('/club', { replace: true });
    }
  }, []);

  const fetchData = async () => {
    try {
      let authToken = token;

      if (!authToken) {
        const tg = window.Telegram?.WebApp;
        const initData = tg?.initData || "dev_mode";
        const loginResult = await login(initData);
        authToken = loginResult?.token || localStorage.getItem("vpn_token");
      }

      const headers = authToken ? { Authorization: `Bearer ${authToken}` } : {};

      const [profileRes, inviteesRes, balanceRes] = await Promise.all([
        axios.get(`${API}/club/profile`, { headers }),
        axios.get(`${API}/club/my-invitees`, { headers }),
        axios.get(`${API}/user/balance`, { headers })
      ]);

      setProfile(profileRes.data);
      setInvitees(inviteesRes.data);
      setBalanceData(balanceRes.data);

      // Get guarantee chain
      if (profileRes.data.id) {
        const chainRes = await axios.get(`${API}/club/guarantee-chain/${profileRes.data.id}`, { headers });
        setGuaranteeChain(chainRes.data);
      }
    } catch (err) {
      console.error("Failed to fetch profile:", err);
      toast.error(lang === 'ru' ? 'Ошибка загрузки' : 'Failed to load');
    } finally {
      setLoading(false);
    }
  };

  const createInvitation = async () => {
    setCreatingInvite(true);
    try {
      const response = await axios.post(`${API}/invitations/create`, {});
      setNewInviteLink(response.data.link);
      toast.success(lang === 'ru' ? 'Приглашение создано!' : 'Invitation created!');

      // Refresh profile to update invite count
      const profileRes = await axios.get(`${API}/club/profile`);
      setProfile(profileRes.data);
    } catch (err) {
      toast.error(err.response?.data?.detail || "Failed to create invitation");
    } finally {
      setCreatingInvite(false);
    }
  };

  const copyLink = () => {
    navigator.clipboard.writeText(newInviteLink);
    toast.success(lang === 'ru' ? 'Ссылка скопирована!' : 'Link copied!');
  };

  const handleTopUp = async () => {
    const amount = parseFloat(topUpAmount);
    if (isNaN(amount) || amount < 1) {
      toast.error(lang === 'ru' ? 'Минимальная сумма: $1' : 'Minimum amount: $1');
      return;
    }
    if (amount > 1000) {
      toast.error(lang === 'ru' ? 'Максимальная сумма: $1000' : 'Maximum amount: $1000');
      return;
    }

    setTopUpLoading(true);
    try {
      const response = await axios.post(`${API}/user/topup-balance`, { amount });

      if (response.data.success && response.data.payment_url) {
        // Redirect to payment page
        window.location.href = response.data.payment_url;
      } else {
        toast.error(lang === 'ru' ? 'Ошибка создания платежа' : 'Payment creation failed');
      }
    } catch (err) {
      toast.error(err.response?.data?.detail || (lang === 'ru' ? 'Ошибка пополнения' : 'Top-up failed'));
    } finally {
      setTopUpLoading(false);
    }
  };

  const quickAmounts = [5, 10, 25, 50];

  const getTrustLevelColor = (level) => {
    const colors = {
      newcomer: "bg-gray-500/10 text-gray-500",
      member: "bg-blue-500/10 text-blue-500",
      trusted: "bg-green-500/10 text-green-500",
      vip: "bg-amber-500/10 text-amber-500"
    };
    return colors[level] || colors.newcomer;
  };

  const getTrustLevelIcon = (level) => {
    if (level === "vip") return <Star className="w-4 h-4" />;
    if (level === "trusted") return <Shield className="w-4 h-4" />;
    return <User className="w-4 h-4" />;
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-background p-4">
        <div className="space-y-4">
          <Skeleton className="h-40 rounded-2xl" />
          <Skeleton className="h-32 rounded-2xl" />
          <Skeleton className="h-48 rounded-2xl" />
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background pb-24">
      {/* Header */}
      <header className="sticky top-0 z-40 bg-background/80 backdrop-blur-xl border-b border-border/50">
        <div className="container-app py-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <Leaf className="w-6 h-6 text-primary" />
            <h1 className="text-xl font-serif font-medium">TEA CLUB</h1>
          </div>
          <Button variant="ghost" size="sm" onClick={toggleLanguage} className="rounded-full text-muted-foreground">
            <Globe className="w-4 h-4 mr-1" />
            {lang === 'ru' ? 'EN' : 'RU'}
          </Button>
        </div>
      </header>

      <main className="container-app py-6 space-y-6">
        {/* Profile Card */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}>
          <Card>
            <CardContent className="pt-6">
              <div className="flex items-start gap-4">
                <div className="w-16 h-16 rounded-full bg-primary/10 flex items-center justify-center">
                  {getTrustLevelIcon(profile?.trust_level)}
                </div>
                <div className="flex-1">
                  <h2 className="text-xl font-medium">{profile?.full_name}</h2>
                  <Badge className={`mt-1 ${getTrustLevelColor(profile?.trust_level)}`}>
                    {profile?.trust_level_name}
                  </Badge>

                  <div className="mt-3 flex items-center gap-4 text-sm text-muted-foreground">
                    <span className="flex items-center gap-1">
                      <Star className="w-4 h-4" />
                      {profile?.reputation_score}
                    </span>
                    <span className="flex items-center gap-1">
                      <Users className="w-4 h-4" />
                      {profile?.invitees_count} {lang === 'ru' ? 'приглашено' : 'invited'}
                    </span>
                  </div>

                  {/* User ID for support */}
                  <div className="mt-3 pt-3 border-t border-border/50">
                    <div className="flex items-center justify-between">
                      <span className="text-xs text-muted-foreground">
                        {lang === 'ru' ? 'Ваш ID' : 'Your ID'}:
                      </span>
                      <button
                        onClick={() => {
                          const devId = localStorage.getItem("vpn_dev_client_id") || "N/A";
                          navigator.clipboard.writeText(devId);
                          toast.success(lang === 'ru' ? 'ID скопирован!' : 'ID copied!');
                        }}
                        className="flex items-center gap-1 text-xs font-mono bg-muted/50 px-2 py-1 rounded hover:bg-muted transition-colors"
                      >
                        {localStorage.getItem("vpn_dev_client_id") || "N/A"}
                        <Copy className="w-3 h-3" />
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </CardContent>
          </Card>
        </motion.div>

        {/* Balance Section */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.05 }}>
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-lg flex items-center gap-2">
                <Wallet className="w-5 h-5 text-emerald-500" />
                {lang === 'ru' ? 'Баланс' : 'Balance'}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex items-center justify-between">
                <span className="text-3xl font-bold text-emerald-500">
                  {balanceData.balance?.toLocaleString()} $
                </span>
                <Button
                  onClick={() => setShowTopUpModal(true)}
                  className="bg-emerald-500 hover:bg-emerald-600"
                  data-testid="topup-balance-btn"
                >
                  <Plus className="w-4 h-4 mr-2" />
                  {lang === 'ru' ? 'Пополнить' : 'Top Up'}
                </Button>
              </div>

              <p className="text-sm text-muted-foreground">
                {lang === 'ru'
                  ? 'Бонусы за приглашённых: 10% от каждой покупки'
                  : 'Referral bonus: 10% from each purchase'}
              </p>

              {balanceData.bonus_history?.length > 0 && (
                <div className="pt-3 border-t space-y-2">
                  <p className="text-sm font-medium">
                    {lang === 'ru' ? 'Последние бонусы' : 'Recent bonuses'}
                  </p>
                  {balanceData.bonus_history.slice(0, 3).map((bonus, idx) => (
                    <div key={idx} className="flex justify-between text-sm">
                      <span className="text-muted-foreground">{bonus.referred_name}</span>
                      <span className="text-emerald-500 font-medium">+{bonus.bonus_amount?.toLocaleString()} $</span>
                    </div>
                  ))}
                </div>
              )}

              <Button
                variant="outline"
                className="w-full"
                onClick={() => navigate('/cards')}
                data-testid="manage-cards-btn"
              >
                <ChevronRight className="w-4 h-4 mr-2" />
                {lang === 'ru' ? 'Управление картами и автопополнение' : 'Manage cards & auto top-up'}
              </Button>
            </CardContent>
          </Card>
        </motion.div>

        {/* Invite Section */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }}>
          <Card>
            <CardHeader>
              <CardTitle className="text-lg flex items-center gap-2">
                <Link2 className="w-5 h-5" />
                {lang === 'ru' ? 'Пригласить в клуб' : 'Invite to Club'}
              </CardTitle>
              <CardDescription>
                {lang === 'ru'
                  ? 'Вы будете гарантом за приглашённого участника'
                  : 'You will be the guarantor for invited members'}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {/* Invite Progress */}
              <div className="space-y-2">
                <div className="flex justify-between text-sm">
                  <span className="text-muted-foreground">
                    {lang === 'ru' ? 'Приглашений в этом месяце' : 'Invitations this month'}
                  </span>
                  <span className="font-medium">{profile?.invites_used} / {profile?.invites_max}</span>
                </div>
                <Progress
                  value={(profile?.invites_used / profile?.invites_max) * 100}
                  className="h-2"
                />
              </div>

              {!profile?.can_invite ? (
                <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/20">
                  <div className="flex items-start gap-3">
                    <AlertTriangle className="w-5 h-5 text-amber-500 mt-0.5" />
                    <div>
                      <p className="font-medium text-amber-700 dark:text-amber-400">
                        {lang === 'ru' ? 'Приглашения недоступны' : 'Invitations unavailable'}
                      </p>
                      <p className="text-sm text-muted-foreground mt-1">
                        {profile?.can_invite_reason}
                      </p>
                    </div>
                  </div>
                </div>
              ) : newInviteLink ? (
                <div className="space-y-3">
                  <div className="p-3 rounded-xl bg-muted font-mono text-sm break-all">
                    {newInviteLink}
                  </div>
                  <div className="flex gap-2">
                    <Button onClick={copyLink} className="flex-1">
                      <Copy className="w-4 h-4 mr-2" />
                      {lang === 'ru' ? 'Копировать' : 'Copy'}
                    </Button>
                    <Button variant="outline" onClick={() => setNewInviteLink(null)}>
                      {lang === 'ru' ? 'Новая' : 'New'}
                    </Button>
                  </div>
                  <p className="text-xs text-center text-muted-foreground">
                    <Clock className="w-3 h-3 inline mr-1" />
                    {lang === 'ru' ? 'Действительна 24 часа' : 'Valid for 24 hours'}
                  </p>
                </div>
              ) : (
                <Button
                  onClick={createInvitation}
                  className="w-full btn-primary"
                  disabled={creatingInvite || profile?.invites_remaining === 0}
                  data-testid="create-invite-btn"
                >
                  {creatingInvite ? (
                    <Clock className="w-4 h-4 animate-spin mr-2" />
                  ) : (
                    <Link2 className="w-4 h-4 mr-2" />
                  )}
                  {lang === 'ru' ? 'Создать приглашение' : 'Create Invitation'}
                </Button>
              )}
            </CardContent>
          </Card>
        </motion.div>

        {/* Guarantee Chain */}
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 }}>
          <Card>
            <CardHeader>
              <CardTitle className="text-lg flex items-center gap-2">
                <Shield className="w-5 h-5" />
                {lang === 'ru' ? 'Цепочка гарантов' : 'Guarantee Chain'}
              </CardTitle>
              <CardDescription>
                {lang === 'ru'
                  ? 'Кто несёт ответственность за вас в клубе'
                  : 'Who is responsible for you in the club'}
              </CardDescription>
            </CardHeader>
            <CardContent>
              {guaranteeChain.length > 1 ? (
                <div className="space-y-2">
                  {guaranteeChain.map((person, index) => (
                    <div
                      key={person.id}
                      className={`flex items-center gap-3 p-3 rounded-xl ${
                        index === 0 ? 'bg-primary/10 border border-primary/20' : 'bg-muted/50'
                      }`}
                    >
                      <div className={`w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold ${
                        index === 0 ? 'bg-primary text-white' : 'bg-muted-foreground/20'
                      }`}>
                        {index === 0 ? 'Я' : index}
                      </div>
                      <div className="flex-1">
                        <p className="font-medium">{person.name}</p>
                        <p className="text-xs text-muted-foreground">
                          {index === 0
                            ? (lang === 'ru' ? 'Это вы' : 'This is you')
                            : (lang === 'ru' ? 'Гарант' : 'Guarantor')}
                        </p>
                      </div>
                      <Badge className={getTrustLevelColor(person.trust_level)}>
                        {person.trust_level}
                      </Badge>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-center py-6 text-muted-foreground">
                  <Shield className="w-12 h-12 mx-auto mb-2 opacity-50" />
                  <p>{lang === 'ru' ? 'Вы основатель клуба' : 'You are a founder'}</p>
                </div>
              )}
            </CardContent>
          </Card>
        </motion.div>

        {/* My Invitees */}
        {invitees.length > 0 && (
          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.3 }}>
            <Card>
              <CardHeader>
                <CardTitle className="text-lg flex items-center gap-2">
                  <Users className="w-5 h-5" />
                  {lang === 'ru' ? 'Мои приглашённые' : 'My Invitees'}
                </CardTitle>
                <CardDescription>
                  {lang === 'ru'
                    ? 'Участники, за которых вы несёте ответственность'
                    : 'Members you are responsible for'}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2">
                {invitees.map((invitee) => (
                  <div
                    key={invitee.id}
                    className="flex items-center gap-3 p-3 rounded-xl bg-muted/50"
                  >
                    <div className="w-10 h-10 rounded-full bg-muted flex items-center justify-center">
                      <User className="w-5 h-5 text-muted-foreground" />
                    </div>
                    <div className="flex-1">
                      <p className="font-medium">{invitee.full_name}</p>
                      <div className="flex items-center gap-2 text-xs text-muted-foreground">
                        <Badge variant="outline" className={getTrustLevelColor(invitee.trust_level)}>
                          {invitee.trust_level}
                        </Badge>
                        <span>•</span>
                        <span className="flex items-center gap-1">
                          <Star className="w-3 h-3" />
                          {invitee.reputation_score}
                        </span>
                      </div>
                    </div>
                    {invitee.status === "banned" && (
                      <Badge variant="destructive">Banned</Badge>
                    )}
                  </div>
                ))}
              </CardContent>
            </Card>
          </motion.div>
        )}
      </main>

      {/* Bottom Navigation */}
      <nav className="bottom-nav">
        <Button variant="ghost" className="flex-1 flex-col h-auto py-2 gap-1" onClick={() => navigate("/")}>
          <Home className="w-5 h-5" />
          <span className="text-xs">{lang === 'ru' ? 'Магазин' : 'Shop'}</span>
        </Button>
        <Button variant="ghost" className="flex-1 flex-col h-auto py-2 gap-1" onClick={() => navigate("/my-vpns")}>
          <User className="w-5 h-5" />
          <span className="text-xs">{lang === 'ru' ? 'Мой VPN' : 'My VPN'}</span>
        </Button>
        <Button variant="ghost" className="flex-1 flex-col h-auto py-2 gap-1 text-primary" onClick={() => navigate("/club")}>
          <Shield className="w-5 h-5" />
          <span className="text-xs">{lang === 'ru' ? 'Клуб' : 'Club'}</span>
        </Button>
        <Button variant="ghost" className="flex-1 flex-col h-auto py-2 gap-1" onClick={() => navigate("/payments")}>
          <Receipt className="w-5 h-5" />
          <span className="text-xs">{lang === 'ru' ? 'Платежи' : 'Payments'}</span>
        </Button>
      </nav>

      {/* Top-Up Modal */}
      <Dialog open={showTopUpModal} onOpenChange={setShowTopUpModal}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Wallet className="w-5 h-5 text-emerald-500" />
              {lang === 'ru' ? 'Пополнить баланс' : 'Top Up Balance'}
            </DialogTitle>
            <DialogDescription>
              {lang === 'ru'
                ? 'Оплата через СБП (Система быстрых платежей)'
                : 'Payment via SBP (Faster Payments System)'}
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-4 py-4">
            {/* Quick amount buttons */}
            <div className="grid grid-cols-4 gap-2">
              {quickAmounts.map((amount) => (
                <Button
                  key={amount}
                  variant={topUpAmount === String(amount) ? "default" : "outline"}
                  className={topUpAmount === String(amount) ? "bg-emerald-500 hover:bg-emerald-600" : ""}
                  onClick={() => setTopUpAmount(String(amount))}
                >
                  ${amount}
                </Button>
              ))}
            </div>

            {/* Custom amount input */}
            <div className="space-y-2">
              <label className="text-sm font-medium">
                {lang === 'ru' ? 'Или введите сумму' : 'Or enter amount'}
              </label>
              <div className="relative">
                <span className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground">$</span>
                <Input
                  type="number"
                  min="1"
                  max="1000"
                  placeholder="0"
                  value={topUpAmount}
                  onChange={(e) => setTopUpAmount(e.target.value)}
                  className="pl-8"
                  data-testid="topup-amount-input"
                />
              </div>
              <p className="text-xs text-muted-foreground">
                {lang === 'ru' ? 'Мин: $1, Макс: $1000' : 'Min: $1, Max: $1000'}
              </p>
            </div>

            {/* Info */}
            <div className="p-3 rounded-lg bg-muted/50 text-sm text-muted-foreground">
              <p>{lang === 'ru'
                ? '• Средства зачисляются мгновенно после оплаты'
                : '• Funds are credited instantly after payment'}</p>
              <p>{lang === 'ru'
                ? '• Оплата в рублях по текущему курсу'
                : '• Payment in rubles at current rate'}</p>
            </div>
          </div>

          <div className="flex gap-3">
            <Button
              variant="outline"
              className="flex-1"
              onClick={() => setShowTopUpModal(false)}
            >
              {lang === 'ru' ? 'Отмена' : 'Cancel'}
            </Button>
            <Button
              className="flex-1 bg-emerald-500 hover:bg-emerald-600"
              onClick={handleTopUp}
              disabled={topUpLoading || !topUpAmount}
              data-testid="confirm-topup-btn"
            >
              {topUpLoading ? (
                <Clock className="w-4 h-4 animate-spin mr-2" />
              ) : (
                <Plus className="w-4 h-4 mr-2" />
              )}
              {lang === 'ru' ? 'Пополнить' : 'Top Up'}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
};

export default ClubProfilePage;
