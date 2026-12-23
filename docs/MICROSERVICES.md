# Microservices

| Service | Local port | Owns | Publishes | Consumes |
|---|---|---|---|---|
| Identity | 8001 | `identity` schema | - | - |
| Agent Orchestration | 8002 | `chat` schema, Redis keys | `chat.completed`, `knowledge.gap` | `approval.decided` |
| Knowledge | 8003 | Search index | - | `document.processed` |
| Document | 8004 | `documents` schema, files | `document.uploaded`, `document.processed` | `document.uploaded`, `approval.requested`, `approval.decided` |
| Workflow | 8005 | `workflow` schema | `approval.requested`, `approval.decided` | - |
| Audit & Evaluation | 8006 | `audit` schema | - | All six events |

**The mock payer** (port 8010) stands in for the external payer in the diagram. It is a separate process started from the
Workflow Service's image, not a seventh service. Production doesn't have it. It has no database, its rules are invented, and it refuses to start in
production.

**Identity** decides who the user is. **The Authorization Agent** handles insurance prior authorization. They are
unrelated.

## Layout of each service

```text
services/<name>/
  app/            application code: main, config, models, schemas, routes
  migrations/     Alembic migrations for its own schema (not Knowledge)
  tests/          unit tests
  Dockerfile
  requirements.in direct dependencies, pinned
  requirements.txt full lock file
  .env.example
```

`shared/` holds code every service needs: token checks, event contracts, logging and the application factory. It holds
no business logic and no database access.

## Events

Each event has an envelope: `event_id`, `event_type`, `occurred_at`, `producer`, `correlation_id`, `actor_id`, `payload`.

| Event | Payload | Effect |
|---|---|---|
| `document.uploaded` | `document_id`, `version_id` | Document extracts the text |
| `document.processed` | `document_id`, `version_id`, `reason` (`content` or `metadata`) | Knowledge indexes, or refreshes metadata |
| `approval.requested` | `approval_id`, `subject_type`, `subject_id` | Document marks the version as pending |
| `approval.decided` | the above, `decision`, `decided_by` | Document applies a version's decision. For a claim or prior authorization, Agent Orchestration adds the payer's decision to the conversation that started it |
| `chat.completed` | `conversation_id`, `message_id`, `intent`, `outcome`, `citation_count`, `latency_ms` | Audit records it |
| `knowledge.gap` | `message_id`, `question` (identifiers masked), `reason` | Audit opens a knowledge gap |

- In Azure, each event type is a topic and each consumer has a subscription named after its service.
- Delivery is at least once, so handlers are idempotent. Knowledge always fetches the current state from Document, so
  a repeated or late event can't restore old metadata.
- `subject_type` is `document_version`, `claim` or `prior_authorization`. Each consumer ignores the types it doesn't own.
- A failed event is retried, and moves to the dead-letter queue after five attempts.
- `trace_context` in the envelope lets the consumer continue the trace of the request that caused the event.
- An event published after its database commit can be lost if the bus is down at that moment. The affected document
  stays visible in its last status and can be reprocessed.
