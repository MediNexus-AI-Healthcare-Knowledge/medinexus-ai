import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import type { Conversation } from "../api/types";
import { ErrorNotice } from "../components/Notice";
import { dateTime } from "../format";
import { useApi } from "../useApi";

const PAGE = 25;

export function HistoryPage() {
  const [search, setSearch] = useState("");
  const [first, setFirst] = useState(0);
  // One more than is shown, to know whether there is a next page.
  const query = new URLSearchParams({ limit: String(PAGE + 1), offset: String(first), search });
  const { data, error } = useApi<Conversation[]>(`/conversations?${query}`);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSearch(String(new FormData(event.currentTarget).get("search")).trim());
    setFirst(0);
  }

  return (
    <main className="page">
      <div>
        <h1>Conversation history</h1>
        <p className="muted">Only you can see your conversations.</p>
      </div>
      <form className="search" role="search" onSubmit={submit}>
        <label htmlFor="search" className="visually-hidden">
          Words in a question or an answer
        </label>
        <input id="search" name="search" type="search" maxLength={100} placeholder="Words in a question or an answer" />
        <button type="submit">Search</button>
      </form>
      <ErrorNotice error={error} />
      {data === null && !error && <p>Loading…</p>}
      {data?.length === 0 && <p>{search ? `Nothing contains "${search}".` : "You have no conversations yet."}</p>}
      {data && data.length > 0 && (
        <section className="panel">
          <ul className="rows">
            {data.slice(0, PAGE).map((conversation) => (
              <li key={conversation.id}>
                <Link to={`/assistant/${conversation.id}`}>{conversation.title}</Link>
                <span className="muted">{dateTime(conversation.updated_at)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {(first > 0 || (data?.length ?? 0) > PAGE) && (
        <div className="actions">
          <button type="button" className="quiet" disabled={first === 0} onClick={() => setFirst(first - PAGE)}>
            Newer
          </button>
          <button
            type="button"
            className="quiet"
            disabled={(data?.length ?? 0) <= PAGE}
            onClick={() => setFirst(first + PAGE)}
          >
            Older
          </button>
        </div>
      )}
    </main>
  );
}
