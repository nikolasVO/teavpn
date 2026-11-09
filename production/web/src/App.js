import { useEffect, useState, createContext, useContext } from "react";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import axios from "axios";

// Configure axios to prevent caching
axios.defaults.headers.common['Cache-Control'] = 'no-cache, no-store, must-revalidate';
axios.defaults.headers.common['Pragma'] = 'no-cache';
axios.defaults.headers.common['Expires'] = '0';

// Pages
import StorePage from "./pages/StorePage";
import MyVPNsPage from "./pages/MyVPNsPage";
import ReferralPage from "./pages/ReferralPage";
import InstructionsPage from "./pages/InstructionsPage";
import SuccessPage from "./pages/SuccessPage";
import PaymentCallbackPage from "./pages/PaymentCallbackPage";
import PaymentHistoryPage from "./pages/PaymentHistoryPage";
import JoinClubPage from "./pages/JoinClubPage";
import ClubProfilePage from "./pages/ClubProfilePage";
import CardsPage from "./pages/CardsPage";
import StatsPage from "./pages/StatsPage";
import GiftPage from "./pages/GiftPage";
import GiftClaimPage from "./pages/GiftClaimPage";
import GiftHistoryPage from "./pages/GiftHistoryPage";
import InvitationScreen from "./pages/InvitationScreen";
import InvitationsPage from "./pages/InvitationsPage";
import AdminLogin from "./pages/admin/AdminLogin";
import AdminDashboard from "./pages/admin/AdminDashboard";
import AdminServers from "./pages/admin/AdminServers";
import AdminInfrastructure from "./pages/admin/AdminInfrastructure";
import AdminRouters from "./pages/admin/AdminRouters";
import AdminPlans from "./pages/admin/AdminPlans";
import AdminOrders from "./pages/admin/AdminOrders";
import AdminUsers from "./pages/admin/AdminUsers";
import AdminPromoCodes from "./pages/admin/AdminPromoCodes";
import AdminTelegram from "./pages/admin/AdminTelegram";
import AdminScheduler from "./pages/admin/AdminScheduler";
import AdminClub from "./pages/admin/AdminClub";
import AdminMonitoring from "./pages/admin/AdminMonitoring";
import UserDetailsPage from "./pages/admin/UserDetailsPage";
import PrivacyPolicyPage from "./pages/PrivacyPolicyPage";
import PaymentSuccessPage from "./pages/PaymentSuccessPage";
import PaymentFailPage from "./pages/PaymentFailPage";
import RouterActivatePage from "./pages/RouterActivatePage";

// Components
import { Toaster } from "./components/ui/sonner";
import AnnouncementBanner from "./components/AnnouncementBanner";

// i18n
import { LanguageProvider } from "./i18n/LanguageProvider";

// WebSocket
import { WebSocketProvider } from "./contexts/WebSocketContext";

const BACKEND_URL = window.location.origin;
export const API = `${BACKEND_URL}/api`;
axios.interceptors.request.use(config=>{
  if(String(config.url).startsWith(API)){
    const adminPath=String(config.url).startsWith(`${API}/admin/`) || String(config.url).startsWith(`${API}/scheduler/`) || String(config.url).startsWith(`${API}/telegram/`);
    const access=localStorage.getItem(adminPath ? 'vpn_admin_token' : 'vpn_token');
    if(access)config.headers.Authorization=`Bearer ${access}`;
    else delete config.headers.Authorization;
  }
  return config;
});


// Auth Context
const AuthContext = createContext(null);

export const useAuth = () => useContext(AuthContext);

