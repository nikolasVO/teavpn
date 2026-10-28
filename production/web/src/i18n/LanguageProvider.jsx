import { createContext, useContext, useState, useEffect } from 'react';
import { translations, t as translate } from './translations';

const LanguageContext = createContext();

export const useLanguage = () => {
  const context = useContext(LanguageContext);
  if (!context) {
    throw new Error('useLanguage must be used within LanguageProvider');
  }
  return context;
};

export const LanguageProvider = ({ children }) => {
  const [lang, setLang] = useState(() => {
    // Check Telegram WebApp language first
    const tg = window.Telegram?.WebApp;
    if (tg?.initDataUnsafe?.user?.language_code) {
      const tgLang = tg.initDataUnsafe.user.language_code;
      return tgLang === 'ru' ? 'ru' : 'en';
    }

    // Check localStorage
    const saved = localStorage.getItem('vpn_tea_lang');
    if (saved && (saved === 'ru' || saved === 'en')) {
      return saved;
    }

    // Check browser language
    const browserLang = navigator.language?.slice(0, 2);
    return browserLang === 'ru' ? 'ru' : 'ru'; // Default to Russian
  });

  useEffect(() => {
    localStorage.setItem('vpn_tea_lang', lang);
  }, [lang]);

  const t = (key, params = {}) => translate(lang, key, params);

  const toggleLanguage = () => {
    setLang(prev => prev === 'ru' ? 'en' : 'ru');
  };

  return (
    <LanguageContext.Provider value={{ lang, setLang, t, toggleLanguage }}>
      {children}
    </LanguageContext.Provider>
  );
};

export default LanguageProvider;
