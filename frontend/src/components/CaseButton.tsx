import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { CaseAction, WorkflowCase } from "../api/types";
import { CASE_STATUS } from "../cases";
import { ErrorNotice } from "./Notice";

/** The step that only a person can take: sending a draft to the payer. */
export function CaseButton({ action }: { action: CaseAction }) {
  const path = `/${action.type === "submit_claim" ? "claims" : "authorizations"}/${action.case_id}`;
  const [current, setCurrent] = useState<WorkflowCase | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  // The case may have moved on since this message was written.
  useEffect(() => {
    api<WorkflowCase>("GET", path).then(setCurrent, setError);
  }, [path]);

  async function run(step: "submit" | "refresh") {
    setBusy(true);
    setError(null);
    try {
      setCurrent(await api<WorkflowCase>("POST", `${path}/${step}`));
    } catch (problem) {
      setError(problem);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="case">
      {current?.status === "draft" ? (
        <button type="button" disabled={busy} onClick={() => run("submit")}>
          {busy ? "Submitting…" : action.label}
        </button>
      ) : (
        current && (
          <span role="status">
            <strong>{action.number}</strong> {CASE_STATUS[current.status].sentence}. {current.status_reason}
          </span>
        )
      )}
      {current?.status === "pending" && (
        <button type="button" className="quiet" disabled={busy} onClick={() => run("refresh")}>
          Check for a decision
        </button>
      )}
      {current && <Link to={path}>Open {action.number}</Link>}
      <ErrorNotice error={error} />
    </div>
  );
}
