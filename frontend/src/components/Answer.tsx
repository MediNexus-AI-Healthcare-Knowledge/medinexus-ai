import { useState } from "react";
import { api } from "../api/client";
import type { Citation, Message } from "../api/types";
import { CaseButton } from "./CaseButton";
import { ErrorNotice, Notice } from "./Notice";

function pages(citation: Citation) {
  const { page_start: start, page_end: end } = citation;
  return start === end ? `page ${start}` : `pages ${start} to ${end}`;
}

export function Answer({ message }: { message: Message }) {
  const [open, setOpen] = useState<number | null>(null);
  const [rating, setRating] = useState<"up" | "down" | null>(null);
  const [error, setError] = useState<unknown>(null);
  const citations = message.citations ?? [];
  const selected = citations.find((c) => c.number === open);

  async function rate(value: "up" | "down") {
    setError(null);
    try {
      await api("PUT", `/messages/${message.id}/feedback`, { rating: value });
      setRating(value);
    } catch (problem) {
      setError(problem);
    }
  }

  function toggle(number: number) {
    setOpen(open === number ? null : number);
  }

  return (
    <article className={`answer ${message.outcome ?? ""}`}>
      {message.notices?.map((notice) => (
        <Notice key={notice} tone="warning">
          {notice}
        </Notice>
      ))}
      <p className="answer-text">
        {message.content.split(/(\[\d+\])/).map((part, index) => {
          const number = Number(/^\[(\d+)\]$/.exec(part)?.[1]);
          if (!citations.some((c) => c.number === number)) return part;
          return (
            <button
              type="button"
              className="cite"
              key={index}
              aria-label={`Show source ${number}`}
              aria-expanded={open === number}
              onClick={() => toggle(number)}
            >
              {number}
            </button>
          );
        })}
      </p>

      {citations.length > 0 && (
        <section aria-label="Sources" className="sources">
          <h3>Sources</h3>
          <ol>
            {citations.map((citation) => (
              <li key={citation.number}>
                <button type="button" className="link" onClick={() => toggle(citation.number)}>
                  {citation.title}
                </button>{" "}
                {citation.source_type === "research" ? (
                  <span className="muted">
                    {citation.publication}{" "}
                    {citation.url?.startsWith("https://") && (
                      <a href={citation.url} target="_blank" rel="noreferrer">
                        Open in PubMed
                      </a>
                    )}
                  </span>
                ) : (
                  <span className="muted">
                    version {citation.version_number}
                    {citation.section && `, ${citation.section}`}, {pages(citation)}
                  </span>
                )}
              </li>
            ))}
          </ol>
          {selected && <blockquote>{selected.excerpt}</blockquote>}
        </section>
      )}

      {message.actions?.map((action) => (
        <CaseButton key={action.case_id} action={action} />
      ))}

      <footer>
        {message.generated_by && <span className="muted">Written by: {message.generated_by}</span>}
        <span className="rating">
          <button type="button" className="quiet" aria-pressed={rating === "up"} onClick={() => rate("up")}>
            Helpful
          </button>
          <button type="button" className="quiet" aria-pressed={rating === "down"} onClick={() => rate("down")}>
            Not helpful
          </button>
        </span>
      </footer>
      <ErrorNotice error={error} />
      {message.trace && message.trace.length > 0 && (
        <details className="trace">
          <summary>How this was answered</summary>
          <ol>
            {message.trace.map((step, index) => (
              <li key={index}>
                <strong>{step.agent}</strong> {step.action} <span className="muted">{step.duration_ms} ms</span>
              </li>
            ))}
          </ol>
        </details>
      )}
    </article>
  );
}
