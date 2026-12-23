import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { AuthConfig } from "../api/types";
import { useAuth } from "../auth";
import { ErrorNotice, Notice } from "../components/Notice";

export function LoginPage() {
  const { signIn } = useAuth();
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    api<AuthConfig>("GET", "/auth/config").then(setConfig, setError);
  }, []);

  async function choose(username: string) {
    setBusy(true);
    setError(null);
    try {
      const result = await api<{ access_token: string }>("POST", "/auth/dev-login", { username });
      await signIn(result.access_token);
    } catch (problem) {
      setError(problem);
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <h1>MediNexus AI</h1>
      <p>Answers from your organization's approved guidelines, policies and procedures.</p>
      <ErrorNotice error={error} />
      {config?.mode === "entra" && <Notice tone="info">Microsoft Entra ID sign-in is added in Phase 7.</Notice>}
      {config?.mode === "dev" && (
        <section aria-labelledby="demo-users">
          <h2 id="demo-users">Choose a demo user</h2>
          <p className="muted">Development sign-in. No password is needed, and it can't be turned on in production.</p>
          <ul className="demo-users">
            {config.dev_users.map((user) => (
              <li key={user.username}>
                <button type="button" disabled={busy} onClick={() => choose(user.username)}>
                  <strong>{user.description}</strong>
                  <span>{user.display_name}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}
