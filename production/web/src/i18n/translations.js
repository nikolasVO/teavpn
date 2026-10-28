// Localization - Russian (default) and English
export const translations = {
  ru: {
    // Brand
    brand: "VPN TEA",
    slogan: "Спокойствие. Защита. Естественность.",

    // Navigation
    nav: {
      shop: "Магазин",
      myVpn: "Мой VPN",
      invite: "Пригласить",
      guide: "Гайд"
    },

    // Store Page
    store: {
      title: "VPN TEA",
      subtitle: "Спокойствие. Защита. Естественность.",
      features: {
        encryption: "AES-256",
        fast: "Быстрый",
        private: "Приватный"
      },
      choosePlan: "Выберите тариф",
      devices: "Устройства",
      devicesCount: "Количество устройств",
      extraDevice: "+{price} за доп. устройство после {count}",
      promoCode: "Промокод",
      enterCode: "Введите код",
      apply: "Применить",
      discountApplied: "Скидка применена: -{amount}",
      total: "Итого",
      getVpn: "Получить VPN TEA",
      processing: "Обработка...",
      slotsAvailable: "{count} мест",
      bestValue: "Лучшая цена",
      month: "мес",
      included: "включено",
      device: "устройство",
      devices_plural: "устройства"
    },

    // Plans
    plans: {
      features: {
        unlimited: "Безлимитный трафик",
        allServers: "Все серверы",
        support: "Поддержка 24/7",
        savings: "{percent}% экономии",
        priority: "Приоритетная поддержка"
      }
    },

    // Success Page
    success: {
      title: "Ваш TEA готов",
      subtitle: "VPN сертификаты успешно созданы",
      download: "Скачать",
      qrCode: "QR код",
      howToConnect: "Как подключиться",
      stepByStep: "Пошаговая инструкция",
      myVpnTea: "Мой VPN TEA",
      manageCerts: "Управление сертификатами",
      backToShop: "Вернуться в магазин"
    },

    // My VPNs Page
    myVpns: {
      title: "Мой VPN TEA",
      empty: "VPN TEA пока нет",
      emptyDesc: "Получите свою первую чашку защищённого соединения",
      getVpn: "Получить VPN TEA",
      issued: "Выдан",
      expires: "Истекает",
      expiresIn: "Истекает через {days} дн.",
      renew: "Продлить",
      download: "Скачать",
      qrCode: "QR код",
      status: {
        active: "Активен",
        expired: "Истёк",
        revoked: "Отозван"
      }
    },

    // Referral Page
    referral: {
      title: "Пригласить друзей",
      shareTheTea: "Поделитесь TEA",
      earnPercent: "Получайте 10% от каждой покупки друга",
      friends: "Друзей",
      earned: "Заработано",
      balance: "Ваш баланс",
      appliedToNext: "Применится к следующей покупке",
      yourCode: "Ваш код",
      share: "Поделиться с друзьями",
      gotCode: "Есть код?",
      howItWorks: "Как это работает",
      step1: "Поделитесь кодом",
      step1desc: "Отправьте друзьям",
      step2: "Друг оформляет подписку",
      step2desc: "Получает VPN TEA",
      step3: "Вы получаете 10%",
      step3desc: "Автоматический бонус"
    },

    // Instructions Page
    instructions: {
      title: "Гайд по подключению",
      brewConnection: "Заварите соединение",
      simpleSteps: "Простые шаги для начала",
      setup: "Настройка",
      downloadApp: "Скачать приложение",
      troubleshooting: "Решение проблем",
      issues: {
        connectionFailed: "Не подключается",
        connectionFailedDesc: "Проверьте интернет, попробуйте другой сервер",
        slowSpeed: "Медленная скорость",
        slowSpeedDesc: "Подключитесь к ближайшему серверу",
        certError: "Ошибка сертификата",
        certErrorDesc: "Скачайте .ovpn заново из Мой VPN"
      },
      needHelp: "Нужна помощь?",
      support247: "Мы на связи 24/7",
      contactSupport: "Написать в поддержку",
      platforms: {
        android: {
          name: "Android",
          steps: [
            "Скачайте OpenVPN Connect из Play Store",
            "Откройте приложение, нажмите '+'",
            "Выберите 'Импорт профиля' → 'Файл'",
            "Выберите ваш .ovpn файл",
            "Нажмите 'Импорт'",
            "Включите переключатель для подключения"
          ]
        },
        ios: {
          name: "iOS",
          steps: [
            "Скачайте OpenVPN Connect из App Store",
            "Откройте .ovpn файл из Файлов",
            "Нажмите Поделиться → OpenVPN Connect",
            "Нажмите 'Добавить'",
            "Разрешите конфигурацию VPN",
            "Включите для подключения"
          ]
        },
        windows: {
          name: "Windows",
          steps: [
            "Скачайте OpenVPN GUI с openvpn.net",
            "Установите приложение",
            "Скопируйте .ovpn в папку OpenVPN\\config",
            "Нажмите правой кнопкой на иконку в трее",
            "Выберите профиль → Подключить"
          ]
        },
        macos: {
          name: "macOS",
          steps: [
            "Скачайте Tunnelblick с tunnelblick.net",
            "Установите приложение",
            "Дважды кликните на .ovpn файл",
            "Выберите 'Только для меня'",
            "Нажмите иконку → Подключить"
          ]
        }
      }
    },

    // Payment
    payment: {
      processing: "Обработка платежа...",
      success: "Оплата прошла успешно!",
      failed: "Ошибка оплаты",
      tryAgain: "Попробуйте ещё раз",
      payNow: "Оплатить {amount}",
      secure: "Безопасная оплата"
    },

    // Common
    common: {
      loading: "Загрузка...",
      error: "Ошибка",
      success: "Успешно",
      cancel: "Отмена",
      confirm: "Подтвердить",
      back: "Назад",
      next: "Далее",
      copy: "Скопировано!",
      configDownloaded: "Конфиг скачан!"
    },

    // Errors
    errors: {
      selectPlan: "Выберите тариф",
      invalidPromo: "Неверный промокод",
      purchaseFailed: "Ошибка покупки",
      loadFailed: "Ошибка загрузки данных"
    },

    // Payment Result Pages
    paymentSuccess: "Оплата прошла успешно!",
    paymentSuccessDesc: "Спасибо за покупку! Ваш VPN сертификат уже доступен.",
    goToMyVpns: "Перейти к моим VPN",
    backToStore: "Вернуться в магазин",
    paymentFailed: "Оплата не прошла",
    paymentFailedDesc: "К сожалению, платёж не был завершён. Попробуйте ещё раз или свяжитесь с поддержкой.",
    tryAgain: "Попробовать снова",
    contactSupport: "Связаться с поддержкой"
  },

  en: {
    // Brand
    brand: "VPN TEA",
    slogan: "Calm. Secure. Natural.",

    // Navigation
    nav: {
      shop: "Shop",
      myVpn: "My VPN",
      invite: "Invite",
      guide: "Guide"
    },

    // Store Page
    store: {
      title: "VPN TEA",
      subtitle: "Calm. Secure. Natural.",
      features: {
        encryption: "AES-256",
        fast: "Fast",
        private: "Private"
      },
      choosePlan: "Choose Your Blend",
      devices: "Devices",
      devicesCount: "Number of devices",
      extraDevice: "+{price} after {count}",
      promoCode: "Promo Code",
      enterCode: "Enter code",
      apply: "Apply",
      discountApplied: "Discount applied: -{amount}",
      total: "Total",
      getVpn: "Get VPN TEA",
      processing: "Brewing...",
      slotsAvailable: "{count} slots",
      bestValue: "Best Value",
      month: "mo",
      included: "included",
      device: "device",
      devices_plural: "devices"
    },

    // Plans
    plans: {
      features: {
        unlimited: "Unlimited bandwidth",
        allServers: "All servers",
        support: "24/7 support",
        savings: "{percent}% savings",
        priority: "Priority support"
      }
    },

    // Success Page
    success: {
      title: "Your TEA is Ready",
      subtitle: "VPN certificates brewed successfully",
      download: "Download",
      qrCode: "QR Code",
      howToConnect: "How to Connect",
      stepByStep: "Step-by-step guide",
      myVpnTea: "My VPN TEA",
      manageCerts: "Manage certificates",
      backToShop: "Back to Shop"
    },

    // My VPNs Page
    myVpns: {
      title: "My VPN TEA",
      empty: "No VPN TEA Yet",
      emptyDesc: "Get your first cup of secure connection",
      getVpn: "Get VPN TEA",
      issued: "Issued",
      expires: "Expires",
      expiresIn: "Expires in {days} days",
      renew: "Renew",
      download: "Download",
      qrCode: "QR Code",
      status: {
        active: "Active",
        expired: "Expired",
        revoked: "Revoked"
      }
    },

    // Referral Page
    referral: {
      title: "Invite Friends",
      shareTheTea: "Share the TEA",
      earnPercent: "Earn 10% from each friend's purchase",
      friends: "Friends",
      earned: "Earned",
      balance: "Your Balance",
      appliedToNext: "Applied to next purchase",
      yourCode: "Your Code",
      share: "Share with Friends",
      gotCode: "Got a Code?",
      howItWorks: "How it Works",
      step1: "Share Your Code",
      step1desc: "Send to friends",
      step2: "Friend Subscribes",
      step2desc: "They get VPN TEA",
      step3: "You Earn 10%",
      step3desc: "Automatic reward"
    },

    // Instructions Page
    instructions: {
      title: "Connection Guide",
      brewConnection: "Brew Your Connection",
      simpleSteps: "Simple steps to get started",
      setup: "Setup",
      downloadApp: "Download App",
      troubleshooting: "Troubleshooting",
      issues: {
        connectionFailed: "Connection Failed",
        connectionFailedDesc: "Check internet, try different server",
        slowSpeed: "Slow Speed",
        slowSpeedDesc: "Connect to nearest server location",
        certError: "Certificate Error",
        certErrorDesc: "Re-download .ovpn from My VPN"
      },
      needHelp: "Need Help?",
      support247: "We're here for you 24/7",
      contactSupport: "Contact Support",
      platforms: {
        android: {
          name: "Android",
          steps: [
            "Download OpenVPN Connect from Play Store",
            "Open app, tap '+' button",
            "Select 'Import Profile' → 'File'",
            "Choose your .ovpn file",
            "Tap 'Import'",
            "Toggle switch to connect"
          ]
        },
        ios: {
          name: "iOS",
          steps: [
            "Download OpenVPN Connect from App Store",
            "Open .ovpn file from Files",
            "Tap Share → OpenVPN Connect",
            "Tap 'Add'",
            "Allow VPN configuration",
            "Toggle to connect"
          ]
        },
        windows: {
          name: "Windows",
          steps: [
            "Download OpenVPN GUI from openvpn.net",
            "Install application",
            "Copy .ovpn to OpenVPN\\config folder",
            "Right-click tray icon",
            "Select profile → Connect"
          ]
        },
        macos: {
          name: "macOS",
          steps: [
            "Download Tunnelblick from tunnelblick.net",
            "Install application",
            "Double-click .ovpn file",
            "Choose 'Only Me'",
            "Click icon → Connect"
          ]
        }
      }
    },

    // Payment
    payment: {
      processing: "Processing payment...",
      success: "Payment successful!",
      failed: "Payment failed",
      tryAgain: "Try again",
      payNow: "Pay {amount}",
      secure: "Secure payment"
    },

    // Common
    common: {
      loading: "Loading...",
      error: "Error",
      success: "Success",
      cancel: "Cancel",
      confirm: "Confirm",
      back: "Back",
      next: "Next",
      copy: "Copied!",
      configDownloaded: "Config downloaded!"
    },

    // Errors
    errors: {
      selectPlan: "Please select a plan",
      invalidPromo: "Invalid promo code",
      purchaseFailed: "Purchase failed",
      loadFailed: "Failed to load data"
    },

    // Payment Result Pages
    paymentSuccess: "Payment Successful!",
    paymentSuccessDesc: "Thank you for your purchase! Your VPN certificate is now available.",
    goToMyVpns: "Go to My VPNs",
    backToStore: "Back to Store",
    paymentFailed: "Payment Failed",
    paymentFailedDesc: "Unfortunately, the payment was not completed. Please try again or contact support.",
    tryAgain: "Try Again",
    contactSupport: "Contact Support"
  }
};

export const getTranslation = (lang, key) => {
  const keys = key.split('.');
  let value = translations[lang] || translations.ru;

  for (const k of keys) {
    value = value?.[k];
  }

  return value || key;
};

export const t = (lang, key, params = {}) => {
  let text = getTranslation(lang, key);

  if (typeof text === 'string') {
    Object.keys(params).forEach(param => {
      text = text.replace(`{${param}}`, params[param]);
    });
  }

  return text;
};
