import React, { useEffect } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, useLocation } from "react-router-dom";
import { ThemeProvider } from "next-themes";
import { AdminAuthProvider, useAdminAuth } from "./App";
import AdminRouters from "./pages/admin/AdminRouters";
import { Toaster } from "./components/ui/sonner";
import "./index.css";

function FleetRoute() {
  const location = useLocation();
  const { adminToken } = useAdminAuth();
  const inFleet = location.pathname === "/admin/routers" || location.pathname.startsWith("/admin/routers/");
  useEffect(() => {
    if (!adminToken) window.location.replace("/admin/login");
    else if (!inFleet) window.location.assign(location.pathname + location.search + location.hash);
  }, [adminToken, inFleet, location.pathname, location.search, location.hash]);
  if (!adminToken || !inFleet) return <div className="fleet-route-loading" role="status">Открываем панель администратора…</div>;
  return <AdminRouters/>;
}

createRoot(document.getElementById("root")).render(
  <React.StrictMode><ThemeProvider attribute="class" defaultTheme="system" enableSystem><BrowserRouter><AdminAuthProvider><FleetRoute/><Toaster position="top-center" richColors/></AdminAuthProvider></BrowserRouter></ThemeProvider></React.StrictMode>,
);
