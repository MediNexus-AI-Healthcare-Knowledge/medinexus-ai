import { useState } from "react";
import { type AuditEvent, ROLE_NAMES, type UserProfile } from "../api/types";
import { AuditCheck } from "../components/AuditCheck";
import { KnowledgeGaps } from "../components/KnowledgeGaps";
import { ErrorNotice } from "../components/Notice";
import { dateTime, words } from "../format";
import { useApi } from "../useApi";

const EVENT_TYPES = [
  "document.uploaded",
  "document.processed",
  "approval.requested",
  "approval.decided",
  "chat.completed",
  "knowledge.gap",
];
const LIMIT = 50;

export function AdminPage() {
  const [type, setType] = useState("");
  const [actor, setActor] = useState("");
  const users = useApi<UserProfile[]>("/users");
  const filter = new URLSearchParams({ limit: String(LIMIT) });
  if (type) filter.set("event_type", type);
  if (actor) filter.set("actor_id", actor);
  const events = useApi<AuditEvent[]>(`/audit-events?${filter}`);
  const names = new Map(users.data?.map((user) => [user.subject, user.display_name]));

  return (
    <main className="page">
      <h1>Admin</h1>
      <section className="panel" aria-labelledby="users-title">
        <h2 id="users-title">People who have signed in</h2>
        <p className="muted">Roles come from the sign-in system and can't be changed here.</p>
        <ErrorNotice error={users.error} />
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>Email</th>
                <th>Role</th>
                <th>Last seen</th>
              </tr>
            </thead>
            <tbody>
              {users.data?.map((user) => (
                <tr key={user.subject}>
                  <td>{user.display_name}</td>
                  <td>{user.email ?? "Not given"}</td>
                  <td>{user.roles.map((role) => ROLE_NAMES[role]).join(", ")}</td>
                  <td>{dateTime(user.last_seen_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <KnowledgeGaps />

      <section className="panel" aria-labelledby="audit-title">
        <h2 id="audit-title">Audit trail</h2>
        <AuditCheck />
        <div className="actions">
          <label className="inline">
            Event
            <select value={type} onChange={(event) => setType(event.target.value)}>
              <option value="">All</option>
              {EVENT_TYPES.map((value) => (
                <option key={value} value={value}>
                  {words(value)}
                </option>
              ))}
            </select>
          </label>
          <label className="inline">
            Person
            <select value={actor} onChange={(event) => setActor(event.target.value)}>
              <option value="">Everyone</option>
              {users.data?.map((user) => (
                <option key={user.subject} value={user.subject}>
                  {user.display_name}
                </option>
              ))}
            </select>
          </label>
        </div>
        <ErrorNotice error={events.error} />
        {events.data?.length === 0 && <p className="muted">There are no such events.</p>}
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Time</th>
                <th>Event</th>
                <th>Person</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {events.data?.map((event) => (
                <tr key={event.event_id}>
                  <td>{dateTime(event.occurred_at)}</td>
                  <td>{words(event.event_type)}</td>
                  <td>{event.actor_id ? (names.get(event.actor_id) ?? event.actor_id) : "System"}</td>
                  <td>
                    <details>
                      <summary>Show</summary>
                      <dl className="payload">
                        {Object.entries({ ...event.payload, correlation_id: event.correlation_id }).map(([key, value]) => (
                          <div key={key}>
                            <dt>{words(key)}</dt>
                            <dd>{String(value ?? "None")}</dd>
                          </div>
                        ))}
                      </dl>
                    </details>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {events.data?.length === LIMIT && <p className="muted">Showing the newest {LIMIT}.</p>}
      </section>
    </main>
  );
}
