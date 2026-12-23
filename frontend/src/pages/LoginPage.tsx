import { useState } from "react";
import { useAuth } from "../auth";
import { ErrorNotice } from "../components/Notice";

export function LoginPage() {
  const { config, error: startError, signInAs, signInWithEntra } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function run(signIn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await signIn();
    } catch (problem) {
      setError(problem);
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <h1>MediNexus AI</h1>
      <p>Answers from your organization's approved guidelines, policies and procedures.</p>
      <ErrorNotice error={error ?? startError} />
      {config?.mode === "entra" && (
        <button type="button" disabled={busy} onClick={() => run(signInWithEntra)}>
          Sign in with Microsoft
        </button>
      )}
      {config?.mode === "dev" && (
        <section aria-labelledby="demo-users">
          <h2 id="demo-users">Choose a demo user</h2>
          <p className="muted">Development sign-in. No password is needed, and it can't be turned on in production.</p>
          <ul className="demo-users">
            {config.dev_users.map((user) => (
              <li key={user.username}>
                <button type="button" disabled={busy} onClick={() => run(() => signInAs(user.username))}>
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