export const AuthProvider = ({ children }) => {
  const [user,setUser]=useState(null);
  const [token,setToken]=useState(localStorage.getItem("vpn_token"));
  const [loading,setLoading]=useState(true);
  const [needsInvitation,setNeedsInvitation]=useState(false);
  const completeRegistration=(data)=>{
    const access=data.token || localStorage.getItem("vpn_token");
    localStorage.setItem("vpn_token",access);
    axios.defaults.headers.common.Authorization=`Bearer ${access}`;
    setToken(access);setUser(data.user || data);setNeedsInvitation(false);
  };
  const logout=()=>{
    localStorage.removeItem("vpn_token");localStorage.removeItem("vpn_dev_client_id");
    delete axios.defaults.headers.common.Authorization;
    setToken(null);setUser(null);setNeedsInvitation(true);
  };
  const login=async(initData)=>{
    if(!initData || initData==="dev_mode")throw new Error("Откройте вход по email или Telegram");
    const response=await axios.post(`${API}/auth/telegram`,{init_data:initData});
    completeRegistration(response.data);return response.data.user;
  };
  useEffect(()=>{
    let alive=true;
    (async()=>{
      const tg=window.Telegram?.WebApp;tg?.ready();tg?.expand();
      if(window.matchMedia('(prefers-color-scheme: dark)').matches)document.documentElement.classList.add('dark');
      try {
        const access=localStorage.getItem("vpn_token");
        if(access){
          await axios.get(`${API}/user/certificates`,{headers:{Authorization:`Bearer ${access}`}});
          if(alive){setUser(JSON.parse(localStorage.getItem("vpn_user") || '{}'));setNeedsInvitation(false);}
        } else if(tg?.initData){await login(tg.initData);}
        else if(alive)setNeedsInvitation(true);
      } catch(error){if(alive)logout();}
      finally{if(alive)setLoading(false);}
    })();
    return()=>{alive=false};
  },[]);
  return <AuthContext.Provider value={{user,token,loading,login,logout,needsInvitation,completeRegistration}}>{children}</AuthContext.Provider>;
};

// Admin Auth Context
const AdminAuthContext = createContext(null);

export const useAdminAuth = () => useContext(AdminAuthContext);

export const AdminAuthProvider = ({ children }) => {
  const [admin, setAdmin] = useState(null);
  const [adminToken, setAdminToken] = useState(localStorage.getItem("vpn_admin_token"));

  useEffect(() => {
    if (adminToken) {
      axios.defaults.headers.common['Authorization'] = `Bearer ${adminToken}`;
      setAdmin({ token: adminToken });
    }
  }, [adminToken]);

  const adminLogin = async (username, password) => {
    try {
      const response = await axios.post(`${API}/auth/admin/login`, { username, password });
      const { token, admin: adminData } = response.data;

      localStorage.setItem("vpn_admin_token", token);
      axios.defaults.headers.common['Authorization'] = `Bearer ${token}`;
      setAdminToken(token);
      setAdmin(adminData);

      return adminData;
    } catch (error) {
      console.error("Admin login failed:", error);
      throw error;
    }
  };

  const adminLogout = () => {
    localStorage.removeItem("vpn_admin_token");
    delete axios.defaults.headers.common['Authorization'];
    setAdminToken(null);
    setAdmin(null);
  };

  return (
    <AdminAuthContext.Provider value={{ admin, adminToken, adminLogin, adminLogout }}>
      {children}
    </AdminAuthContext.Provider>
  );
};

// Protected Route for Admin
const AdminRoute = ({ children }) => {
  const { adminToken } = useAdminAuth();

  if (!adminToken) {
    return <Navigate to="/admin/login" replace />;
  }

  return children;
};

// Protected wrapper for user routes - shows InvitationScreen for new users
const UserRoutesWrapper = ({ children }) => {
  const { loading, needsInvitation, completeRegistration } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary"></div>
      </div>
    );
  }

  if (needsInvitation) {
    return <InvitationScreen onSuccess={completeRegistration} />;
  }

  return children;
};

