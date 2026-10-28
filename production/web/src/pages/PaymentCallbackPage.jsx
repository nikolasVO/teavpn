import { useEffect, useState } from "react";
import { useSearchParams, useNavigate } from "react-router-dom";
import axios from "axios";
import { motion } from "framer-motion";
import { CheckCircle2, XCircle, Loader2 } from "lucide-react";
import { toast } from "sonner";

import { Button } from "../components/ui/button";
import { useAuth, API } from "../App";
import { useLanguage } from "../i18n/LanguageProvider";

const PaymentCallbackPage = () => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { login } = useAuth();
  const { t, lang } = useLanguage();

  const [status, setStatus] = useState("processing"); // processing, success, failed
  const [orderId, setOrderId] = useState(null);

  useEffect(() => {
    processCallback();
  }, []);

  const processCallback = async () => {
    try {
      // Get parameters from URL
      const order = searchParams.get("order");
      const mock = searchParams.get("mock");

      if (!order) {
        setStatus("failed");
        return;
      }

      setOrderId(order);

      // Ensure we're authenticated
      let authToken = localStorage.getItem("vpn_token");
      if (!authToken) {
        const tg = window.Telegram?.WebApp;
        const initData = tg?.initData || "dev_mode";
        await login(initData);
        authToken = localStorage.getItem("vpn_token");
      }

      axios.defaults.headers.common['Authorization'] = `Bearer ${authToken}`;

      // For mock payments, trigger the mock pay endpoint
      if (mock === "true") {
        const payResponse = await axios.post(`${API}/orders/${order}/pay`);
        if (payResponse.data.success) {
          setStatus("success");
          toast.success(lang === 'ru' ? 'Оплата прошла успешно!' : 'Payment successful!');

          // Redirect to success page after a short delay
          setTimeout(() => {
            navigate(`/success/${order}`);
          }, 2000);
        } else {
          setStatus("failed");
        }
        return;
      }

      // For real payments, check payment status
      const statusResponse = await axios.get(`${API}/payment/status/${order}`);

      if (statusResponse.data.status === "paid" || statusResponse.data.status === "delivered") {
        setStatus("success");
        toast.success(lang === 'ru' ? 'Оплата прошла успешно!' : 'Payment successful!');

        setTimeout(() => {
          navigate(`/success/${order}`);
        }, 2000);
      } else if (statusResponse.data.status === "pending") {
        // Still processing, redirect to success page to check
        navigate(`/success/${order}`);
      } else {
        setStatus("failed");
      }
    } catch (error) {
      console.error("Payment callback error:", error);
      setStatus("failed");
    }
  };

  return (
    <div className="min-h-screen bg-background flex items-center justify-center p-6">
      <motion.div
        initial={{ scale: 0.9, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        className="text-center space-y-6 max-w-sm"
      >
        {status === "processing" && (
          <>
            <motion.div
              animate={{ rotate: 360 }}
              transition={{ duration: 1, repeat: Infinity, ease: "linear" }}
              className="w-20 h-20 mx-auto"
            >
              <Loader2 className="w-20 h-20 text-primary" strokeWidth={1.5} />
            </motion.div>
            <h1 className="text-2xl font-medium">
              {lang === 'ru' ? 'Обработка платежа...' : 'Processing payment...'}
            </h1>
            <p className="text-muted-foreground">
              {lang === 'ru' ? 'Пожалуйста, подождите' : 'Please wait'}
            </p>
          </>
        )}

        {status === "success" && (
          <>
            <motion.div
              initial={{ scale: 0 }}
              animate={{ scale: 1 }}
              transition={{ type: "spring", stiffness: 200 }}
              className="w-20 h-20 mx-auto bg-primary rounded-full flex items-center justify-center"
            >
              <CheckCircle2 className="w-12 h-12 text-white" strokeWidth={1.5} />
            </motion.div>
            <h1 className="text-2xl font-medium">
              {lang === 'ru' ? 'Оплата успешна!' : 'Payment successful!'}
            </h1>
            <p className="text-muted-foreground">
              {lang === 'ru' ? 'Перенаправление...' : 'Redirecting...'}
            </p>
          </>
        )}

        {status === "failed" && (
          <>
            <motion.div
              initial={{ scale: 0 }}
              animate={{ scale: 1 }}
              className="w-20 h-20 mx-auto bg-destructive rounded-full flex items-center justify-center"
            >
              <XCircle className="w-12 h-12 text-white" strokeWidth={1.5} />
            </motion.div>
            <h1 className="text-2xl font-medium">
              {lang === 'ru' ? 'Ошибка оплаты' : 'Payment failed'}
            </h1>
            <p className="text-muted-foreground">
              {lang === 'ru'
                ? 'Платёж не прошёл. Попробуйте ещё раз.'
                : 'Payment was not completed. Please try again.'}
            </p>
            <Button
              onClick={() => navigate("/")}
              className="btn-primary"
              data-testid="retry-btn"
            >
              {lang === 'ru' ? 'Вернуться в магазин' : 'Back to Shop'}
            </Button>
          </>
        )}
      </motion.div>
    </div>
  );
};

export default PaymentCallbackPage;
