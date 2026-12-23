# Database design

One PostgreSQL server, one schema and one login per service. A login can use only its own schema, so a service can't
read another's tables. IDs from another service are stored as plain values without foreign keys.

```mermaid
erDiagram
  documents ||--o{ document_versions : has
  conversations ||--o{ messages : has
  messages ||--o| message_feedback : receives
  users { uuid id PK
    string subject UK
    string display_name
    string email
    json roles
    datetime last_seen_at }
  documents { uuid id PK
    string title
    string category
    string department
    json allowed_roles
    string created_by }
  document_versions { uuid id PK
    uuid document_id FK
    int version_number
    date effective_date
    date review_date
    date expiry_date
    date superseded_on
    string processing_status
    string approval_status
    string storage_ref
    string content_sha256 }
  conversations { uuid id PK
    string user_id
    string title }
  messages { uuid id PK
    uuid conversation_id FK
    string role
    text content
    string outcome
    json citations
    json actions
    json trace }
  message_feedback { uuid id PK
    uuid message_id FK
    string rating }
  approvals { uuid id PK
    string subject_type
    string subject_id
    string status
    string requested_by
    string decided_by }
  claims { uuid id PK
    string number UK
    string status
    string member_reference
    string service_code
    decimal amount
    date date_of_service
    string authorization_number
    string payer_reference
    string conversation_id
    string created_by }
  prior_authorizations { uuid id PK
    string number UK
    string status
    string member_reference
    string service_code
    boolean urgent
    text supporting_information
    string payer_reference
    string conversation_id
    string created_by }
  workflow_events { uuid id PK
    uuid case_id
    string status
    string note
    string actor
    datetime created_at }
  audit_events { uuid event_id PK
    string event_type
    string actor_id
    string correlation_id
    json payload
    int position
    string previous_hash
    string hash }
  knowledge_gaps { uuid id PK
    text question
    string reason
    string status }
  evaluation_runs ||--o{ evaluation_results : has
  evaluation_runs { uuid id PK
    string dataset
    string answered_by
    string judge
    string status
    json averages }
  evaluation_results { uuid id PK
    uuid run_id FK
    text question
    text answer
    json scores }
```

| Schema | Tables now | Planned |
|---|---|---|
| `identity` | `users` | - |
| `documents` | `documents`, `document_versions` | - |
| `chat` | `conversations`, `messages`, `message_feedback` | - |
| `workflow` | `approvals`, `claims`, `prior_authorizations`, `workflow_events` | - |
| `audit` | `audit_events`, `knowledge_gaps`, `evaluation_runs`, `evaluation_results` | - |

`workflow_events.case_id` points to either a claim or a prior authorization, so it has no foreign key. A case moves from
`draft` through `submitting` to `pending`, `needs_information`, `approved` or `denied`. `submitting` is set by a conditional
update, so two clicks can't send a case twice.

`audit_events` is a chain: `hash` covers the event and the `previous_hash`, so a changed or removed event no longer fits.
In PostgreSQL, triggers also refuse updates and deletions. [SECURITY.md](SECURITY.md) explains what this can't show.

Each service has its own Alembic migrations, run by its container before the service starts locally. In Kubernetes they
should run as a job, so that several replicas don't migrate at once.
