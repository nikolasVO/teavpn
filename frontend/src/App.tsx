import { BrowserRouter, Route, Routes } from "react-router-dom";
import { HelmetProvider } from "react-helmet-async";
import { MotionConfig } from "framer-motion";
import { Toaster } from "sonner";
import { ThemeProvider, useTheme } from "@/contexts/ThemeContext";
import { DemoModeProvider } from "@/contexts/DemoModeContext";
import { AuthProvider } from "@/contexts/AuthContext";
import { Layout } from "@/components/layout/Layout";
import { DashboardLayout } from "@/components/dashboard/DashboardLayout";
import { RequireAuth } from "@/components/auth/RequireAuth";
import HomePage from "@/pages/HomePage";
import TariffsPage from "@/pages/TariffsPage";
import VipPage from "@/pages/VipPage";
import ConnectPage from "@/pages/ConnectPage";
import LegalPage from "@/pages/LegalPage";
import CheckoutPage from "@/pages/CheckoutPage";
import CheckoutSuccessPage from "@/pages/CheckoutSuccessPage";
import LoginPage from "@/pages/LoginPage";
import NotFoundPage from "@/pages/NotFoundPage";
import HelpPage from "@/pages/HelpPage";
import HelpStatsPage from "@/pages/HelpStatsPage";
import BrandPage from "@/pages/BrandPage";
import HelpArticlePage from "@/pages/HelpArticlePage";
import { TgHelpArticleScreen, TgHelpScreen } from "@/miniapp/screens/Help";
import { TgDevicesScreen } from "@/miniapp/screens/Devices";
import DashboardHomePage from "@/pages/dashboard/DashboardHomePage";
import { SubscriptionDetailPage, SubscriptionsPage } from "@/pages/dashboard/SubscriptionsPages";
import { DevicesPage, ServersPage } from "@/pages/dashboard/DevicesServersPages";
import { PaymentsPage, SupportPage, SupportThreadPage } from "@/pages/dashboard/PaymentsSupportPages";
import { SettingsPage } from "@/pages/dashboard/SettingsPage";
import { TelegramMiniAppLayout } from "@/miniapp/TgLayout";
import { TgBuyScreen, TgHomeScreen } from "@/miniapp/screens/HomeBuy";
import { TgCheckoutRoute, TgReadyScreen } from "@/miniapp/screens/Checkout";
import {
  TgHistoryScreen,
  TgProfileScreen,
  TgServersScreen,
  TgSubscriptionDetailScreen,
  TgSubscriptionsScreen,
  TgSupportScreen,
  TgSupportThreadScreen,
} from "@/miniapp/screens/Lists";

function ThemedToaster() {
  const { theme } = useTheme();
  return <Toaster theme={theme} position="top-center" richColors />;
}

export default function App() {
  return (
    <HelmetProvider>
      <ThemeProvider>
        <DemoModeProvider>
          <AuthProvider>
            <MotionConfig reducedMotion="user">
              <BrowserRouter>
                <Routes>
                  <Route element={<Layout />}>
                    <Route index element={<HomePage />} />
                    <Route path="tariffs" element={<TariffsPage />} />
                    <Route path="vip" element={<VipPage />} />
                    <Route path="connect" element={<ConnectPage />} />
                    <Route path="connect/:device" element={<ConnectPage />} />
                    <Route path="connect/:device/:app" element={<ConnectPage />} />
                    <Route path="legal/:doc" element={<LegalPage />} />
                    <Route path="help" element={<HelpPage />} />
                    <Route path="help/stats" element={<HelpStatsPage />} />
                    <Route path="help/:slug" element={<HelpArticlePage />} />
                    <Route path="brand" element={<BrandPage />} />
                    <Route path="checkout" element={<CheckoutPage />} />
                    <Route path="checkout/success" element={<CheckoutSuccessPage />} />
                    <Route path="login" element={<LoginPage />} />
                    <Route path="*" element={<NotFoundPage />} />
                  </Route>
                  <Route path="tg" element={<TelegramMiniAppLayout />}>
                    <Route index element={<TgHomeScreen />} />
                    <Route path="buy" element={<TgBuyScreen />} />
                    <Route path="checkout" element={<TgCheckoutRoute />} />
                    <Route path="ready" element={<TgReadyScreen />} />
                    <Route path="subscriptions" element={<TgSubscriptionsScreen />} />
                    <Route path="subscriptions/:id" element={<TgSubscriptionDetailScreen />} />
                    <Route path="servers" element={<TgServersScreen />} />
                    <Route path="devices" element={<TgDevicesScreen />} />
                    <Route path="history" element={<TgHistoryScreen />} />
                    <Route path="support" element={<TgSupportScreen />} />
                    <Route path="support/:id" element={<TgSupportThreadScreen />} />
                    <Route path="profile" element={<TgProfileScreen />} />
                    <Route path="help" element={<TgHelpScreen />} />
                    <Route path="help/:slug" element={<TgHelpArticleScreen />} />
                  </Route>
                  <Route element={<RequireAuth />}>
                    <Route path="dashboard" element={<DashboardLayout />}>
                      <Route index element={<DashboardHomePage />} />
                      <Route path="subscriptions" element={<SubscriptionsPage />} />
                      <Route path="subscriptions/:id" element={<SubscriptionDetailPage />} />
                      <Route path="devices" element={<DevicesPage />} />
                      <Route path="servers" element={<ServersPage />} />
                      <Route path="payments" element={<PaymentsPage />} />
                      <Route path="support" element={<SupportPage />} />
                      <Route path="support/:id" element={<SupportThreadPage />} />
                      <Route path="settings" element={<SettingsPage />} />
                    </Route>
                  </Route>
                </Routes>
              </BrowserRouter>
              <ThemedToaster />
            </MotionConfig>
          </AuthProvider>
        </DemoModeProvider>
      </ThemeProvider>
    </HelmetProvider>
  );
}
