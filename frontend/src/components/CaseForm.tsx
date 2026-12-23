import { type FormEvent, useState } from "react";
import { api } from "../api/client";
import type { WorkflowCase } from "../api/types";
import { CLAIMS, type CaseKind } from "../cases";
import { ErrorNotice } from "./Notice";

interface Props {
  kind: CaseKind;
  onCreated: (created: WorkflowCase) => void;
  onCancel: () => void;
}

export function CaseForm({ kind, onCreated, onCancel }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    // An empty optional field is left out, and a checked box has the value "true".
    const body = Object.fromEntries([...form].filter(([, value]) => value !== ""));
    setBusy(true);
    setError(null);
    try {
      onCreated(await api<WorkflowCase>("POST", kind.path, body));
    } catch (problem) {
      setError(problem);
      setBusy(false);
    }
  }

  return (
    <form className="panel form" onSubmit={submit}>
      <h2>{kind.start}</h2>
      <p className="muted">This saves a draft. Nothing is sent to the payer yet. Don't enter real patient details.</p>
      <div className="columns">
        <label>
          Member reference <span className="muted">made-up only, such as TEST-1234</span>
          <input name="member_reference" pattern="TEST-\d{4,10}" title="TEST- and 4 to 10 digits" required />
        </label>
        <label>
          Service code <span className="muted">5 letters or digits, such as 72148</span>
          <input name="service_code" pattern="[A-Z0-9]{5}" title="5 capital letters or digits" required />
        </label>
      </div>
      <label>
        Description
        <input name="description" minLength={3} maxLength={300} required />
      </label>
      {kind === CLAIMS ? (
        <div className="columns">
          <label>
            Amount in dollars
            <input name="amount" type="number" min="0.01" step="0.01" required />
          </label>
          <label>
            Date of service
            <input name="date_of_service" type="date" required />
          </label>
          <label>
            Authorization number <span className="muted">if there is one</span>
            <input name="authorization_number" maxLength={50} />
          </label>
        </div>
      ) : (
        <>
          <label>
            Supporting information <span className="muted">clinical indication and earlier treatment</span>
            <textarea name="supporting_information" rows={4} maxLength={4000} />
          </label>
          <label className="check">
            <input name="urgent" type="checkbox" value="true" />
            Urgent
          </label>
        </>
      )}
      <ErrorNotice error={error} />
      <div className="actions">
        <button type="submit" disabled={busy}>
          {busy ? "Saving…" : "Save draft"}
        </button>
        <button type="button" className="quiet" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
