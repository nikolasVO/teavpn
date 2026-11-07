import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { DEMO_MODE_DEFAULT, STORAGE_KEYS } from "@/config/app";
import { getAuthService, getVpnService, type AuthService, type VpnService } from "@/services";

interface DemoModeContextValue {
  demoMode: boolean;
  setDemoMode: (v: boolean) => void;
  toggleDemoMode: () => void;
  service: VpnService;
  auth: AuthService;
}

const DemoModeContext = createContext<DemoModeContextValue | null>(null);

const readDemo = (): boolean => {
  const saved = localStorage.getItem(STORAGE_KEYS.demoMode);
  return saved === null ? DEMO_MODE_DEFAULT : saved === "true";
};

export function DemoModeProvider({ children }: { children: ReactNode }) {
  const [demoMode, setDemoMode] = useState<boolean>(readDemo);

  useEffect(() => {
    localStorage.setItem(STORAGE_KEYS.demoMode, String(demoMode));
  }, [demoMode]);

  const toggleDemoMode = useCallback(() => setDemoMode((v) => !v), []);
  const value = useMemo(
    () => ({ demoMode, setDemoMode, toggleDemoMode, service: getVpnService(demoMode), auth: getAuthService(demoMode) }),
    [demoMode, toggleDemoMode],
  );

  return <DemoModeContext.Provider value={value}>{children}</DemoModeContext.Provider>;
}

export const useDemoMode = (): DemoModeContextValue => {
  const ctx = useContext(DemoModeContext);
  if (!ctx) throw new Error("useDemoMode must be used inside DemoModeProvider");
  return ctx;
};
