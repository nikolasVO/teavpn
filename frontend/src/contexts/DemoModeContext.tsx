import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { DEMO_MODE_DEFAULT } from "@/config/app";
import { getAuthService, getVpnService, type AuthService, type VpnService } from "@/services";

interface DemoModeContextValue {
  demoMode: boolean;
  setDemoMode: (v: boolean) => void;
  toggleDemoMode: () => void;
  service: VpnService;
  auth: AuthService;
}

const DemoModeContext = createContext<DemoModeContextValue | null>(null);

export function DemoModeProvider({ children }: { children: ReactNode }) {
  // Old demo preferences must never put production visitors into mock mode.
  const [demoMode, setDemoMode] = useState<boolean>(DEMO_MODE_DEFAULT);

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
