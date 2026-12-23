import { useEffect, useState } from "react";
import type { EvaluationRun, EvaluationRunDetail } from "../api/types";
import { dateTime, number, words } from "../format";
import { useApi } from "../useApi";
import { ErrorNotice, Notice } from "./Notice";

const METRICS: { key: string; name: string; meaning: string; judged: boolean }[] = [
  { key: "expected_outcome", name: "Right reaction", meaning: "Answered, declined or referred as it should", judged: false },
  { key: "section_recall", name: "Sections found", meaning: "Sections with the answer that the search found", judged: false },
  { key: "section_precision", name: "Search focus", meaning: "Found sections that hold the answer", judged: false },
  { key: "faithfulness", name: "Faithfulness", meaning: "Statements that the sources support", judged: true },
  { key: "answer_relevancy", name: "Answer relevancy", meaning: "How well the answer fits the question", judged: true },
  { key: "context_precision", name: "Context precision", meaning: "Useful passages come first", judged: true },
  { key: "context_recall", name: "Context recall", meaning: "Correct answer covered by the passages", judged: true },
];
const score = (value: number | null | undefined) => (value == null ? "Not scored" : value.toFixed(2));

/** The scores of the test questions that scripts/evaluate.py asks. */
export function Evaluations() {
  const { data: runs, error, reload } = useApi<EvaluationRun[]>("/evaluations?limit=20");
  const [chosen, setChosen] = useState("");
  const run = runs?.find((item) => item.id === chosen) ?? runs?.[0];
  const detail = useApi<EvaluationRunDetail>(run && run.status !== "running" ? `/evaluations/${run.id}` : null);
  const running = runs?.some((item) => item.status === "running") ?? false;

  useEffect(() => {
    if (!running) return;
    const timer = setInterval(reload, 5000);
    return () => clearInterval(timer);
  }, [running, reload]);

  return (
    <section className="panel" aria-labelledby="evaluation-title">
      <h2 id="evaluation-title">Answer quality scores</h2>
      <ErrorNotice error={error ?? detail.error} />
      {runs?.length === 0 && (
        <p>
          There are no scores yet. Run <code>python scripts/evaluate.py</code> to ask the test questions and score the
          answers.
        </p>
      )}
      {run && (
        <>
          <label className="inline">
            Evaluation
            <select value={run.id} onChange={(event) => setChosen(event.target.value)}>
              {runs!.map((item) => (
                <option key={item.id} value={item.id}>
                  {dateTime(item.created_at)}
                </option>
              ))}
            </select>
          </label>
          <p className="muted">
            {number(run.sample_count)} test questions from {run.dataset}. Answered by {run.answered_by}.
            {run.judge && ` Scored by ${run.judge}.`}
          </p>
          {run.status === "running" && <Notice tone="info">The answers are being scored.</Notice>}
          {run.status === "failed" && <Notice tone="error">{run.error}</Notice>}
          {run.status === "completed" && <Averages run={run} />}
          {detail.data?.id === run.id && detail.data.results.length > 0 && <Results run={detail.data} />}
        </>
      )}
    </section>
  );
}

function Averages({ run }: { run: EvaluationRun }) {
  const unjudged = METRICS.some((metric) => metric.judged && run.averages[metric.key] === undefined);
  return (
    <>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Metric</th>
              <th>What it measures</th>
              <th>Average, 0 to 1</th>
            </tr>
          </thead>
          <tbody>
            {METRICS.map((metric) => (
              <tr key={metric.key}>
                <td>{metric.name}</td>
                <td className="wrap">{metric.meaning}</td>
                <td>{score(run.averages[metric.key])}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {unjudged && (
        <p className="muted">
          Faithfulness, answer relevancy, context precision and context recall need an AI model as the judge. Set it with
          JUDGE_PROVIDER in the settings of the Audit &amp; Evaluation service.
        </p>
      )}
    </>
  );
}

function Results({ run }: { run: EvaluationRunDetail }) {
  return (
    <details>
      <summary>Scores for each question</summary>
      <ul className="rows evaluation-results">
        {run.results.map((result) => (
          <li key={result.position}>
            <strong>{result.question}</strong>
            <p>{result.answer}</p>
            <p className="muted">
              {result.outcome !== result.expected_outcome &&
                `${words(result.outcome)} instead of ${words(result.expected_outcome).toLowerCase()}. `}
              {METRICS.filter((metric) => metric.key in result.scores)
                .map((metric) => `${metric.name}: ${score(result.scores[metric.key])}`)
                .join(" · ")}
            </p>
          </li>
        ))}
      </ul>
    </details>
  );
}
