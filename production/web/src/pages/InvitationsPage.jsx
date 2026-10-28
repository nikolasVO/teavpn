import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import axios from "axios";
import { toast } from "sonner";
import {
  ArrowLeft, Copy, UserPlus, Share2, Clock, Check, X, Plus,
  Home, Globe, Receipt, User, Loader2
} from "lucide-react";

import { Button } from "../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "../components/ui/card";
import { Badge } from "../components/ui/badge";
import { useAuth, API } from "../App";
import { useLanguage } from "../i18n/LanguageProvider";

const InvitationsPage = () => {
  const navigate = useNavigate();
  const { user, login } = useAuth();
  const { t } = useLanguage();

  const [invitations, setInvitations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [canInvite, setCanInvite] = useState(true);
  const [inviteLimit, setInviteLimit] = useState(5);
  const [invitesUsed, setInvitesUsed] = useState(0);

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

      await fetchInvitations();
    } catch (error) {
      console.error("Init error:", error);
    } finally {
      setLoading(false);
    }
  };

  const fetchInvitations = async () => {
    try {
      const response = await axios.get(`${API}/club/my-invitations`);
      setInvitations(response.data || []);

      // Calculate used invitations this month
      const thisMonth = new Date().getMonth();
      const usedThisMonth = (response.data || []).filter(inv => {
        const invDate = new Date(inv.created_at);
        return invDate.getMonth() === thisMonth && inv.status !== 'pending';
      }).length;

      setInvitesUsed(usedThisMonth);
    } catch (error) {
      console.error("Fetch error:", error);
      toast.error("Не удалось загрузить приглашения");
    }
  };

  const createInvitation = async () => {
    setCreating(true);
    try {
      const response = await axios.post(`${API}/invitations/create`);
      toast.success("Код приглашения создан!");

      // Add new invitation to list
      const newInvite = {
        code: response.data.code,
        status: "pending",
        created_at: new Date().toISOString(),
        expires_at: response.data.expires_at
      };
      setInvitations([newInvite, ...invitations]);
    } catch (error) {
      const msg = error.response?.data?.detail || "Не удалось создать приглашение";
      toast.error(msg);
    } finally {
      setCreating(false);
    }
  };

  const copyCode = (code) => {
    navigator.clipboard.writeText(code);
    toast.success("Код скопирован!");
  };

  const shareInvitation = async (code) => {
    const shareData = {
      title: 'Приглашение в TEA CLUB',
      text: `Присоединяйся к закрытому VPN клубу! Используй код: ${code}`,
      url: `${window.location.origin}/join/${code}`
    };

    if (navigator.share) {
      try {
        await navigator.share(shareData);
      } catch (err) {
        copyCode(code);
      }
    } else {
      copyCode(code);
    }
  };

  const formatDate = (dateStr) => {
    if (!dateStr) return "—";
    try {
      const date = new Date(dateStr);
      if (isNaN(date.getTime())) return "—";
      return date.toLocaleDateString('ru-RU', {
        day: 'numeric',
        month: 'short',
        year: 'numeric'
      });
    } catch {
      return "—";
    }
  };

  const isExpired = (dateStr) => {
    if (!dateStr) return true;
    try {
      return new Date(dateStr) < new Date();
    } catch {
      return true;
    }
  };

  const getStatusBadge = (invitation) => {
    if (invitation.status === 'accepted') {
      return <Badge className="bg-green-500"><Check className="w-3 h-3 mr-1" />Использован</Badge>;
    }
    if (isExpired(invitation.expires_at)) {
      return <Badge variant="secondary"><X className="w-3 h-3 mr-1" />Истёк</Badge>;
    }
    return <Badge className="bg-primary"><Clock className="w-3 h-3 mr-1" />Активен</Badge>;
  };

  const pendingInvitations = invitations.filter(inv => inv.status === 'pending' && !isExpired(inv.expires_at));

  if (loading) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center">
        <Loader2 className="w-8 h-8 animate-spin text-primary" />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background pb-20">
      {/* Header */}
      <div className="bg-gradient-to-r from-primary/10 to-primary/5 p-6 pb-8">
        <div className="flex items-center gap-4 mb-4">
          <Button variant="ghost" size="icon" onClick={() => navigate(-1)}>
            <ArrowLeft className="w-5 h-5" />
          </Button>
          <h1 className="text-2xl font-bold">Пригласить друга</h1>
        </div>

        <Card className="border-primary/20">
          <CardContent className="pt-6">
            <div className="flex items-center justify-between mb-4">
              <div>
                <p className="text-sm text-muted-foreground">Активных приглашений</p>
                <p className="text-3xl font-bold">{pendingInvitations.length}</p>
              </div>
              <div className="text-right">
                <p className="text-sm text-muted-foreground">Лимит в месяц</p>
                <p className="text-xl font-semibold">{invitesUsed} / {inviteLimit}</p>
              </div>
            </div>

            <Button
              className="w-full"
              onClick={createInvitation}
              disabled={creating || invitesUsed >= inviteLimit}
              data-testid="create-invite-btn"
            >
              {creating ? (
                <Loader2 className="w-4 h-4 mr-2 animate-spin" />
              ) : (
                <Plus className="w-4 h-4 mr-2" />
              )}
              Создать приглашение
            </Button>
          </CardContent>
        </Card>
      </div>

      {/* Invitations List */}
      <div className="p-4 space-y-4">
        <h2 className="text-lg font-semibold">Мои приглашения</h2>

        {invitations.length === 0 ? (
          <Card className="border-dashed">
            <CardContent className="pt-6 text-center text-muted-foreground">
              <UserPlus className="w-12 h-12 mx-auto mb-4 opacity-50" />
              <p>У вас пока нет приглашений</p>
              <p className="text-sm">Создайте первое приглашение для друга!</p>
            </CardContent>
          </Card>
        ) : (
          <div className="space-y-3">
            {invitations.map((invitation, idx) => (
              <Card
                key={invitation.code || idx}
                className={`transition-all ${invitation.status === 'pending' && !isExpired(invitation.expires_at) ? 'border-primary/30' : 'opacity-70'}`}
              >
                <CardContent className="pt-4 pb-4">
                  <div className="flex items-center justify-between mb-3">
                    <code className="text-lg font-mono font-bold tracking-wider">
                      {invitation.code}
                    </code>
                    {getStatusBadge(invitation)}
                  </div>

                  <div className="flex items-center justify-between text-sm text-muted-foreground mb-3">
                    <span>Создан: {formatDate(invitation.created_at)}</span>
                    <span>До: {formatDate(invitation.expires_at)}</span>
                  </div>

                  {invitation.status === 'pending' && !isExpired(invitation.expires_at) && (
                    <div className="flex gap-2">
                      <Button
                        variant="outline"
                        size="sm"
                        className="flex-1"
                        onClick={() => copyCode(invitation.code)}
                      >
                        <Copy className="w-4 h-4 mr-2" />
                        Копировать
                      </Button>
                      <Button
                        variant="default"
                        size="sm"
                        className="flex-1"
                        onClick={() => shareInvitation(invitation.code)}
                      >
                        <Share2 className="w-4 h-4 mr-2" />
                        Поделиться
                      </Button>
                    </div>
                  )}

                  {invitation.status === 'accepted' && invitation.invitee_name && (
                    <p className="text-sm text-green-600">
                      Принял: {invitation.invitee_name}
                    </p>
                  )}
                </CardContent>
              </Card>
            ))}
          </div>
        )}

        {/* Info Card */}
        <Card className="bg-muted/50 border-dashed mt-6">
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2">
              <UserPlus className="w-5 h-5 text-primary" />
              Как это работает?
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm text-muted-foreground">
            <p>1. Создайте код приглашения</p>
            <p>2. Отправьте код другу</p>
            <p>3. Друг регистрируется с этим кодом</p>
            <p className="text-primary font-medium">
              4. Вы получите $2 бонуса после первой покупки друга!
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Bottom Navigation */}
      <div className="fixed bottom-0 left-0 right-0 bg-background/95 backdrop-blur border-t">
        <div className="flex justify-around py-3 max-w-md mx-auto">
          <Button
            variant="ghost"
            className="flex flex-col items-center gap-1 h-auto py-2"
            onClick={() => navigate("/")}
          >
            <Home className="w-5 h-5" />
            <span className="text-xs">Магазин</span>
          </Button>
          <Button
            variant="ghost"
            className="flex flex-col items-center gap-1 h-auto py-2"
            onClick={() => navigate("/my-vpns")}
          >
            <Globe className="w-5 h-5" />
            <span className="text-xs">Мой VPN</span>
          </Button>
          <Button
            variant="ghost"
            className="flex flex-col items-center gap-1 h-auto py-2 text-primary"
            onClick={() => navigate("/invitations")}
          >
            <UserPlus className="w-5 h-5" />
            <span className="text-xs">Инвайт</span>
          </Button>
          <Button
            variant="ghost"
            className="flex flex-col items-center gap-1 h-auto py-2"
            onClick={() => navigate("/club")}
          >
            <User className="w-5 h-5" />
            <span className="text-xs">Профиль</span>
          </Button>
        </div>
      </div>
    </div>
  );
};

export default InvitationsPage;
