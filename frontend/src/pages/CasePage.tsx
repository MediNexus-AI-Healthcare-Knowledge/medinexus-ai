import { type FormEvent, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import type { WorkflowCase } from "../api/types";
import { CASE_STATUS, CLAIMS, type CaseKind } from "../cases";
import { ErrorNotice, Notice } from "../components/Notice";
import { dateTime } from "../format";
import { useApi } from "../useApi";

/** One claim or prior authorization request, with the steps that a person can take. */
export function CasePage({ kind }: { kind: CaseKind }) {
  const { caseId } = useParams();
  const path = `${kind.path}/${caseId}`;
  const { data: item, error, setData, reload } = useApi<WorkflowCase>(path);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<unknown>(null);

  async function run(action: () => Promise<WorkflowCase>) {
    setBusy(true);
    setProblem(null);
    try {
      setData(await action());
    } catch (failure) {
      await reload(); // Someone else may have changed it meanwhile.
      setProblem(failure);
    } finally {
      setBusy(false);
    }
  }

  function addInformation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const body = Object.fromEntries(new FormData(event.currentTarget));
    void run(() => api<WorkflowCase>("PATCH", path, body));
  }

  const back = <Link to={kind.path}>Back to {kind.title.toLowerCase()}</Link>;
  if (!item) {
    return (
      <main className="page">
        <p>{back}</p>
        <ErrorNotice error={error} />
        {!error && <p>Loading…</p>}
      </main>
    );
  }

  const status = CASE_STATUS[item.status];
  const editable = item.status === "draft" || item.status === "needs_information";
  const missing = kind === CLAIMS ? "authorization_number" : "supporting_information";
  const facts: [string, string][] = [
    ["Member reference", item.member_reference],
    ["Service code", item.service_code],
    ...((kind === CLAIMS
      ? [
          ["Amount", `$${item.amount}`],
          ["Date of service", item.date_of_service],
          ["Authorization number", item.authorization_number || "Not given"],
        ]
      : [
          ["Urgent", item.urgent ? "Yes" : "No"],
          ["Supporting information", item.supporting_information || "Not given"],
        ]) as [string, string][]),
    ["Payer reference", item.payer_reference ?? "Not sent yet"],
    ["Started by", `${item.created_by_name}, ${dateTime(item.created_at)}`],
  ];

  return (
    <main className="page">
      <p>{back}</p>
      <div className="page-title">
        <div>
          <h1>{item.number}</h1>
          <p>{item.description}</p>
        </div>
        <span className={`badge ${status.tone}`}>{status.label}</span>
      </div>
      {item.status_reason && (
        <Notice tone={item.status === "needs_information" ? "warning" : "info"}>Payer: {item.status_reason}</Notice>
      )}
      <ErrorNotice error={problem ?? error} />

      <section className="panel" aria-label="Details">
        <dl>
          {facts.map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        {(editable || item.status === "submitting") && (
          <div className="step">
            <button type="button" disabled={busy} onClick={() => run(() => api("POST", `${path}/submit`))}>
              {item.status === "draft" ? "Submit to payer" : "Submit again"}
            </button>
            <span className="muted">Check the details first. You can't change them after a decision.</span>
          </div>
        )}
        {item.status === "pending" && (
          <div className="step">
            <button type="button" disabled={busy} onClick={() => run(() => api("POST", `${path}/refresh`))}>
              Check for a decision
            </button>
          </div>
        )}
      </section>

      {editable && (
        <form className="panel form" key={item.updated_at} onSubmit={addInformation}>
          <label>
            {kind === CLAIMS ? "Authorization number" : "Supporting information"}
            {kind === CLAIMS ? (
              <input name={missing} maxLength={50} defaultValue={item.authorization_number ?? ""} required />
            ) : (
              <textarea
                name={missing}
                rows={4}
                maxLength={4000}
                defaultValue={item.supporting_information}
                required
              />
            )}
          </label>
          <div className="actions">
            <button type="submit" className="quiet" disabled={busy}>
              Save
            </button>
          </div>
        </form>
      )}

      <section className="panel" aria-labelledby="history-title">
        <h2 id="history-title">History</h2>
        <ul className="rows">
          {item.history.toReversed().map((event, index) => (
            <li key={index}>
              <span>
                {event.note ?? CASE_STATUS[event.status].label}
                <small className="block-wide">{event.actor === "payer" ? "Payer" : event.actor}</small>
              </span>
              <span className="muted">{dateTime(event.created_at)}</span>
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}
