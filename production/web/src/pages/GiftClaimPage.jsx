import { useState, useEffect } from "react";
import { useParams, useNavigate } from "react-router-dom";
import axios from "axios";
import { motion } from "framer-motion";
import { Gift, Sparkles, Check, AlertCircle, Clock, User, PartyPopper } from "lucide-react";
import { toast } from "sonner";
import { Button } from "../components/ui/button";
import { Card, CardContent } from "../components/ui/card";
import { Input } from "../components/ui/input";
import confetti from "canvas-confetti";

const API = process.env.REACT_APP_BACKEND_URL + "/api";

const GiftClaimPage = () => {
  const { code: urlCode } = useParams();
  const navigate = useNavigate();
  const [code, setCode] = useState(urlCode || "");
  const [giftInfo, setGiftInfo] = useState(null);
  const [loading, setLoading] = useState(false);
  const [checking, setChecking] = useState(!!urlCode);
  const [claiming, setClaiming] = useState(false);
  const [claimed, setClaimed] = useState(false);
  const [error, setError] = useState(null);

  const token = localStorage.getItem("vpn_token");
  const headers = { Authorization: `Bearer ${token}` };

  useEffect(() => {
    if (urlCode) {
      checkGift(urlCode);
    }
  }, [urlCode]);

  const checkGift = async (giftCode) => {
    setChecking(true);
    setError(null);

    try {
      const response = await axios.get(`${API}/gifts/check/${giftCode}`);

      if (response.data.valid) {
        setGiftInfo(response.data);
      } else {
        setError(response.data.message);
      }
    } catch (err) {
      setError(err.response?.data?.detail || "Подарок не найден");
    } finally {
      setChecking(false);
    }
  };

  const claimGift = async () => {
    const currentToken = localStorage.getItem("vpn_token");
    if (!currentToken) {
      toast.error("Войдите в приложение через Telegram");
      return;
    }

    setClaiming(true);

    try {
      const response = await axios.post(
        `${API}/gifts/claim`,
        { code: code.toUpperCase() },
        { headers: { Authorization: `Bearer ${currentToken}` } }
      );

      if (response.data.success) {
        setClaimed(true);

        // Confetti!
        confetti({
          particleCount: 100,
          spread: 70,
          origin: { y: 0.6 }
        });

        toast.success("Подарок активирован!");
      }
    } catch (err) {
      toast.error(err.response?.data?.detail || "Ошибка активации");
    } finally {
      setClaiming(false);
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    if (code.trim()) {
      checkGift(code.trim());
    }
  };

  // Success state
  if (claimed) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center p-6">
        <motion.div
          initial={{ scale: 0.8, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          className="text-center space-y-6 max-w-md"
        >
          <div className="w-24 h-24 mx-auto bg-gradient-to-br from-green-500 to-emerald-500 rounded-full flex items-center justify-center">
            <PartyPopper className="w-12 h-12 text-white" />
          </div>

          <h1 className="text-2xl font-bold">Поздравляем!</h1>
          <p className="text-muted-foreground">
            Ваш подарок успешно активирован. VPN подписка добавлена в ваш аккаунт!
          </p>

          {giftInfo && (
            <Card className="bg-primary/5 border-primary/20">
              <CardContent className="p-4 text-center">
                <p className="text-sm text-muted-foreground">Подарок от</p>
                <p className="font-semibold text-lg">{giftInfo.sender_name}</p>
                <p className="text-primary font-medium">{giftInfo.plan_name}</p>
              </CardContent>
            </Card>
          )}

          <Button onClick={() => navigate("/my-vpns")} className="w-full">
            Перейти к моим VPN
          </Button>
        </motion.div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background">
      {/* Header */}
      <header className="sticky top-0 z-40 bg-background/80 backdrop-blur-xl border-b border-border/50">
        <div className="max-w-md mx-auto px-5 py-4 flex items-center gap-4">
          <div className="flex items-center gap-2">
            <Gift className="w-6 h-6 text-primary" />
            <h1 className="text-xl font-bold">Активировать подарок</h1>
          </div>
        </div>
      </header>

      <main className="container-app space-y-6">
        {/* Hero */}
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          className="text-center space-y-4 py-8"
        >
          <div className="w-20 h-20 mx-auto bg-gradient-to-br from-pink-500 to-purple-500 rounded-2xl flex items-center justify-center">
            <Gift className="w-10 h-10 text-white" />
          </div>
          <p className="text-muted-foreground">
            Введите код подарка или перейдите по ссылке от отправителя
          </p>
        </motion.div>

        {/* Code Input */}
        {!giftInfo && !error && (
          <form onSubmit={handleSubmit} className="space-y-4">
            <Input
              placeholder="GIFT-XXXXXXXX"
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
              className="bg-muted/50 text-center text-lg font-mono tracking-wider"
              maxLength={13}
            />
            <Button
              type="submit"
              className="w-full"
              disabled={!code.trim() || checking}
            >
              {checking ? (
                <div className="animate-spin w-5 h-5 border-2 border-white border-t-transparent rounded-full" />
              ) : (
                "Проверить код"
              )}
            </Button>
          </form>
        )}

        {/* Error State */}
        {error && (
          <motion.div
            initial={{ opacity: 0, scale: 0.95 }}
            animate={{ opacity: 1, scale: 1 }}
          >
            <Card className="border-destructive/50 bg-destructive/5">
              <CardContent className="p-6 text-center space-y-4">
                <AlertCircle className="w-12 h-12 mx-auto text-destructive" />
                <p className="font-medium text-destructive">{error}</p>
                <Button
                  variant="outline"
                  onClick={() => {
                    setError(null);
                    setCode("");
                    setGiftInfo(null);
                  }}
                >
                  Попробовать другой код
                </Button>
              </CardContent>
            </Card>
          </motion.div>
        )}

        {/* Gift Info */}
        {giftInfo && (
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            className="space-y-6"
          >
            <Card className="overflow-hidden">
              <div className="bg-gradient-to-r from-pink-500 to-purple-500 p-4 text-white text-center">
                <Sparkles className="w-8 h-8 mx-auto mb-2" />
                <h2 className="text-xl font-bold">Подарок для вас!</h2>
              </div>

              <CardContent className="p-6 space-y-4">
                {/* Sender */}
                <div className="flex items-center gap-3 p-3 bg-muted/50 rounded-xl">
                  <User className="w-5 h-5 text-muted-foreground" />
                  <div>
                    <p className="text-sm text-muted-foreground">От</p>
                    <p className="font-semibold">{giftInfo.sender_name}</p>
                  </div>
                </div>

                {/* Plan */}
                <div className="text-center py-4">
                  <p className="text-sm text-muted-foreground mb-1">Подписка</p>
                  <p className="text-2xl font-bold text-primary">{giftInfo.plan_name}</p>
                  <p className="text-muted-foreground">{giftInfo.plan_duration_days} дней VPN доступа</p>
                </div>

                {/* Custom Message */}
                {giftInfo.custom_message && (
                  <div className="p-4 bg-primary/5 rounded-xl border border-primary/20">
                    <p className="text-sm text-muted-foreground mb-2">💌 Сообщение:</p>
                    <p className="italic">"{giftInfo.custom_message}"</p>
                  </div>
                )}

                {/* Expiry */}
                <div className="flex items-center justify-center gap-2 text-sm text-muted-foreground">
                  <Clock className="w-4 h-4" />
                  <span>
                    Действителен до{" "}
                    {giftInfo.expires_at ? new Date(giftInfo.expires_at).toLocaleDateString("ru-RU") : "—"}
                  </span>
                </div>
              </CardContent>
            </Card>

            {/* Claim Button */}
            <Button
              className="w-full h-14 text-lg gap-2"
              onClick={claimGift}
              disabled={claiming}
            >
              {claiming ? (
                <div className="animate-spin w-5 h-5 border-2 border-white border-t-transparent rounded-full" />
              ) : (
                <>
                  <Check className="w-5 h-5" />
                  Активировать подарок
                </>
              )}
            </Button>

            {!token && (
              <p className="text-center text-sm text-muted-foreground">
                Для активации войдите через{" "}
                <a href="https://t.me/vpn_TEA_bot" className="text-primary underline">
                  @vpn_TEA_bot
                </a>
              </p>
            )}
          </motion.div>
        )}
      </main>
    </div>
  );
};

export default GiftClaimPage;
