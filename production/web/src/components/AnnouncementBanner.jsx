import { useState, useEffect } from "react";
import { X, Sparkles, Download } from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";

const ANNOUNCEMENT_KEY = "vpn_announcement_dismissed_v2";

const AnnouncementBanner = () => {
  const [isVisible, setIsVisible] = useState(false);

  useEffect(() => {
    // Check if user has dismissed this announcement
    const dismissed = localStorage.getItem(ANNOUNCEMENT_KEY);
    if (!dismissed) {
      setIsVisible(true);
    }
  }, []);

  const handleDismiss = () => {
    localStorage.setItem(ANNOUNCEMENT_KEY, "true");
    setIsVisible(false);
  };

  return (
    <AnimatePresence>
      {isVisible && (
        <motion.div
          initial={{ opacity: 0, y: -20 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -20 }}
          className="fixed top-0 left-0 right-0 z-50 p-3 safe-area-top"
        >
          <div className="max-w-lg mx-auto bg-gradient-to-r from-emerald-500 to-teal-600 rounded-2xl shadow-lg overflow-hidden">
            <div className="relative p-4">
              {/* Close button */}
              <button
                onClick={handleDismiss}
                className="absolute top-2 right-2 p-1.5 rounded-full bg-white/20 hover:bg-white/30 transition-colors"
                data-testid="dismiss-announcement"
              >
                <X className="w-4 h-4 text-white" />
              </button>

              {/* Content */}
              <div className="pr-8">
                <div className="flex items-center gap-2 mb-2">
                  <Sparkles className="w-5 h-5 text-yellow-300" />
                  <span className="font-semibold text-white text-sm">
                    Важное обновление!
                  </span>
                </div>

                <p className="text-white/90 text-sm leading-relaxed mb-3">
                  Мы улучшили стабильность VPN! Теперь работает во всех публичных WiFi.
                  Также добавлен сервер в Германии 🇩🇪
                </p>

                <div className="flex items-center gap-2 p-2 bg-white/10 rounded-xl">
                  <Download className="w-4 h-4 text-white" />
                  <span className="text-white text-xs">
                    Скачайте сертификат заново в разделе "Мои VPN"
                  </span>
                </div>
              </div>
            </div>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
};

export default AnnouncementBanner;
