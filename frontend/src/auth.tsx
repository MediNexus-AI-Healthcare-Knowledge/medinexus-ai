import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { api, ApiError, devToken, setSignedOutHandler, setTokenSource } from "./api/client";
import type { AuthConfig, Role, UserProfile } from "./api/types";
import type { EntraSignIn } from "./entra";

interface Auth {
  config: AuthConfig | null;
  user: UserProfile | null;
  loading: boolean;
  error: unknown;
  signInAs: (username: string) => Promise<void>;
  signInWithEntra: () => Promise<void>;
  signOut: () => void;
  hasRole: (...roles: Role[]) => boolean;
}

const AuthContext = createContext<Auth | null>(null);

interface Session {
  config: AuthConfig;
  user: UserProfile | null;
  error: unknown;
}

let entra: EntraSignIn | null = null;
let starting: Promise<Session> | undefined;

/** Runs once for each page load, because the answer from Microsoft in the address can be used only once. */
function start(): Promise<Session> {
  starting ??= (async () => {
    const config = await api<AuthConfig>("GET", "/auth/config");
    let signedIn = devToken.get() !== null;
    try {
      if (config.mode === "entra") {
        // Loaded only when it is needed, because the library is large.
        const { EntraSignIn } = await import("./entra");
        entra = await EntraSignIn.start(config);
        setTokenSource(() => entra!.accessToken());
        signedIn = entra.signedIn;
      }
      return { config, user: signedIn ? await api<UserProfile>("GET", "/users/me") : null, error: null };
    } catch (error) {
      // A session that has ended needs no error message.
      const expired = error instanceof ApiError && error.status === 401;
      return { config, user: null, error: expired ? null : error };
    }
  })();
  return starting;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [user, setUser] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    setSignedOutHandler(() => {
      devToken.clear();
      setUser(null);
    });
    start()
      .then((session) => {
        setConfig(session.config);
        setUser(session.user);
        setError(session.error);
      }, setError)
      .finally(() => setLoading(false));
  }, []);

  const signInAs = useCallback(async (username: string) => {
    const result = await api<{ access_token: string }>("POST", "/auth/dev-login", { username });
    devToken.set(result.access_token);
    setUser(await api<UserProfile>("GET", "/users/me"));
    setError(null);
  }, []);

  const signInWithEntra = useCallback(async () => {
    await entra?.signIn();
  }, []);

  const signOut = useCallback(() => {
    devToken.clear();
    setUser(null);
    entra?.signOut().catch(setError);
  }, []);

  const hasRole = (...roles: Role[]) => roles.some((role) => user?.roles.includes(role));
  return (
    <AuthContext value={{ config, user, loading, error, signInAs, signInWithEntra, signOut, hasRole }}>
      {children}
    </AuthContext>
  );
}

export function useAuth(): Auth {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth needs an AuthProvider");
  return auth;
}
