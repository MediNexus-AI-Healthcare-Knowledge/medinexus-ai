# Architecture

This document records how the approved solution architecture diagram is implemented. [ROADMAP.md](ROADMAP.md) says
what is built so far.

## System view

```mermaid
flowchart LR
  U[Users: 6 roles] -->|HTTPS| FE[Frontend<br/>React + TypeScript]
  FE <-->|sign-in, JWT| ENTRA[Microsoft Entra ID]
  FE -->|HTTPS + JWT, SSE| GW[API Gateway<br/>Azure API Management]
  GW --> ID[Identity]
  GW --> ORCH[Agent Orchestration<br/>7 LangGraph agents]
  GW --> KN[Knowledge]
  GW --> DOC[Document]
  GW --> WF[Workflow]
  GW --> AUD[Audit & Evaluation]

  ORCH -->|REST /search| KN
  ORCH -->|REST /documents| DOC
  ORCH -->|REST /claims, /authorizations| WF
  KN -->|REST content and status| DOC

  ORCH --> FOUNDRY[Azure AI Foundry]
  KN --> FOUNDRY
  ORCH --> SAFETY[Azure AI Content Safety]
  ORCH --> PUBMED[PubMed]
  KN --> SEARCH[Azure AI Search]
  DOC --> DI[Azure Document Intelligence]
  DOC --> BLOB[Azure Blob Storage]
  WF --> PAYER[Mock Payer API]

  ID & ORCH & DOC & WF & AUD --> PG[(PostgreSQL)]
  ORCH --> REDIS[(Redis)]

  DOC <-.-> BUS{{Azure Service Bus}}
  ORCH <-.-> BUS
  WF -.-> BUS
  BUS -.-> KN
  BUS -.-> AUD
```

Solid lines are synchronous calls. Dotted lines are Service Bus events.

## Analysis of the diagram

- **All seven agents share one service.** They exchange data through LangGraph state, not through network calls.
- **PostgreSQL is one server with five schemas.** Identity, Document, Agent Orchestration, Workflow and Audit each own
  one. Knowledge has no PostgreSQL connection because its data lives in Azure AI Search.
- **Redis belongs to Agent Orchestration**, for chat memory and caching.
- **Event direction is fixed.** Workflow only produces. Knowledge and Audit only consume. Document and Agent
  Orchestration do both.
- **The API gateway is Azure API Management**, not a seventh microservice. Nginx stands in for it locally.

## Two points the diagram leaves open

The diagram and the written instructions differ slightly on document processing. These are the choices made.

1. **When `document.processed` is published.** The instructions list indexing before the event. The diagram shows
   Knowledge as a consumer only, so it has to be told that text is ready. `document.processed` is therefore published
   when extraction finishes, and Knowledge indexes in response. The document's own status becomes `indexed` only after
   Knowledge confirms.
2. **A REST call from Knowledge to Document.** The diagram has no arrow for it. Knowledge needs the extracted text, and
   it can't read another service's storage, so it calls Document's API. The alternative was to put the full text in the
   event, which can exceed the Service Bus message size limit. **Approved by the project owner on 2026-12-23.**

3. **Prometheus reads metrics from the services themselves.** The diagram draws them through OpenTelemetry. Reading each
   service's `/metrics` directly lets Prometheus also see when a service is down, and needs no second copy of the
   metrics. Traces do go through the OpenTelemetry collector. **Decided on 2026-12-23**, after the project owner left the choice open.

None of them adds a service or a database connection.

## Observability

```mermaid
flowchart LR
  S[Six services] -->|/metrics| PROM[Prometheus] --> GRAF[Grafana]
  S -->|traces| COL[OpenTelemetry collector] --> ES[Elasticsearch]
  S -->|logs| LOG[Logstash] --> ES
  ES --> KIB[Kibana]
  ES --> GRAF
  ORCH[Agent Orchestration] -->|agent and model traces| LF[Langfuse]
  AUD[Audit & Evaluation] -->|scores| LF
  AUD -->|runs| RAGAS[RAGAS, a library in the service]
```

- One trace follows a request through every service, including those reached by an event. Each log line has the
  `trace_id` and the `correlation_id`, so either one finds everything about a request.
- Langfuse receives only the agents' part: each agent, each model call with its token count, the prompt version and
  the outcome. Langfuse works out the cost from the model's name.
