import { useState } from "react";
import { api } from "../api/client";
import type { ChainCheck } from "../api/types";
import { number } from "../format";
import { ErrorNotice, Notice } from "./Notice";

/** Every event holds the fingerprint of the one before it, so a changed or removed event breaks the chain. */
export function AuditCheck() {
  const [result, setResult] = useState<ChainCheck | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function check() {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await api<ChainCheck>("GET", "/audit-events/check"));
    } catch (problem) {
      setError(problem);
    }
    setBusy(false);
  }

  return (
    <div className="audit-check">
      <button type="button" disabled={busy} onClick={check}>
        {busy ? "Checking…" : "Check for changed events"}
      </button>
      <ErrorNotice error={error} />
      {result?.intact && (
        <Notice tone="info">
          All {number(result.checked)} events are unchanged. The last fingerprint is <code>{result.last_hash.slice(0, 16)}</code>.
          Compare it with the log to be sure that no event was removed at the end.
        </Notice>
      )}
      {result && !result.intact && (
        <Notice tone="error">
          Event {number(result.broken_at!)} was changed, or an event before it was removed. Tell whoever is responsible
          for security.
        </Notice>
      )}
    </div>
  );
}
