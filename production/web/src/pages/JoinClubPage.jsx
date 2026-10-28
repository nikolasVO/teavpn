import { useState, useEffect } from "react";
import { useParams, useNavigate } from "react-router-dom";
import axios from "axios";
import { motion } from "framer-motion";
import { Leaf, CheckCircle, XCircle, User, Phone, Mail, Shield, Loader2 } from "lucide-react";
import { toast } from "sonner";

import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "../components/ui/card";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { API } from "../App";
import { useLanguage } from "../i18n/LanguageProvider";

const JoinClubPage = () => {
  const { code } = useParams();
  const navigate = useNavigate();
  const { lang } = useLanguage();

  const [loading, setLoading] = useState(true);
  const [validating, setValidating] = useState(false);
  const [invitationValid, setInvitationValid] = useState(false);
  const [inviterName, setInviterName] = useState("");
  const [error, setError] = useState(null);

  const [formData, setFormData] = useState({
    full_name: "",
    phone: "",
    email: ""
  });
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (code) {
      validateCode();
    } else {
      setLoading(false);
      setError("No invitation code provided");
    }
  }, [code]);

  const validateCode = async () => {
    setValidating(true);
    try {
      const response = await axios.get(`${API}/invitations/validate/${code}`);
      setInvitationValid(true);
      setInviterName(response.data.inviter_name);
    } catch (err) {
      setError(err.response?.data?.detail || "Invalid or expired invitation");
    } finally {
      setLoading(false);
      setValidating(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();

    if (!formData.full_name || !formData.phone || !formData.email) {
      toast.error(lang === 'ru' ? 'Заполните все поля' : 'Please fill all fields');
      return;
    }

    setSubmitting(true);
    try {
      await axios.post(`${API}/club/register`, {
        invitation_code: code,
        ...formData
      });

      toast.success(lang === 'ru'
        ? 'Регистрация успешна! Войдите через Telegram'
        : 'Registration successful! Login via Telegram');

      // Redirect to main page after short delay
      setTimeout(() => navigate("/"), 2000);

    } catch (err) {
      toast.error(err.response?.data?.detail || "Registration failed");
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center">
        <motion.div
          animate={{ rotate: 360 }}
          transition={{ duration: 1, repeat: Infinity, ease: "linear" }}
        >
          <Loader2 className="w-12 h-12 text-primary" />
        </motion.div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background flex items-center justify-center p-4">
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        className="w-full max-w-md"
      >
        {/* Logo */}
        <div className="text-center mb-8">
          <div className="w-20 h-20 mx-auto bg-primary/10 rounded-full flex items-center justify-center mb-4">
            <Leaf className="w-10 h-10 text-primary" />
          </div>
          <h1 className="text-3xl font-serif font-medium">TEA CLUB</h1>
          <p className="text-muted-foreground mt-2">
            {lang === 'ru' ? 'Приватное сообщество' : 'Private Community'}
          </p>
        </div>

        {error && !invitationValid ? (
          <Card className="border-destructive">
            <CardContent className="pt-6 text-center">
              <XCircle className="w-16 h-16 mx-auto text-destructive mb-4" />
              <h2 className="text-xl font-medium mb-2">
                {lang === 'ru' ? 'Ошибка приглашения' : 'Invalid Invitation'}
              </h2>
              <p className="text-muted-foreground">{error}</p>
              <Button
                variant="outline"
                className="mt-6"
                onClick={() => navigate("/")}
              >
                {lang === 'ru' ? 'На главную' : 'Go Home'}
              </Button>
            </CardContent>
          </Card>
        ) : (
          <Card>
            <CardHeader className="text-center">
              <div className="flex items-center justify-center gap-2 text-primary mb-2">
                <CheckCircle className="w-5 h-5" />
                <span className="text-sm font-medium">
                  {lang === 'ru' ? 'Приглашение действительно' : 'Valid Invitation'}
                </span>
              </div>
              <CardTitle>
                {lang === 'ru' ? 'Присоединиться к клубу' : 'Join the Club'}
              </CardTitle>
              <CardDescription>
                {lang === 'ru'
                  ? `Вас приглашает: ${inviterName}`
                  : `Invited by: ${inviterName}`}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSubmit} className="space-y-4">
                <div className="space-y-2">
                  <Label htmlFor="full_name" className="flex items-center gap-2">
                    <User className="w-4 h-4" />
                    {lang === 'ru' ? 'ФИО' : 'Full Name'}
                  </Label>
                  <Input
                    id="full_name"
                    placeholder={lang === 'ru' ? 'Иван Иванов' : 'John Doe'}
                    value={formData.full_name}
                    onChange={(e) => setFormData({...formData, full_name: e.target.value})}
                    data-testid="full-name-input"
                  />
                </div>

                <div className="space-y-2">
                  <Label htmlFor="phone" className="flex items-center gap-2">
                    <Phone className="w-4 h-4" />
                    {lang === 'ru' ? 'Телефон' : 'Phone'}
                  </Label>
                  <Input
                    id="phone"
                    type="tel"
                    placeholder="+7 777 123 4567"
                    value={formData.phone}
                    onChange={(e) => setFormData({...formData, phone: e.target.value})}
                    data-testid="phone-input"
                  />
                </div>

                <div className="space-y-2">
                  <Label htmlFor="email" className="flex items-center gap-2">
                    <Mail className="w-4 h-4" />
                    {lang === 'ru' ? 'Email' : 'Email'}
                  </Label>
                  <Input
                    id="email"
                    type="email"
                    placeholder="your@email.com"
                    value={formData.email}
                    onChange={(e) => setFormData({...formData, email: e.target.value})}
                    data-testid="email-input"
                  />
                </div>

                <div className="pt-4 space-y-3">
                  <Button
                    type="submit"
                    className="w-full btn-primary"
                    disabled={submitting}
                    data-testid="register-btn"
                  >
                    {submitting ? (
                      <Loader2 className="w-4 h-4 animate-spin mr-2" />
                    ) : (
                      <Shield className="w-4 h-4 mr-2" />
                    )}
                    {lang === 'ru' ? 'Присоединиться' : 'Join Club'}
                  </Button>

                  <p className="text-xs text-center text-muted-foreground">
                    {lang === 'ru'
                      ? `${inviterName} будет вашим гарантом в клубе`
                      : `${inviterName} will be your guarantor`}
                  </p>
                </div>
              </form>
            </CardContent>
          </Card>
        )}
      </motion.div>
    </div>
  );
};

export default JoinClubPage;