function App() {
  return (
    <BrowserRouter>
      <LanguageProvider>
        <AuthProvider>
          <WebSocketWrapper>
            <AdminAuthProvider>
              <div className="min-h-screen bg-background">
                {/* Banner removed */}
                <Routes>
                  {/* User Routes - wrapped with invitation check */}
                  <Route path="/" element={<UserRoutesWrapper><StorePage /></UserRoutesWrapper>} />
                  <Route path="/my-vpns" element={<UserRoutesWrapper><MyVPNsPage /></UserRoutesWrapper>} />
                  <Route path="/referral" element={<UserRoutesWrapper><ReferralPage /></UserRoutesWrapper>} />
                  <Route path="/instructions" element={<UserRoutesWrapper><InstructionsPage /></UserRoutesWrapper>} />
                  <Route path="/payments" element={<UserRoutesWrapper><PaymentHistoryPage /></UserRoutesWrapper>} />
                  <Route path="/router/activate" element={<UserRoutesWrapper><RouterActivatePage /></UserRoutesWrapper>} />
                  <Route path="/success/:orderId" element={<UserRoutesWrapper><SuccessPage /></UserRoutesWrapper>} />
                  <Route path="/payment/callback" element={<PaymentCallbackPage />} />
                  <Route path="/payment/success" element={<PaymentSuccessPage />} />
                  <Route path="/payment/fail" element={<PaymentFailPage />} />

                  {/* Club Routes */}
                  <Route path="/join/:code" element={<UserRoutesWrapper><Navigate to="/club" replace /></UserRoutesWrapper>} />
                  <Route path="/club" element={<UserRoutesWrapper><ClubProfilePage /></UserRoutesWrapper>} />
                  <Route path="/cards" element={<UserRoutesWrapper><CardsPage /></UserRoutesWrapper>} />
                  <Route path="/stats" element={<UserRoutesWrapper><StatsPage /></UserRoutesWrapper>} />
                  <Route path="/invitations" element={<UserRoutesWrapper><InvitationsPage /></UserRoutesWrapper>} />
                  <Route path="/privacy" element={<PrivacyPolicyPage />} />

                  {/* Gift Routes */}
                  <Route path="/gift" element={<UserRoutesWrapper><GiftPage /></UserRoutesWrapper>} />
                  <Route path="/gift/:code" element={<UserRoutesWrapper><GiftClaimPage /></UserRoutesWrapper>} />
                  <Route path="/gifts/claim" element={<UserRoutesWrapper><GiftClaimPage /></UserRoutesWrapper>} />
                  <Route path="/gifts/history" element={<UserRoutesWrapper><GiftHistoryPage /></UserRoutesWrapper>} />

                {/* Admin Routes */}
                <Route path="/admin/login" element={<AdminLogin />} />
                <Route path="/admin" element={<AdminRoute><AdminDashboard /></AdminRoute>} />
                <Route path="/admin/servers" element={<AdminRoute><AdminServers /></AdminRoute>} />
                <Route path="/admin/infrastructure" element={<AdminRoute><AdminInfrastructure /></AdminRoute>} />
                <Route path="/admin/routers" element={<AdminRoute><AdminRouters /></AdminRoute>} />
                <Route path="/admin/plans" element={<AdminRoute><AdminPlans /></AdminRoute>} />
                <Route path="/admin/orders" element={<AdminRoute><AdminOrders /></AdminRoute>} />
                <Route path="/admin/users" element={<AdminRoute><AdminUsers /></AdminRoute>} />
                <Route path="/admin/users/:userId" element={<AdminRoute><UserDetailsPage /></AdminRoute>} />
                <Route path="/admin/promo-codes" element={<AdminRoute><AdminPromoCodes /></AdminRoute>} />
                <Route path="/admin/telegram" element={<AdminRoute><AdminTelegram /></AdminRoute>} />
                <Route path="/admin/scheduler" element={<AdminRoute><AdminScheduler /></AdminRoute>} />
                <Route path="/admin/club" element={<AdminRoute><AdminClub /></AdminRoute>} />
                <Route path="/admin/monitoring" element={<AdminRoute><AdminMonitoring /></AdminRoute>} />
              </Routes>
              <Toaster position="top-center" richColors />
            </div>
          </AdminAuthProvider>
        </WebSocketWrapper>
      </AuthProvider>
      </LanguageProvider>
    </BrowserRouter>
  );
}

// WebSocket wrapper to access auth token
const WebSocketWrapper = ({ children }) => {
  const { token } = useAuth();
  return (
    <WebSocketProvider token={token}>
      {children}
    </WebSocketProvider>
  );
};

export default App;
