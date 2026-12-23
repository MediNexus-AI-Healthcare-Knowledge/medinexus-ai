# Roadmap and status

Updated 2026-12-23. This is the record of what is done and what is pending.

| Phase | Scope | Status |
|---|---|---|
| 1 | Architecture, contracts, database, events, roadmap | Done, open to your changes |
| 2 | Monorepo, services, Docker Compose, PostgreSQL, Redis, React app | Done |
| 3 | Core services | Done |
| 4 | RAG | Done with local adapters. Azure adapters written, not run against Azure |
| 5 | Agents | Done, with the mock payer |
| 6 | Frontend | Done |
| 7 | Security and observability | Done with stand-ins for Azure. Entra ID and Key Vault not run against Azure |
| 8 | Testing and deployment | Unit and end-to-end tests and Docker done. CI/CD, security tests and Azure pending |

## Milestones

| | Milestone | Proof that it is done | Status |
|---|---|---|---|
| M1 | Upload, approve, ask, verify, cite | `tests/e2e/test_application.py` passes on the running application | **Done, with local adapters** |
| M2 | The same on Azure AI services | The same tests pass with the Azure providers | Needs Azure resources |
| M3 | All seven agents and the mock payer | Routing tests for each agent, and a claim and an authorization tracked end to end | **Done** |
| M4 | All ten pages | `tests/browser` passes for each role | **Done** |
| M5 | Entra ID, Key Vault, Langfuse, OpenTelemetry, Prometheus, Grafana, ELK, RAGAS | One request followed across services, and evaluation scores recorded | **Done**, except against a real Entra ID tenant, Key Vault and judge model |
| M6 | CI/CD and AKS | A merge reaches staging, and production after approval | Next |

## Next: Phase 8

1. GitHub Actions: style, unit tests, end-to-end tests, evaluation, and scans of dependencies and images.
2. Kubernetes manifests, tested on a local cluster.
3. Azure: infrastructure, a first run of every adapter against real resources, then staging.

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
