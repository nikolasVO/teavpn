import { useEffect } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { XCircle, Home, RefreshCw, MessageCircle } from "lucide-react";
import { Button } from "../components/ui/button";
import { useLanguage } from "../i18n/LanguageProvider";

const PaymentFailPage = () => {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { t } = useLanguage();

  const orderId = searchParams.get("order_id");
  const error = searchParams.get("error");

  useEffect(() => {
    // Expand Telegram WebApp if available
    const tg = window.Telegram?.WebApp;
    if (tg) {
      tg.expand();
    }
  }, []);

  const handleSupport = () => {
    // Open Telegram support
    window.open("https://t.me/vpntea_support", "_blank");
  };

  return (
    <div className="min-h-screen bg-gradient-to-b from-red-900/20 to-background flex items-center justify-center p-4">
      <div className="max-w-md w-full text-center space-y-6">
        {/* Fail Icon */}
        <div className="flex justify-center">
          <div className="w-24 h-24 bg-red-500/20 rounded-full flex items-center justify-center">
            <XCircle className="w-16 h-16 text-red-500" />
          </div>
        </div>

        {/* Fail Message */}
        <div className="space-y-2">
          <h1 className="text-2xl font-bold text-foreground">
            {t("paymentFailed", "Оплата не прошла")}
          </h1>
          <p className="text-muted-foreground">
            {t("paymentFailedDesc", "К сожалению, платёж не был завершён. Попробуйте ещё раз или свяжитесь с поддержкой.")}
          </p>
        </div>

        {/* Error Info */}
        {(orderId || error) && (
          <div className="bg-card border border-red-500/30 rounded-lg p-4 space-y-2">
            {orderId && (
              <div className="flex justify-between text-sm">
                <span className="text-muted-foreground">Order ID:</span>
                <span className="font-mono text-foreground">{orderId}</span>
              </div>
            )}
            {error && (
              <div className="text-sm text-red-400 mt-2">
                {error}
              </div>
            )}
          </div>
        )}

        {/* Action Buttons */}
        <div className="space-y-3 pt-4">
          <Button
            onClick={() => navigate("/")}
            className="w-full bg-primary hover:bg-primary/90"
            data-testid="try-again-btn"
          >
            <RefreshCw className="w-4 h-4 mr-2" />
            {t("tryAgain", "Попробовать снова")}
          </Button>

          <Button
            variant="outline"
            onClick={handleSupport}
            className="w-full"
            data-testid="contact-support-btn"
          >
            <MessageCircle className="w-4 h-4 mr-2" />
            {t("contactSupport", "Связаться с поддержкой")}
          </Button>

          <Button
            variant="ghost"
            onClick={() => navigate("/")}
            className="w-full text-muted-foreground"
            data-testid="go-home-btn"
          >
            <Home className="w-4 h-4 mr-2" />
            {t("backToStore", "Вернуться в магазин")}
          </Button>
        </div>
      </div>
    </div>
  );
};

export default PaymentFailPage;
