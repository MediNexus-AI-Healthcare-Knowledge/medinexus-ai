import { useCallback, useEffect, useState } from "react";
import type { ActivitySummary } from "../api/types";
import { Bars } from "../components/Bars";
import { DailyChart } from "../components/DailyChart";
import { ErrorNotice } from "../components/Notice";
import { Tile } from "../components/Tile";
import { duration, number, percent, words } from "../format";
import { useApi } from "../useApi";

const SERVICES: Record<string, string> = {
  identity: "Identity",
  "agent-orchestration": "Agent Orchestration",
  knowledge: "Knowledge",
  document: "Document",
  workflow: "Workflow",
  "audit-evaluation": "Audit & Evaluation",
};
const OUTCOMES: Record<string, string> = {
  answered: "Answered with sources",
  insufficient_evidence: "Not enough evidence",
  needs_professional: "Referred to a professional",
  completed: "Task done",
  needs_information: "Asked for details",
  not_permitted: "Not allowed for the role",
};
const INTENTS: Record<string, string> = {
  knowledge: "Guidelines and policies",
  document: "Finding documents",
  authorization: "Prior authorization",
  clinical_decision: "Clinical decisions",
  none: "Blocked before sorting",
};

export function MonitoringPage() {
  const [days, setDays] = useState(7);
  const activity = useApi<ActivitySummary>(`/audit-events/summary?days=${days}`);
  const feedback = useApi<{ up: number; down: number }>(`/messages/feedback-summary?days=${days}`);
  const summary = activity.data;
  const rated = (feedback.data?.up ?? 0) + (feedback.data?.down ?? 0);
  const rows = (counts: Record<string, number>, names: Record<string, string>) =>
    Object.entries(counts).map(([key, value]) => ({ name: names[key] ?? words(key), value }));

  return (
    <main className="page">
      <div className="page-title">
        <h1>Monitoring and evaluation</h1>
        <label className="inline">
          Period
          <select value={days} onChange={(event) => setDays(Number(event.target.value))}>
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>
        </label>
      </div>
      <ErrorNotice error={activity.error ?? feedback.error} />

      {summary && (
        <>
          <div className="tiles">
            <Tile label="Requests" value={number(summary.answers)} />
            <Tile
              label="Answered"
              value={percent(summary.by_outcome.answered ?? 0, summary.answers)}
              note="with sources, of all requests"
            />
            <Tile
              label="Typical time"
              value={duration(summary.median_latency_ms)}
              note={summary.p95_latency_ms === null ? undefined : `95% within ${duration(summary.p95_latency_ms)}`}
            />
            <Tile
              label="Rated helpful"
              value={percent(feedback.data?.up ?? 0, rated)}
              note={`${number(rated)} ${rated === 1 ? "rating" : "ratings"}`}
            />
            <Tile label="Open knowledge gaps" value={number(summary.open_knowledge_gaps)} to="/admin" />
          </div>
          <section className="panel" aria-labelledby="daily-title">
            <h2 id="daily-title">Requests per day</h2>
            <DailyChart days={summary.per_day} unit="requests" />
            <p className="muted">Days are in UTC.</p>
          </section>
          {summary.answers > 0 && (
            <div className="columns">
              <section className="panel">
                <Bars caption="What happened" nameHeading="Result" rows={rows(summary.by_outcome, OUTCOMES)} />
              </section>
              <section className="panel">
                <Bars caption="What people asked for" nameHeading="Topic" rows={rows(summary.by_intent, INTENTS)} />
              </section>
            </div>
          )}
        </>
      )}

      <ServiceHealth />
      <section className="panel" aria-labelledby="evaluation-title">
        <h2 id="evaluation-title">Answer quality scores</h2>
        <p>
          There are no scores yet. Automatic evaluation with RAGAS is added in Phase 7. Until then, use the ratings and
          the knowledge gaps.
        </p>
      </section>
    </main>
  );
}

type Health = { status: "ok" | "unavailable" | "unreachable"; dependencies: Record<string, string> };

function ServiceHealth() {
  const [health, setHealth] = useState<Record<string, Health>>({});

  const check = useCallback(() => {
    for (const service of Object.keys(SERVICES)) {
      // A service that isn't ready answers with 503 and says why, so this doesn't treat it as an error.
      fetch(`/api/v1/health/${service}`, { signal: AbortSignal.timeout(15_000) })
        .then((response) => response.json() as Promise<Health>)
        .catch((): Health => ({ status: "unreachable", dependencies: {} }))
        .then((result) => setHealth((current) => ({ ...current, [service]: result })));
    }
  }, []);

  useEffect(() => {
    check();
    const timer = setInterval(check, 30_000);
    return () => clearInterval(timer);
  }, [check]);

  return (
    <section className="panel" aria-labelledby="health-title">
      <h2 id="health-title">Services</h2>
      <ul className="rows">
        {Object.entries(SERVICES).map(([key, name]) => {
          const state = health[key];
          const down = Object.entries(state?.dependencies ?? {}).filter(([, value]) => value !== "ok");
          return (
            <li key={key}>
              {name}
              {!state && <span className="muted">Checking…</span>}
              {state?.status === "ok" && <span className="badge good">Ready</span>}
              {state?.status === "unavailable" && (
                <span className="badge bad">Can't reach: {down.map(([dependency]) => words(dependency)).join(", ")}</span>
              )}
              {state?.status === "unreachable" && <span className="badge bad">Not running</span>}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
