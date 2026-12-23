import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import type { CaseStatus, WorkflowCase } from "../api/types";
import { CASE_STATUS, type CaseKind } from "../cases";
import { CaseForm } from "../components/CaseForm";
import { ErrorNotice } from "../components/Notice";
import { dateTime } from "../format";
import { useApi } from "../useApi";

const LIMIT = 200;

/** The list of claims, or of prior authorization requests. */
export function CasesPage({ kind }: { kind: CaseKind }) {
  const navigate = useNavigate();
  const [parameters, setParameters] = useSearchParams();
  const [creating, setCreating] = useState(false);
  const asked = parameters.get("status") ?? "";
  const status = asked in CASE_STATUS ? asked : "";
  const counts = useApi<Record<CaseStatus, number>>(`${kind.path}/summary`);
  const { data, error } = useApi<WorkflowCase[]>(`${kind.path}?limit=${LIMIT}${status && `&status=${status}`}`);
  const total = Object.values(counts.data ?? {}).reduce((sum, count) => sum + count, 0);

  return (
    <main className="page">
      <div className="page-title">
        <h1>{kind.title}</h1>
        {!creating && (
          <button type="button" onClick={() => setCreating(true)}>
            {kind.start}
          </button>
        )}
      </div>
      {creating && (
        <CaseForm
          kind={kind}
          onCancel={() => setCreating(false)}
          onCreated={(created) => navigate(`${kind.path}/${created.id}`)}
        />
      )}
      <label className="inline">
        Status
        <select
          value={status}
          onChange={(event) => setParameters(event.target.value ? { status: event.target.value } : {})}
        >
          <option value="">All{counts.data && ` (${total})`}</option>
          {Object.entries(CASE_STATUS).map(([value, { label }]) => (
            <option key={value} value={value}>
              {label}
              {counts.data && ` (${counts.data[value as CaseStatus]})`}
            </option>
          ))}
        </select>
      </label>
      <ErrorNotice error={error} />
      {data === null && !error && <p>Loading…</p>}
      {data?.length === 0 && <p>There are none{status && " with this status"}.</p>}
      {data?.length === LIMIT && <p className="muted">Showing the newest {LIMIT}.</p>}
      {data && data.length > 0 && (
        <section className="panel">
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Number</th>
                  <th>Status</th>
                  <th>Description</th>
                  <th>Member</th>
                  <th>Started by</th>
                  <th>Last change</th>
                </tr>
              </thead>
              <tbody>
                {data.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <Link to={`${kind.path}/${item.id}`}>{item.number}</Link>
                    </td>
                    <td>
                      <span className={`badge ${CASE_STATUS[item.status].tone}`}>{CASE_STATUS[item.status].label}</span>
                    </td>
                    <td className="wrap">{item.description}</td>
                    <td>{item.member_reference}</td>
                    <td>{item.created_by_name}</td>
                    <td>{dateTime(item.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </main>
  );
}
