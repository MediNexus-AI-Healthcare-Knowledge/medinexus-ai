import { useState } from "react";
import { api } from "../api/client";
import type { KnowledgeGap } from "../api/types";
import { dateTime } from "../format";
import { useApi } from "../useApi";
import { ErrorNotice } from "./Notice";

const REASONS: Record<string, string> = {
  no_matching_document: "No approved document was found",
  documents_do_not_answer: "The documents found don't answer it",
  answer_not_verified: "The answer couldn't be confirmed",
};

/** Questions that approved documents could not answer, so that someone can add the missing document. */
export function KnowledgeGaps() {
  const [status, setStatus] = useState<"open" | "resolved">("open");
  const { data: gaps, error, reload } = useApi<KnowledgeGap[]>(`/knowledge-gaps?status=${status}`);
  const [problem, setProblem] = useState<unknown>(null);

  async function change(gap: KnowledgeGap) {
    setProblem(null);
    try {
      await api("PATCH", `/knowledge-gaps/${gap.id}`, { status: gap.status === "open" ? "resolved" : "open" });
      await reload();
    } catch (failure) {
      setProblem(failure);
    }
  }

  return (
    <section className="panel" aria-labelledby="gaps-title">
      <div className="page-title">
        <h2 id="gaps-title">Questions without an answer</h2>
        <label className="inline">
          Show
          <select value={status} onChange={(event) => setStatus(event.target.value as "open" | "resolved")}>
            <option value="open">Open</option>
            <option value="resolved">Resolved</option>
          </select>
        </label>
      </div>
      <ErrorNotice error={error ?? problem} />
      {gaps?.length === 0 && <p className="muted">There are none.</p>}
      <ul className="rows">
        {gaps
          ?.filter((gap) => gap.status === status)
          .map((gap) => (
            <li key={gap.id}>
              <span>
                {gap.question}
                <small className="block-wide">
                  {REASONS[gap.reason] ?? gap.reason}, {dateTime(gap.created_at)}
                </small>
              </span>
              <button type="button" className="quiet" onClick={() => change(gap)}>
                {gap.status === "open" ? "Mark as resolved" : "Open again"}
              </button>
            </li>
          ))}
      </ul>
    </section>
  );
}
