# Roadmap and status

Updated 2026-12-23. This is the record of what is done and what is pending.

| Phase | Scope | Status |
|---|---|---|
| 1 | Architecture, contracts, database, events, roadmap | Done, open to your changes |
| 2 | Monorepo, services, Docker Compose, PostgreSQL, Redis, React app | Done |
| 3 | Core services | Done, except evaluation (Phase 7) |
| 4 | RAG | Done with local adapters. Azure adapters written, not run against Azure |
| 5 | Agents | All seven agents and the mock payer done. PubMed tested only against a stand-in |
| 6 | Frontend | Login, assistant with history, documents and approvals done. Five pages pending |
| 7 | Security and observability | Roles, token checks, rate limits, masked logs, correlation IDs and metrics done. The rest pending |
| 8 | Testing and deployment | Unit and end-to-end tests and Docker done. CI/CD, security tests and Azure pending |

## Milestones

| | Milestone | Proof that it is done | Status |
|---|---|---|---|
| M1 | Upload, approve, ask, verify, cite | `tests/e2e/test_application.py` passes on the running application | **Done, with local adapters** |
| M2 | The same on Azure AI services | The same tests pass with the Azure providers | Needs Azure resources |
| M3 | All seven agents and the mock payer | Routing tests for each agent, and a claim and an authorization tracked end to end | **Done, except a run against real PubMed** |
| M4 | All ten pages | Browser tests for each role | Next |
| M5 | Entra ID, Key Vault, Langfuse, OpenTelemetry, Prometheus, Grafana, ELK, RAGAS | One request followed across services, and evaluation scores recorded | Pending |
| M6 | CI/CD and AKS | A merge reaches staging, and production after approval | Pending |

## Next: Phase 6

1. Claims and Prior Authorization pages: list, create, add information, submit, history.
2. Dashboard, Conversation History, Admin Dashboard, and Monitoring & Evaluation Dashboard.
3. Browser tests for each role.

Every phase must keep working both with Docker and without it (`scripts/run_local.py`).

## Needed from the project owner

| What | Why |
|---|---|
| A GitHub repository | To push the code and, later, run CI/CD |
| Which Azure resources exist, by type and region | To test the Azure adapters |

## Known gaps to come back to

- An event is lost if the bus is down at the moment after a database commit. A database outbox would close this.
- The document list is filtered in memory, which is fine for hundreds of documents but not for tens of thousands.
- Conflicts between documents are found only when two statements are worded alike and differ in their numbers.
