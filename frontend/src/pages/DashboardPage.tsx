import { Link } from "react-router-dom";
import type { Approval, CaseStatus, Conversation } from "../api/types";
import { useAuth } from "../auth";
import { AUTHORIZATIONS, CLAIMS, type CaseKind } from "../cases";
import { KnowledgeGaps } from "../components/KnowledgeGaps";
import { ErrorNotice } from "../components/Notice";
import { Tile } from "../components/Tile";
import { dateTime } from "../format";
import { useApi } from "../useApi";

/** Work that is waiting for the signed-in person. What it shows depends on the role. */
export function DashboardPage() {
  const { user, hasRole } = useAuth();
  const manages = hasRole("knowledge_manager", "reviewer_admin");
  const documents = useApi<{ total: number }>("/documents?limit=1");
  const conversations = useApi<Conversation[]>("/conversations?limit=5");
  const approvals = useApi<Approval[]>(manages ? "/approvals?status=pending" : null);

  return (
    <main className="page">
      <div className="page-title">
        <h1>Welcome, {user?.display_name}</h1>
        <Link className="button" to="/assistant">
          Ask a question
        </Link>
      </div>
      <ErrorNotice error={documents.error ?? conversations.error ?? approvals.error} />

      <div className="tiles">
        <Tile label="Documents you can read" value={documents.data?.total ?? "–"} to="/documents" />
        {manages && <Tile label="Versions waiting for review" value={approvals.data?.length ?? "–"} to="/documents" />}
      </div>
      {[CLAIMS, AUTHORIZATIONS].map((kind) => hasRole(...kind.roles) && <CaseTiles key={kind.path} kind={kind} />)}

      <section className="panel" aria-labelledby="recent-title">
        <div className="page-title">
          <h2 id="recent-title">Your recent conversations</h2>
          <Link to="/history">All conversations</Link>
        </div>
        {conversations.data?.length === 0 && <p className="muted">You have none yet.</p>}
        <ul className="rows">
          {conversations.data?.map((conversation) => (
            <li key={conversation.id}>
              <Link to={`/assistant/${conversation.id}`}>{conversation.title}</Link>
              <span className="muted">{dateTime(conversation.updated_at)}</span>
            </li>
          ))}
        </ul>
      </section>
      {manages && <KnowledgeGaps />}
    </main>
  );
}

function CaseTiles({ kind }: { kind: CaseKind }) {
  const { data, error } = useApi<Record<CaseStatus, number>>(`${kind.path}/summary`);
  const shown: [CaseStatus, string][] = [
    ["draft", "Drafts to submit"],
    ["needs_information", "Need information"],
    ["pending", "Waiting for payer"],
  ];
  return (
    <section aria-label={kind.title}>
      <h2>{kind.title}</h2>
      <ErrorNotice error={error} />
      <div className="tiles">
        {shown.map(([status, label]) => (
          <Tile key={status} label={label} value={data?.[status] ?? "–"} to={`${kind.path}?status=${status}`} />
        ))}
      </div>
    </section>
  );
}
