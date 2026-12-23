import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { api, setSignedOutHandler, token } from "./api/client";
import type { Role, UserProfile } from "./api/types";

interface Auth {
  user: UserProfile | null;
  loading: boolean;
  signIn: (accessToken: string) => Promise<void>;
  signOut: () => void;
  hasRole: (...roles: Role[]) => boolean;
}

const AuthContext = createContext<Auth | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState(token.get() !== null);

  const signOut = useCallback(() => {
    token.clear();
    setUser(null);
  }, []);

  const signIn = useCallback(async (accessToken: string) => {
    token.set(accessToken);
    setUser(await api<UserProfile>("GET", "/users/me"));
  }, []);

  useEffect(() => {
    setSignedOutHandler(signOut);
    if (!token.get()) return;
    api<UserProfile>("GET", "/users/me")
      .then(setUser, signOut)
      .finally(() => setLoading(false));
  }, [signOut]);

  const hasRole = (...roles: Role[]) => roles.some((role) => user?.roles.includes(role));
  return <AuthContext value={{ user, loading, signIn, signOut, hasRole }}>{children}</AuthContext>;
}

export function useAuth(): Auth {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth needs an AuthProvider");
  return auth;
}
