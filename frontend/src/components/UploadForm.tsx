import { type FormEvent, useState } from "react";
import { api } from "../api/client";
import { CATEGORY_NAMES, type MediDocument, ROLE_NAMES } from "../api/types";
import { ErrorNotice } from "./Notice";

interface Props {
  /** Set to add a version to this document. Leave out to create a document. */
  document?: MediDocument;
  onDone: () => void;
  onCancel: () => void;
}

export function UploadForm({ document, onDone, onCancel }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    for (const name of ["review_date", "expiry_date"]) {
      if (!form.get(name)) form.delete(name);
    }
    setBusy(true);
    setError(null);
    try {
      await api("POST", document ? `/documents/${document.id}/versions` : "/documents", form);
      onDone();
    } catch (problem) {
      setError(problem);
      setBusy(false);
    }
  }

  return (
    <form className="panel upload" onSubmit={submit}>
      <h2>{document ? `New version of ${document.title}` : "Upload a document"}</h2>
      <label>
        File <span className="muted">PDF, .txt or .md, up to 20 MB</span>
        <input type="file" name="file" accept=".pdf,.txt,.md" required />
      </label>
      {!document && (
        <>
          <label>
            Title
            <input name="title" minLength={3} maxLength={300} required />
          </label>
          <div className="columns">
            <label>
              Category
              <select name="category" required>
                {Object.entries(CATEGORY_NAMES).map(([value, name]) => (
                  <option key={value} value={value}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Department
              <input name="department" minLength={2} maxLength={100} required />
            </label>
          </div>
          <fieldset>
            <legend>Who can read it</legend>
            {Object.entries(ROLE_NAMES).map(([value, name]) => (
              <label key={value} className="check">
                <input type="checkbox" name="allowed_roles" value={value} defaultChecked />
                {name}
              </label>
            ))}
          </fieldset>
        </>
      )}
      <div className="columns">
        <label>
          Effective date
          <input type="date" name="effective_date" required />
        </label>
        <label>
          Review date <span className="muted">optional</span>
          <input type="date" name="review_date" />
        </label>
        <label>
          Expiry date <span className="muted">optional</span>
          <input type="date" name="expiry_date" />
        </label>
      </div>
      <ErrorNotice error={error} />
      <div className="actions">
        <button type="submit" disabled={busy}>
          {busy ? "Uploading…" : "Upload"}
        </button>
        <button type="button" className="quiet" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