- Questions and answers aren't sent unless `LANGFUSE_CAPTURE_CONTENT=true`, and then with common identifiers masked.
- `scripts/evaluate.py` asks the questions through the gateway and hands the answers to Audit & Evaluation, so that
  service doesn't need to call another one.
- All of it is optional. The application runs the same without it.

## Pages

| Page | Address | Who | Services it uses |
|---|---|---|---|
| Login | any, before sign-in | Everyone | Identity |
| Dashboard | `/dashboard` | Everyone, content by role | Document, Agent Orchestration, Workflow, Audit |
| AI Assistant | `/assistant` | Everyone | Agent Orchestration, Workflow |
| Conversation History | `/history` | Everyone, own conversations | Agent Orchestration |
| Document Upload and Document Management | `/documents` | Everyone reads. Knowledge manager and reviewer upload | Document, Workflow |
| Claims Workflow | `/claims` | Claims staff, reviewer | Workflow |
| Prior Authorization Workflow | `/authorizations` | Authorization coordinator, reviewer | Workflow |
| Admin Dashboard | `/admin` | Reviewer | Identity, Audit |
| Monitoring & Evaluation Dashboard | `/monitoring` | Reviewer | Audit, Agent Orchestration, readiness of all |

Document Upload is a form on the Documents page, so those two pages share an address. The gateway passes
`/api/v1/health/<service>` to each service's readiness check, so no service has to call the others for it.

## Azure services and local adapters

Each external dependency sits behind an interface and is chosen by an environment variable. The local adapter is for
development only.

| Need | Azure adapter | Local adapter | What the local one can't do |
|---|---|---|---|
| Sign-in | Entra ID tokens | Identity Service issues RS256 tokens for demo users | Real accounts, MFA |
| LLM | Azure AI Foundry, v1 API | `extractive`: quotes the best passages | Write or reason. It is not an LLM |
| LLM, alternative | - | `openai_compatible`, for example Ollama | Depends on the model you run |
| Embeddings | Azure AI Foundry | `hashing`: word and character features | Understand synonyms |
| Search | Azure AI Search | SQLite FTS5 plus cosine similarity | Semantic reranking, scale |
| Extraction | Document Intelligence | pypdf | OCR. Scanned files fail with a clear message |
| Content safety | Azure AI Content Safety, Prompt Shields | Pattern rules | Detect rephrased attacks |
| Files | Blob Storage | Azurite, or a folder | - |
| Events | Service Bus | Redis Streams | - |
| Gateway | API Management, then Nginx in the cluster | Nginx | Token checks at the edge, HTTPS |

Services refuse to start with development sign-in when `ENVIRONMENT` is `staging` or `production`.

## Redis design

| Key | Contents | Expiry |
|---|---|---|
| `mnx:chat:{conversation_id}` | Last 10 messages, used as conversation memory | 24 hours |
| `mnx:rate:{service}:{user}:{minute}` | Request counter for rate limiting | 2 minutes |
| `mnx:events:{event_type}` | Local event stream (Service Bus replaces it in Azure) | Last 10,000 events |
| `mnx:events:dead-letter` | Events that failed five times | Last 10,000 events |

PostgreSQL is the source of truth for conversations. A Redis miss is refilled from it. Retrieval results are not
cached, because a cached result could outlive a change to a document's permissions or approval.

## Required Azure resources

| Resource | Purpose | Used by |
|---|---|---|
| Entra ID app registration, with app roles | Sign-in and roles | Frontend, all services |
| Azure AI Foundry, one GPT and one embedding deployment | Answers, embeddings | Orchestration, Knowledge |
| Azure AI Search, Basic tier or higher for semantic ranking | Index | Knowledge |
| Azure Document Intelligence | OCR and extraction | Document |
| Azure AI Content Safety | Input and output screening | Orchestration |
| Storage account | Original and extracted files | Document |
| Service Bus, Standard tier or higher for topics | Events | All except Identity |
| Azure Database for PostgreSQL Flexible Server | Service schemas | Five services |
| Azure managed Redis | Memory, rate limits | Orchestration |
| Key Vault and managed identities | Secrets, keyless access | All |
| Container Registry, AKS, API Management | Hosting | Deployment |

`text-embedding-3-large` suits the embedding deployment. Choose a GPT model that is available in your region and check
its retirement date, since several GPT-5 versions retire during 2027.
