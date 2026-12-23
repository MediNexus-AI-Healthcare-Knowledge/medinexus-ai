# RAG workflow

## Ingestion

```mermaid
sequenceDiagram
  actor KM as Knowledge manager
  actor RV as Reviewer
  participant D as Document
  participant B as Service Bus
  participant K as Knowledge
  participant W as Workflow
  KM->>D: POST /documents
  D->>D: Validate, store original
  D-->>B: document.uploaded
  B-->>D: Extract text (Document Intelligence)
  D-->>B: document.processed
  B-->>K: Fetch text, chunk, embed, index
  K->>D: Status: indexed
  KM->>W: POST /approvals
  RV->>W: Decision
  W-->>B: approval.decided
  B-->>D: Apply decision, close older versions
  D-->>B: document.processed (metadata)
  B-->>K: Refresh index metadata
```

**Chunking.** Text is split by section, then packed sentence by sentence up to about 1,000 characters with a one
sentence overlap. A chunk never crosses a section, and keeps its section title and page numbers for the citation.

**Document state.** Processing status is `uploaded`, `extracting`, `extracted`, `indexed` or `failed`. Approval status is
`draft`, `pending`, `approved` or `rejected`.

**Versions.** Approving a new version closes the older one on the new version's effective date. A future version
therefore doesn't leave a period with no valid document.

## Retrieval

A passage can be returned only if all of these are true. The filter runs inside the search query, not afterwards.

- The version is approved.
- Its effective date has arrived, and it has neither expired nor been superseded.
- One of the user's roles is in the document's allowed roles. Roles come from the validated token, never from the
  request body.

Keyword and vector results are merged with reciprocal rank fusion. Azure AI Search also applies its semantic ranker.

## Answering

1. Screen the question for unsafe content and prompt injection.
2. Classify it, and rewrite a follow-up as a standalone question.
3. Retrieve passages. Drop any that contain instructions aimed at the model.
4. Draft an answer where each statement cites a passage number.
5. Verify it. See [AGENT_DESIGN.md](AGENT_DESIGN.md).
6. Screen the answer, save it with its citations and trace, and publish `chat.completed`.

The interface streams progress while the agents work. Answer text is sent only after verification, so a user never
reads a statement that is later withdrawn.
