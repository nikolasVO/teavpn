import type { ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { HelmetProvider } from "react-helmet-async";
import { MotionConfig } from "framer-motion";
import { Toaster } from "sonner";
import { ThemeProvider, useTheme } from "@/contexts/ThemeContext";
import { DemoModeProvider, useDemoMode } from "@/contexts/DemoModeContext";
import { AuthProvider } from "@/contexts/AuthContext";
import { Layout } from "@/components/layout/Layout";
import { DashboardLayout } from "@/components/dashboard/DashboardLayout";
import { RequireAuth } from "@/components/auth/RequireAuth";
import HomePage from "@/pages/HomePage";
import AppsPage from "@/pages/AppsPage";
import TariffsPage from "@/pages/TariffsPage";
import RoutersPage from "@/pages/routers/RoutersPage";
import RouterDetailsPage from "@/pages/routers/RouterDetailsPage";
import RouterOrderPage from "@/pages/routers/RouterOrderPage";
import HowToConnectPage from "@/pages/guides/HowToConnectPage";
import RouterSetupPage from "@/pages/guides/RouterSetupPage";
import MyRoutersPage from "@/pages/dashboard/MyRoutersPage";
import OrdersPage from "@/pages/dashboard/OrdersPage";
import ConnectPage from "@/pages/ConnectPage";
import LegalPage from "@/pages/LegalPage";
import CompanyPage from "@/pages/CompanyPage";
import CheckoutPage from "@/pages/CheckoutPage";
import CheckoutSuccessPage from "@/pages/CheckoutSuccessPage";
import CommercePage from "@/pages/CommercePage";
import PurchaseInstructionsPage from "@/pages/PurchaseInstructionsPage";
import PurchaseStatusPage from "@/pages/PurchaseStatusPage";
import LoginPage from "@/pages/LoginPage";
import NotFoundPage from "@/pages/NotFoundPage";
import HelpPage from "@/pages/HelpPage";
import HelpStatsPage from "@/pages/HelpStatsPage";
import BrandPage from "@/pages/BrandPage";
import HelpArticlePage from "@/pages/HelpArticlePage";
import AppLoginPage from "@/pages/AppLoginPage";
import { TgHelpArticleScreen, TgHelpScreen } from "@/miniapp/screens/Help";
import { TgDevicesScreen } from "@/miniapp/screens/Devices";
import DashboardHomePage from "@/pages/dashboard/DashboardHomePage";
import { SubscriptionDetailPage, SubscriptionsPage } from "@/pages/dashboard/SubscriptionsPages";
import { DevicesPage, ServersPage } from "@/pages/dashboard/DevicesServersPages";
import { SupportPage, SupportThreadPage } from "@/pages/dashboard/PaymentsSupportPages";
import { SettingsPage } from "@/pages/dashboard/SettingsPage";
import { TelegramMiniAppLayout } from "@/miniapp/TgLayout";
import { useTelegramInit } from "@/telegram";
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

function TelegramEntry() {
  const location = useLocation();
  const query = new URLSearchParams(location.search);
  const hash = new URLSearchParams(location.hash.slice(1));
  const telegramEntry = hash.has("tgWebAppData") || query.has("tgWebAppStartParam") || query.has("teavpn_login");
  if (location.pathname === "/" && telegramEntry) return <Navigate to={"/tg" + location.search + location.hash} replace />;
  return null;
}

function AccountAlias({ site, mini }: { site: string; mini: string }) {
  const { ready, inTelegram } = useTelegramInit();
  if (!ready) return <div className="terminal-loading" role="status">Открываем ваш кабинет…</div>;
  return <Navigate to={inTelegram ? mini : site} replace />;
}

function ThemedToaster() {
  const { theme } = useTheme();
  return <Toaster theme={theme} position="top-center" richColors />;
}

function MiniMode({preview,live}:{preview:ReactNode;live:ReactNode}){const {demoMode}=useDemoMode();return demoMode?<>{preview}</>:<>{live}</>;}

export default function App() {
  return (
    <HelmetProvider>
      <ThemeProvider>
        <DemoModeProvider>
          <AuthProvider>
            <MotionConfig reducedMotion="user">
              <BrowserRouter>
                <TelegramEntry />
                <Routes>
                  <Route path="login" element={<LoginPage />} />
                  <Route path="app-login/:requestId" element={<AppLoginPage />} />
                  <Route path="my-vpns" element={<AccountAlias site="/dashboard/subscriptions" mini="/tg/subscriptions" />} />
                  <Route path="instructions" element={<AccountAlias site="/connect" mini="/tg/connect" />} />
                  <Route path="payments" element={<AccountAlias site="/dashboard/payments" mini="/tg/history" />} />
                  <Route element={<Layout />}>
                    <Route index element={<HomePage />} />
                    <Route path="apps" element={<AppsPage />} />
                    <Route path="tariffs" element={<CommercePage />} />
                    <Route path="shop" element={<CommercePage />} />
                    <Route path="purchase/:orderId/instructions" element={<PurchaseInstructionsPage />} />
                    <Route path="purchase/:orderId/status" element={<PurchaseStatusPage />} />
                    <Route path="vip" element={<Navigate to="/tariffs?plan=ultra" replace />} />
                    <Route path="subscriptions" element={<Navigate to="/tariffs" replace />} />
                    <Route path="routers" element={<RoutersPage />} />
                    <Route path="routers/:model" element={<RouterDetailsPage />} />
                    <Route path="routers/:model/order" element={<CommercePage />} />
                    <Route path="connect" element={<HowToConnectPage />} />
                    <Route path="connect/router" element={<RouterSetupPage />} />
                    <Route path="connect/:device" element={<ConnectPage />} />
                    <Route path="connect/:device/:app" element={<ConnectPage />} />
                    <Route path="legal/company" element={<CompanyPage />} />
                    <Route path="legal/:doc" element={<LegalPage />} />
                    <Route path="help" element={<HelpPage />} />
                    <Route path="support" element={<Navigate to="/help" replace />} />
                    <Route path="help/stats" element={<HelpStatsPage />} />
                    <Route path="help/:slug" element={<HelpArticlePage />} />
                    <Route path="brand" element={<BrandPage />} />
                    <Route path="checkout" element={<CommercePage />} />
                    <Route path="checkout/success" element={<CheckoutSuccessPage />} />
                    <Route path="success/:orderId" element={<CheckoutSuccessPage />} />
                    <Route path="payment/fail" element={<CheckoutSuccessPage />} />
                    <Route path="*" element={<NotFoundPage />} />
                  </Route>
                  <Route path="tg" element={<TelegramMiniAppLayout />}>
                    <Route index element={<MiniMode preview={<TgHomeScreen />} live={<DashboardHomePage />} />} />
                    <Route path="buy" element={<CommercePage />} />
                    <Route path="routers" element={<MyRoutersPage />} />
                    <Route path="router-catalog" element={<RoutersPage />} />
                    <Route path="router-catalog/:model" element={<RouterDetailsPage />} />
                    <Route path="router-catalog/:model/order" element={<CommercePage />} />
                    <Route path="apps" element={<AppsPage />} />
                    <Route path="connect" element={<HowToConnectPage />} />
                    <Route path="connect/router" element={<RouterSetupPage />} />
                    <Route path="connect/:device" element={<ConnectPage />} />
                    <Route path="connect/:device/:app" element={<ConnectPage />} />
                    <Route path="shop" element={<CommercePage />} />
                    <Route path="checkout" element={<CommercePage />} />
                    <Route path="purchase/:orderId/instructions" element={<PurchaseInstructionsPage />} />
                    <Route path="purchase/:orderId/status" element={<PurchaseStatusPage />} />
                    <Route path="ready" element={<MiniMode preview={<TgReadyScreen />} live={<CheckoutSuccessPage />} />} />
                    <Route path="subscriptions" element={<MiniMode preview={<TgSubscriptionsScreen />} live={<SubscriptionsPage />} />} />
                    <Route path="subscriptions/:id" element={<MiniMode preview={<TgSubscriptionDetailScreen />} live={<SubscriptionDetailPage />} />} />
                    <Route path="servers" element={<TgServersScreen />} />
                    <Route path="devices" element={<MiniMode preview={<TgDevicesScreen />} live={<DevicesPage />} />} />
                    <Route path="history" element={<MiniMode preview={<TgHistoryScreen />} live={<OrdersPage />} />} />
                    <Route path="support" element={<MiniMode preview={<TgSupportScreen />} live={<HelpPage />} />} />
                    <Route path="support/:id" element={<MiniMode preview={<TgSupportThreadScreen />} live={<HelpPage />} />} />
                    <Route path="profile" element={<MiniMode preview={<TgProfileScreen />} live={<SettingsPage />} />} />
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
                      <Route path="payments" element={<OrdersPage />} />
                      <Route path="routers" element={<MyRoutersPage />} />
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
