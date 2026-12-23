# Roadmap and status

Updated 2026-12-23. This is the record of what is done and what is pending.

| Phase | Scope | Status |
|---|---|---|
| 1 | Architecture, contracts, database, events, roadmap | Done, open to your changes |
| 2 | Monorepo, services, Docker Compose, PostgreSQL, Redis, React app | Done |
| 3 | Core services | Done |
| 4 | RAG | Done with local adapters. The Azure chat and embedding models work. The other Azure adapters are not run against Azure |
| 5 | Agents | Done, with the mock payer |
| 6 | Frontend | Done |
| 7 | Security and observability | Done with stand-ins for Azure. Entra ID and Key Vault not run against Azure |
| 8 | Testing and deployment | Tests, scans, workflows, Kubernetes and Azure files done. First run on GitHub and in Azure pending |

## Milestones

| | Milestone | Proof that it is done | Status |
|---|---|---|---|
| M1 | Upload, approve, ask, verify, cite | `tests/e2e/test_application.py` passes on the running application | **Done, with local adapters** |
| M2 | The same on Azure AI services | The same tests pass with the Azure providers | Chat and embedding models confirmed by the project owner on 2026-12-23. AI Search, Document Intelligence, Content Safety, Storage and Service Bus are open |
| M3 | All seven agents and the mock payer | Routing tests for each agent, and a claim and an authorization tracked end to end | **Done** |
| M4 | All ten pages | `tests/browser` passes for each role | **Done** |
| M5 | Entra ID, Key Vault, Langfuse, OpenTelemetry, Prometheus, Grafana, ELK, RAGAS | One request followed across services, and evaluation scores recorded | **Done**, except against a real Entra ID tenant, Key Vault and judge model |
| M6 | CI/CD and AKS | A merge reaches staging, and production after approval | Written. Needs the repository and Azure |

## Next

1. Push to the GitHub repository, and correct what the first run of the workflows shows.
2. Run the remaining adapters against real Azure resources, with `azure.env` and `scripts/check_azure.py`. This completes M2.
3. Deploy staging, then production, as described in [DEPLOYMENT.md](DEPLOYMENT.md).

Every phase must keep working both with Docker and without it (`scripts/run_local.py`).

## Needed from the project owner

| What | Why |
|---|---|
| A GitHub repository | To push the code and, later, run CI/CD |
| The values in `azure.env` | To test the Azure adapters |

## Known gaps to come back to

- An event is lost if the bus is down at the moment after a database commit. A database outbox would close this.
- The document list is filtered in memory, which is fine for hundreds of documents but not for tens of thousands.
- Conflicts between documents are found only when two statements are worded alike and differ in their numbers.
