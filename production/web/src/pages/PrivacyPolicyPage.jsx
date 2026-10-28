import { useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import { ArrowLeft, Shield, Eye, Lock, Database, Globe, AlertTriangle, Mail } from "lucide-react";
import { Button } from "../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../components/ui/card";

const PrivacyPolicyPage = () => {
  const navigate = useNavigate();

  const sections = [
    {
      icon: Database,
      title: "1. Какие данные мы собираем",
      content: `При использовании сервиса VPN TEA мы собираем следующую информацию:

• **Данные аккаунта**: Telegram ID, имя пользователя, контактные данные (телефон, email — при регистрации через приглашение)
• **Платёжные данные**: История транзакций, токены сохранённых карт (но не данные карт)
• **Данные подключения**: IP-адреса подключений, время сессий, использованный объём трафика
• **DNS-запросы**: Домены, к которым обращаются пользователи через наш VPN-сервис`
    },
    {
      icon: Eye,
      title: "2. Мониторинг DNS-запросов",
      content: `**Важно!** Для обеспечения безопасности и соблюдения законодательства мы осуществляем мониторинг DNS-запросов:

• Записываются домены (но не полные URL или содержимое страниц)
• Данные используются для выявления обращений к ресурсам из реестра Роскомнадзора
• Пользователи группируются по "зонам риска" на основе частоты обращений к запрещённым ресурсам
• Администраторы получают уведомления о подозрительной активности

**Мы НЕ собираем:**
• Содержимое передаваемых данных
• Пароли и личную переписку
• Историю браузера`
    },
    {
      icon: AlertTriangle,
      title: "3. Зоны риска и последствия",
      content: `На основе анализа DNS-запросов пользователи классифицируются по зонам:

🟢 **Зелёная зона** (0-5% запрещённых сайтов) — стандартный режим работы

🟡 **Жёлтая зона** (5-15%) — усиленное наблюдение, возможны предупреждения

🔴 **Красная зона** (более 15%) — автоматическое уведомление администратора, блокировка аккаунта`
    },
    {
      icon: AlertTriangle,
      title: "4. Блокировка аккаунта",
      content: `**ВАЖНО! Пользовательское соглашение о блокировке:**

Администрация VPN TEA оставляет за собой безусловное право заблокировать аккаунт пользователя в следующих случаях:

⛔ **Попадание в красную зону риска** — если пользователь систематически посещает ресурсы из реестра запрещённых сайтов (Роскомнадзор) и процент таких посещений превышает 15% от общего числа DNS-запросов

⛔ **Подозрительная активность** — использование сервиса для противоправных действий

⛔ **Нарушение условий использования** — любые действия, противоречащие настоящей Политике

**Условия блокировки:**

• Блокировка осуществляется **без предварительного уведомления**
• Администрация **не обязана объяснять причины** блокировки
• **Возврат оплаченных средств за подписку НЕ производится**
• Заблокированный пользователь теряет доступ ко всем сертификатам и услугам
• Решение о блокировке является **окончательным и обжалованию не подлежит**

Используя сервис VPN TEA, вы подтверждаете своё согласие с данными условиями.`
    },
    {
      icon: Lock,
      title: "5. Как мы защищаем данные",
      content: `Мы применяем следующие меры безопасности:

• Шифрование данных при передаче (TLS 1.3)
• Шифрование VPN-трафика (OpenVPN AES-256)
• Хранение данных в защищённых базах данных
• Ограниченный доступ к данным (только авторизованные администраторы)
• Регулярное удаление логов подключений (хранение до 30 дней)`
    },
    {
      icon: Globe,
      title: "6. Передача данных третьим лицам",
      content: `Мы можем передать ваши данные:

• **Государственным органам** — по официальному запросу в соответствии с законодательством
• **Платёжным системам** — для обработки транзакций (JUSAN Bank)
• **Telegram** — для авторизации и уведомлений

**Мы НЕ продаём ваши данные рекламодателям или третьим лицам.**`
    },
    {
      icon: Shield,
      title: "7. Ваши права",
      content: `Вы имеете право:

• Запросить копию ваших данных
• Запросить удаление аккаунта и связанных данных
• Отключить автопродление и сохранённые карты
• Обратиться к администрации по любым вопросам

Для реализации прав свяжитесь с нами через Telegram-бот @VPNTeaBot или на email: support@vpntea.kz`
    }
  ];

  return (
    <div className="min-h-screen bg-background">
      {/* Header */}
      <header className="sticky top-0 z-50 bg-background/80 backdrop-blur-xl border-b border-border">
        <div className="max-w-4xl mx-auto px-4 py-4 flex items-center gap-4">
          <Button variant="ghost" size="icon" onClick={() => navigate(-1)}>
            <ArrowLeft className="w-5 h-5" />
          </Button>
          <div className="flex items-center gap-3">
            <Shield className="w-6 h-6 text-primary" />
            <h1 className="text-xl font-bold">Политика конфиденциальности</h1>
          </div>
        </div>
      </header>

      <main className="max-w-4xl mx-auto px-4 py-8">
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          className="space-y-6"
        >
          {/* Intro */}
          <Card>
            <CardContent className="pt-6">
              <p className="text-muted-foreground">
                Последнее обновление: {new Date().toLocaleDateString("ru", { day: "numeric", month: "long", year: "numeric" })}
              </p>
              <p className="mt-4">
                Настоящая Политика конфиденциальности описывает, как VPN TEA ("мы", "наш", "сервис")
                собирает, использует и защищает вашу персональную информацию при использовании нашего
                VPN-сервиса и связанных приложений.
              </p>
              <p className="mt-4 text-primary font-medium">
                Используя сервис VPN TEA, вы соглашаетесь с условиями данной Политики конфиденциальности.
              </p>
            </CardContent>
          </Card>

          {/* Sections */}
          {sections.map((section, index) => (
            <motion.div
              key={index}
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: index * 0.1 }}
            >
              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-3">
                    <section.icon className="w-5 h-5 text-primary" />
                    {section.title}
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="prose prose-sm dark:prose-invert max-w-none">
                    {section.content.split('\n').map((paragraph, i) => (
                      <p key={i} className="mb-2 whitespace-pre-wrap">
                        {paragraph.split('**').map((part, j) =>
                          j % 2 === 1 ? <strong key={j}>{part}</strong> : part
                        )}
                      </p>
                    ))}
                  </div>
                </CardContent>
              </Card>
            </motion.div>
          ))}

          {/* Contact */}
          <Card className="border-primary/30">
            <CardHeader>
              <CardTitle className="flex items-center gap-3">
                <Mail className="w-5 h-5 text-primary" />
                Контакты
              </CardTitle>
            </CardHeader>
            <CardContent>
              <p>По вопросам конфиденциальности и защиты данных:</p>
              <div className="mt-4 space-y-2">
                <p>📧 Email: <a href="mailto:support@vpntea.kz" className="text-primary hover:underline">support@vpntea.kz</a></p>
                <p>🤖 Telegram: <a href="https://t.me/VPNTeaBot" className="text-primary hover:underline">@VPNTeaBot</a></p>
              </div>
            </CardContent>
          </Card>

          {/* Accept Button */}
          <div className="flex justify-center pt-4">
            <Button size="lg" onClick={() => navigate(-1)}>
              Понятно, вернуться назад
            </Button>
          </div>
        </motion.div>
      </main>
    </div>
  );
};

export default PrivacyPolicyPage;
