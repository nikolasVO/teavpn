import React, { useEffect } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, useLocation } from "react-router-dom";
import { ThemeProvider } from "next-themes";
import { AdminAuthProvider, useAdminAuth } from "./App";
import AdminInfrastructure from "./pages/admin/AdminInfrastructure";
import { Toaster } from "./components/ui/sonner";
import "./index.css";

function InfrastructureRoute() {
  const location = useLocation();
  const { adminToken } = useAdminAuth();
  const ownRoute = /^\/admin\/infrastructure\/?$/.test(location.pathname);
  useEffect(() => {
    if (!adminToken) window.location.replace("/admin/login");
    else if (!ownRoute) window.location.assign(location.pathname + location.search + location.hash);
  }, [adminToken, ownRoute, location.pathname, location.search, location.hash]);
  if (!adminToken || !ownRoute) return <div className="infra-loading" role="status">Открываем панель администратора…</div>;
  return <AdminInfrastructure/>;
}

createRoot(document.getElementById("root")).render(
  <React.StrictMode><ThemeProvider attribute="class" defaultTheme="system" enableSystem><BrowserRouter><AdminAuthProvider><InfrastructureRoute/><Toaster position="top-center" richColors/></AdminAuthProvider></BrowserRouter></ThemeProvider></React.StrictMode>,
);
