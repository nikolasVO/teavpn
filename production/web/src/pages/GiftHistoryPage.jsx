import { useState, useEffect } from "react";
import { Link, useNavigate, useLocation } from "react-router-dom";
import axios from "axios";
import { motion } from "framer-motion";
import {
  Gift, ArrowLeft, Send, Download, Clock, Check, X,
  Home, User, BookOpen, Globe, Receipt, Users,
  Sparkles, ExternalLink, Copy, ChevronRight
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "../components/ui/button";
import { Card, CardContent } from "../components/ui/card";
import { Badge } from "../components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../components/ui/tabs";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "../components/ui/dialog";

const API = window.location.origin + "/api";

const GiftHistoryPage = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const [sentGifts, setSentGifts] = useState([]);
  const [receivedGifts, setReceivedGifts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [selectedGift, setSelectedGift] = useState(null);
  const [shareMessage, setShareMessage] = useState("");
  const [showShareDialog, setShowShareDialog] = useState(false);

  const token = localStorage.getItem("vpn_token");
  const headers = { Authorization: `Bearer ${token}` };

  useEffect(() => {
    fetchGifts();
  }, []);

  const fetchGifts = async () => {
    try {
      const [sentRes, receivedRes] = await Promise.all([
        axios.get(`${API}/gifts/sent`, { headers }),
        axios.get(`${API}/gifts/received`, { headers })
      ]);
      setSentGifts(sentRes.data);
      setReceivedGifts(receivedRes.data);
    } catch (error) {
      toast.error("Ошибка загрузки");
    } finally {
      setLoading(false);
    }
  };

  const getStatusBadge = (status) => {
    const statusConfig = {
      pending_payment: { label: "Ожидает оплаты", color: "bg-yellow-500/20 text-yellow-500" },
      paid: { label: "Ожидает активации", color: "bg-blue-500/20 text-blue-500" },
      claimed: { label: "Активирован", color: "bg-green-500/20 text-green-500" },
      expired: { label: "Истёк", color: "bg-red-500/20 text-red-500" }
    };
    const config = statusConfig[status] || { label: status, color: "bg-gray-500/20 text-gray-500" };
    return <Badge className={config.color}>{config.label}</Badge>;
  };

  const getShareMessage = async (giftId) => {
    try {
      const response = await axios.get(`${API}/gifts/${giftId}/message`);
      setShareMessage(response.data.message);
      setShowShareDialog(true);
    } catch (error) {
      toast.error("Ошибка получения сообщения");
    }
  };

  const copyMessage = () => {
    navigator.clipboard.writeText(shareMessage);
    toast.success("Скопировано!");
  };

  const formatDate = (dateStr) => {
    if (!dateStr) return "—";
    try {
      const date = new Date(dateStr);
      if (isNaN(date.getTime())) return "—";
      return date.toLocaleDateString("ru-RU", {
        day: "numeric",
        month: "short",
        year: "numeric"
      });
    } catch {
      return "—";
    }
  };

  const GiftCard = ({ gift, type }) => (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
    >
      <Card className="overflow-hidden">
        <CardContent className="p-4">
          <div className="flex items-start justify-between mb-3">
            <div className="flex items-center gap-3">
              <div className={`w-10 h-10 rounded-full flex items-center justify-center ${
                type === "sent" ? "bg-pink-500/20" : "bg-green-500/20"
              }`}>
                {type === "sent" ? (
                  <Send className="w-5 h-5 text-pink-500" />
                ) : (
                  <Download className="w-5 h-5 text-green-500" />
                )}
              </div>
              <div>
                <p className="font-semibold">{gift.plan_name}</p>
                <p className="text-sm text-muted-foreground">
                  {type === "sent" ? (
                    gift.recipient_username ? `→ @${gift.recipient_username}` : "По ссылке"
                  ) : (
                    `← ${gift.sender_name}`
                  )}
                </p>
              </div>
            </div>
            {getStatusBadge(gift.status)}
          </div>

          {/* Details */}
          <div className="space-y-2 text-sm">
            <div className="flex justify-between text-muted-foreground">
              <span>Код:</span>
              <code className="font-mono bg-muted px-2 py-0.5 rounded">{gift.code}</code>
            </div>

            {type === "sent" && (
              <div className="flex justify-between text-muted-foreground">
                <span>Стоимость:</span>
                <span>{gift.currency} {gift.gift_price}</span>
              </div>
            )}

            <div className="flex justify-between text-muted-foreground">
              <span>Создан:</span>
              <span>{formatDate(gift.created_at)}</span>
            </div>

            {gift.status === "paid" && (
              <div className="flex justify-between text-muted-foreground">
                <span>Действителен до:</span>
                <span>{formatDate(gift.expires_at)}</span>
              </div>
            )}

            {gift.status === "claimed" && gift.claimed_at && (
              <div className="flex justify-between text-muted-foreground">
                <span>Активирован:</span>
                <span>{formatDate(gift.claimed_at)}</span>
              </div>
            )}
          </div>

          {/* Custom message */}
          {gift.custom_message && (
            <div className="mt-3 p-3 bg-muted/50 rounded-lg">
              <p className="text-sm text-muted-foreground mb-1">💌 Пожелание:</p>
              <p className="text-sm italic">"{gift.custom_message}"</p>
            </div>
          )}

          {/* Actions */}
          {type === "sent" && gift.status === "paid" && (
            <div className="mt-4 flex gap-2">
              <Button
                variant="outline"
                size="sm"
                className="flex-1 gap-2"
                onClick={() => getShareMessage(gift.id)}
              >
                <Copy className="w-4 h-4" />
                Скопировать
              </Button>
              <Button
                size="sm"
                className="flex-1 gap-2"
                onClick={() => {
                  const url = `https://t.me/share/url?text=${encodeURIComponent(
                    `🎁 Подарок VPN TEA для тебя!\n\nКод: ${gift.code}\nАктивировать: ${window.location.origin}/gift/${gift.code}`
                  )}`;
                  window.open(url, "_blank");
                }}
              >
                <Send className="w-4 h-4" />
                Отправить
              </Button>
            </div>
          )}
        </CardContent>
      </Card>
    </motion.div>
  );

  if (loading) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center">
        <div className="animate-spin w-8 h-8 border-2 border-primary border-t-transparent rounded-full" />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background">
      {/* Header */}
      <header className="sticky top-0 z-40 bg-background/80 backdrop-blur-xl border-b border-border/50">
        <div className="max-w-md mx-auto px-5 py-4 flex items-center gap-4">
          <Button variant="ghost" size="icon" onClick={() => navigate(-1)}>
            <ArrowLeft className="w-5 h-5" />
          </Button>
          <div className="flex items-center gap-2">
            <Gift className="w-6 h-6 text-primary" />
            <h1 className="text-xl font-bold">История подарков</h1>
          </div>
        </div>
      </header>

      <main className="container-app">
        {/* Quick action */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          className="mb-6"
        >
          <Card
            className="bg-gradient-to-r from-pink-500/10 to-purple-500/10 border-pink-500/20 cursor-pointer hover:bg-pink-500/20 transition-colors"
            onClick={() => navigate("/gift")}
          >
            <CardContent className="p-4 flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 bg-gradient-to-br from-pink-500 to-purple-500 rounded-full flex items-center justify-center">
                  <Sparkles className="w-5 h-5 text-white" />
                </div>
                <div>
                  <p className="font-semibold">Подарить VPN</p>
                  <p className="text-sm text-muted-foreground">Скидка 10% на подарки</p>
                </div>
              </div>
              <ChevronRight className="w-5 h-5 text-muted-foreground" />
            </CardContent>
          </Card>
        </motion.div>

        {/* Tabs */}
        <Tabs defaultValue="sent" className="w-full">
          <TabsList className="grid w-full grid-cols-2 mb-4">
            <TabsTrigger value="sent" className="gap-2">
              <Send className="w-4 h-4" />
              Отправленные
              {sentGifts.length > 0 && (
                <Badge variant="secondary" className="ml-1">{sentGifts.length}</Badge>
              )}
            </TabsTrigger>
            <TabsTrigger value="received" className="gap-2">
              <Download className="w-4 h-4" />
              Полученные
              {receivedGifts.length > 0 && (
                <Badge variant="secondary" className="ml-1">{receivedGifts.length}</Badge>
              )}
            </TabsTrigger>
          </TabsList>

          <TabsContent value="sent" className="space-y-4">
            {sentGifts.length === 0 ? (
              <div className="text-center py-12 space-y-4">
                <Gift className="w-16 h-16 mx-auto text-muted-foreground/30" />
                <p className="text-muted-foreground">Вы ещё не отправляли подарков</p>
                <Button onClick={() => navigate("/gift")}>
                  Подарить VPN
                </Button>
              </div>
            ) : (
              sentGifts.map((gift) => (
                <GiftCard key={gift.id} gift={gift} type="sent" />
              ))
            )}
          </TabsContent>

          <TabsContent value="received" className="space-y-4">
            {receivedGifts.length === 0 ? (
              <div className="text-center py-12 space-y-4">
                <Download className="w-16 h-16 mx-auto text-muted-foreground/30" />
                <p className="text-muted-foreground">У вас нет полученных подарков</p>
                <Button variant="outline" onClick={() => navigate("/gifts/claim")}>
                  Активировать подарок
                </Button>
              </div>
            ) : (
              receivedGifts.map((gift) => (
                <GiftCard key={gift.id} gift={gift} type="received" />
              ))
            )}
          </TabsContent>
        </Tabs>
      </main>

      {/* Bottom Navigation */}
      <nav className="bottom-nav">
        <Link to="/" className={`flex flex-col items-center gap-1 ${location.pathname === "/" ? "text-primary" : "text-muted-foreground"}`}>
          <Home className="w-5 h-5" />
          <span className="text-xs">Магазин</span>
        </Link>
        <Link to="/my-vpns" className={`flex flex-col items-center gap-1 ${location.pathname === "/my-vpns" ? "text-primary" : "text-muted-foreground"}`}>
          <Globe className="w-5 h-5" />
          <span className="text-xs">Мои VPN</span>
        </Link>
        <Link to="/gifts/history" className={`flex flex-col items-center gap-1 ${location.pathname.includes("/gifts") ? "text-primary" : "text-muted-foreground"}`}>
          <Gift className="w-5 h-5" />
          <span className="text-xs">Подарки</span>
        </Link>
        <Link to="/referral" className={`flex flex-col items-center gap-1 ${location.pathname === "/referral" ? "text-primary" : "text-muted-foreground"}`}>
          <Users className="w-5 h-5" />
          <span className="text-xs">Друзья</span>
        </Link>
        <Link to="/club" className={`flex flex-col items-center gap-1 ${location.pathname === "/club" ? "text-primary" : "text-muted-foreground"}`}>
          <User className="w-5 h-5" />
          <span className="text-xs">Профиль</span>
        </Link>
      </nav>

      {/* Share Dialog */}
      <Dialog open={showShareDialog} onOpenChange={setShowShareDialog}>
        <DialogContent className="max-w-md mx-auto">
          <DialogHeader>
            <DialogTitle>Отправить подарок</DialogTitle>
          </DialogHeader>
          <div className="space-y-4">
            <div className="p-4 bg-muted/50 rounded-xl max-h-[300px] overflow-auto">
              <pre className="whitespace-pre-wrap text-sm">{shareMessage}</pre>
            </div>
            <div className="flex gap-2">
              <Button variant="outline" className="flex-1" onClick={copyMessage}>
                <Copy className="w-4 h-4 mr-2" />
                Копировать
              </Button>
              <Button
                className="flex-1"
                onClick={() => {
                  window.open(`https://t.me/share/url?text=${encodeURIComponent(shareMessage)}`, "_blank");
                }}
              >
                <Send className="w-4 h-4 mr-2" />
                Telegram
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
};

export default GiftHistoryPage;
