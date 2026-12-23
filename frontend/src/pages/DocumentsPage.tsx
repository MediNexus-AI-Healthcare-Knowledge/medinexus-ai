import { useCallback, useEffect, useState } from "react";
import { api, download } from "../api/client";
import { type Approval, CATEGORY_NAMES, type DocumentVersion, type MediDocument, ROLE_NAMES } from "../api/types";
import { useAuth } from "../auth";
import { ErrorNotice } from "../components/Notice";
import { UploadForm } from "../components/UploadForm";

const PROCESSING = {
  uploaded: "Waiting",
  extracting: "Reading text",
  extracted: "Indexing",
  indexed: "Indexed",
  failed: "Failed",
};

function versionState(version: DocumentVersion): { label: string; tone: string } {
  if (version.is_current) return { label: "In use", tone: "good" };
  if (version.approval_status === "approved") {
    const today = new Date().toISOString().slice(0, 10);
    if (version.effective_date > today) return { label: `Starts ${version.effective_date}`, tone: "neutral" };
    return { label: version.superseded_on && version.superseded_on <= today ? "Superseded" : "Expired", tone: "neutral" };
  }
  if (version.approval_status === "pending") return { label: "Waiting for review", tone: "wait" };
  if (version.approval_status === "rejected") return { label: "Rejected", tone: "bad" };
  return { label: "Draft", tone: "neutral" };
}

export function DocumentsPage() {
  const { user, hasRole } = useAuth();
  const manages = hasRole("knowledge_manager", "reviewer_admin");
  const reviews = hasRole("reviewer_admin");
  const [documents, setDocuments] = useState<MediDocument[] | null>(null);
  const [total, setTotal] = useState(0);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [uploading, setUploading] = useState<MediDocument | "new" | null>(null);
  const [error, setError] = useState<unknown>(null);

  const load = useCallback(async () => {
    try {
      const page = await api<{ items: MediDocument[]; total: number }>("GET", "/documents?limit=100");
      setDocuments(page.items);
      setTotal(page.total);
      if (manages) setApprovals(await api<Approval[]>("GET", "/approvals?status=pending"));
    } catch (problem) {
      setError(problem);
    }
  }, [manages]);

  useEffect(() => {
    void load();
  }, [load]);

  // Processing and approval finish in the background, so look again while either is under way.
  const unsettled = (documents ?? [])
    .flatMap((d) => d.versions)
    .some(
      (v) =>
        ["uploaded", "extracting", "extracted"].includes(v.processing_status) ||
        (v.approval_status === "pending") !== approvals.some((a) => a.subject_id === v.id),
    );
  useEffect(() => {
    if (!manages || !unsettled) return;
    const timer = setInterval(load, 2000);
    return () => clearInterval(timer);
  }, [manages, unsettled, load]);

  async function act(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
      await load();
    } catch (problem) {
      setError(problem);
    }
  }

  function requestApproval(document: MediDocument, version: DocumentVersion) {
    const title = `${document.title}, version ${version.version_number}`;
    return act(() =>
      api("POST", "/approvals", { subject_type: "document_version", subject_id: version.id, title }),
    );
  }

  const decide = (approval: Approval, decision: "approved" | "rejected") =>
    act(() => api("POST", `/approvals/${approval.id}/decision`, { decision }));

  return (
    <main className="page">
      <div className="page-title">
        <h1>Documents</h1>
        {manages && uploading === null && (
          <button type="button" onClick={() => setUploading("new")}>
            Upload a document
          </button>
        )}
      </div>
      <ErrorNotice error={error} />

      {uploading && (
        <UploadForm
          key={uploading === "new" ? "new" : uploading.id}
          document={uploading === "new" ? undefined : uploading}
          onCancel={() => setUploading(null)}
          onDone={() => {
            setUploading(null);
            void load();
          }}
        />
      )}

      {reviews && approvals.length > 0 && (
        <section className="panel" aria-labelledby="review-title">
          <h2 id="review-title">Waiting for your review</h2>
          <ul className="reviews">
            {approvals.map((approval) => (
              <li key={approval.id}>
                <span>
                  {approval.title}
                  <small className="muted"> requested by {approval.requested_by_name}</small>
                </span>
                {approval.requested_by === user?.subject ? (
                  <span className="muted">Someone else must review your request</span>
                ) : (
                  <span className="actions">
                    <button type="button" onClick={() => decide(approval, "approved")}>
                      Approve
                    </button>
                    <button type="button" className="quiet" onClick={() => decide(approval, "rejected")}>
                      Reject
                    </button>
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {documents === null && !error && <p>Loading…</p>}
      {documents?.length === 0 && <p>There are no documents that you can read yet.</p>}
      {documents && total > documents.length && (
        <p className="muted">
          Showing the newest {documents.length} of {total} documents.
        </p>
      )}
      {documents?.map((document) => (
        <section className="panel document" key={document.id}>
          <div className="page-title">
            <div>
              <h2>{document.title}</h2>
              <p className="muted">
                {CATEGORY_NAMES[document.category]}, {document.department}
                {manages &&
                  document.allowed_roles.length < Object.keys(ROLE_NAMES).length &&
                  `. Only for: ${document.allowed_roles.map((role) => ROLE_NAMES[role]).join(", ")}`}
              </p>
            </div>
            {manages && (
              <button type="button" className="quiet" onClick={() => setUploading(document)}>
                Add version
              </button>
            )}
          </div>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Version</th>
                  <th>Status</th>
                  {manages && <th>Processing</th>}
                  <th>Effective</th>
                  <th>Review by</th>
                  <th>
                    <span className="visually-hidden">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {document.versions.toReversed().map((version) => {
                  const state = versionState(version);
                  const requestable =
                    version.processing_status === "indexed" &&
                    ["draft", "rejected"].includes(version.approval_status) &&
                    !approvals.some((a) => a.subject_id === version.id);
                  const file = `/documents/${document.id}/versions/${version.id}/file`;
                  return (
                    <tr key={version.id}>
                      <td>{version.version_number}</td>
                      <td>
                        <span className={`badge ${state.tone}`}>{state.label}</span>
                        {version.approval_note && <small className="block">{version.approval_note}</small>}
                      </td>
                      {manages && (
                        <td>
                          {PROCESSING[version.processing_status]}
                          {version.processing_status === "indexed" &&
                            version.chunk_count !== null &&
                            `, ${version.chunk_count} ${version.chunk_count === 1 ? "passage" : "passages"}`}
                          {version.processing_error && <small className="block">{version.processing_error}</small>}
                        </td>
                      )}
                      <td>{version.effective_date}</td>
                      <td>{version.review_date ?? "Not set"}</td>
                      <td>
                        <div className="actions">
                        {manages && requestable && (
                          <button type="button" onClick={() => requestApproval(document, version)}>
                            Request approval
                          </button>
                        )}
                        <button
                          type="button"
                          className="quiet"
                          onClick={() => act(() => download(file, version.file_name))}
                        >
                          Download
                        </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      ))}
    </main>
  );
}
