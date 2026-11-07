import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { STORAGE_KEYS } from "@/config/app";
import { useDemoMode } from "@/contexts/DemoModeContext";
import type { AuthSession, User } from "@/types";

interface AuthContextValue {
  session: AuthSession | null;
  signIn: (s: AuthSession) => void;
  signOut: () => Promise<void>;
  updateUser: (patch: Partial<User>) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

const readSession = (): AuthSession | null => {
  try {
    const raw = localStorage.getItem(STORAGE_KEYS.session);
    return raw ? (JSON.parse(raw) as AuthSession) : null;
  } catch {
    return null;
  }
};

export function AuthProvider({ children }: { children: ReactNode }) {
  const { auth } = useDemoMode();
  const [session, setSession] = useState<AuthSession | null>(readSession);

  const persist = useCallback((s: AuthSession | null) => {
    setSession(s);
    if (s) localStorage.setItem(STORAGE_KEYS.session, JSON.stringify(s));
    else localStorage.removeItem(STORAGE_KEYS.session);
  }, []);

  const signOut = useCallback(async () => {
    await auth.logout().catch(() => undefined);
    persist(null);
  }, [auth, persist]);

  const updateUser = useCallback(
    (patch: Partial<User>) => setSession((s) => {
      if (!s) return s;
      const next = { ...s, user: { ...s.user, ...patch } };
      localStorage.setItem(STORAGE_KEYS.session, JSON.stringify(next));
      return next;
    }),
    [],
  );

  const value = useMemo(() => ({ session, signIn: persist, signOut, updateUser }), [session, persist, signOut, updateUser]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const useAuth = (): AuthContextValue => {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
};
