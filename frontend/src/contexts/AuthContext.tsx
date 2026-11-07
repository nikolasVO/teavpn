import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { persistSession, readSession, SESSION_EVENT } from "@/services/api/session";
import type { AuthSession, User } from "@/types";

interface AuthContextValue {
  session: AuthSession | null;
  signIn: (s: AuthSession) => void;
  signOut: () => Promise<void>;
  updateUser: (patch: Partial<User>) => void;
}
const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const { auth, demoMode } = useDemoMode();
  const [stored, setStored] = useState<AuthSession | null>(() => readSession(demoMode));
  const session = stored?.isDemo === demoMode ? stored : null;

  useEffect(() => {
    const sync = () => setStored(readSession(demoMode));
    sync();
    window.addEventListener(SESSION_EVENT, sync);
    window.addEventListener("storage", sync);
    return () => { window.removeEventListener(SESSION_EVENT, sync); window.removeEventListener("storage", sync); };
  }, [demoMode]);

  const signIn = useCallback((next: AuthSession) => {
    persistSession(next, demoMode);
    setStored(next);
  }, [demoMode]);
  const signOut = useCallback(async () => {
    await auth.logout().catch(() => undefined);
    persistSession(null, demoMode);
    setStored(null);
  }, [auth, demoMode]);
  const updateUser = useCallback((patch: Partial<User>) => {
    const current = readSession(demoMode);
    if (!current) return;
    const next = { ...current, user: { ...current.user, ...patch, id: current.user.id, isDemo: demoMode } };
    persistSession(next, demoMode);
    setStored(next);
  }, [demoMode]);
  const value = useMemo(() => ({ session, signIn, signOut, updateUser }), [session, signIn, signOut, updateUser]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const useAuth = (): AuthContextValue => {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
};
