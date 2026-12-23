# Deployment

**Status: planned for Phase 8.** Nothing here is built yet, apart from the Dockerfiles. This records the design.

```mermaid
flowchart LR
  G[GitHub] --> A[GitHub Actions<br/>lint, tests, build] --> R[Azure Container Registry]
  R --> S[AKS staging] -->|tests pass, a person approves| P[AKS production]
```

1. A pull request runs style checks, unit tests and the end-to-end tests on Docker Compose.
2. A merge to `main` builds one image per service, tagged with the commit, and pushes it.
3. The images go to staging. After its tests pass, a person approves the release to production.

GitHub signs in to Azure with OpenID Connect, so no Azure password is stored in GitHub.

## What production needs that local development doesn't

- `ENVIRONMENT=production`. Services then refuse the development sign-in, local event bus, local model and local safety
  rules.
- A managed identity for each service with only the access it needs, and secrets from Key Vault.
- Database migrations as a separate job before each release. The local containers migrate when they start, which is
  unsafe with several copies.
- Azure AI Search. The local index is a file and can't be shared by several copies of the Knowledge service.
- Readiness probes on `/health/ready`, and liveness probes on `/health`. A liveness probe must not use the readiness
  page, or a database outage would restart every service.
