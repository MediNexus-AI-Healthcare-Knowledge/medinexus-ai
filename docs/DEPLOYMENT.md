# Deployment

**Status.** The Kubernetes files run on a local cluster and pass the end-to-end, browser and security tests there. The
Azure infrastructure compiles, and the settings of staging and production are accepted by every service. **Nothing has
been created in Azure, and the workflows have not run on GitHub yet.** Expect corrections on the first run.

```mermaid
flowchart LR
  PR[Pull request] --> C[Checks and security scans]
  M[Merge to main] --> C2[The same checks] --> S[Build images<br/>and deploy to staging] -->|a person approves| P[Production<br/>same images]
```

## In Azure

```mermaid
flowchart LR
  U[Browser] -->|HTTPS| APIM[API Management<br/>token check, request limit]
  subgraph network[Private network]
    APIM --> GW[Gateway] --> FE[Frontend]
    GW --> SVC[Six services]
    SVC --> PG[(PostgreSQL)]
  end
  SVC -->|managed identity| AZ[AI Foundry, Search, Document Intelligence,<br/>Content Safety, Storage, Service Bus, Key Vault]
  SVC --> R[(Redis)]
```

- **The gateway** is the same nginx configuration as on your computer. API Management is the only public address, and the
  gateway sends each request to the right service behind it.
- **Each service has its own identity** with only the rights it needs, and can read only its own secrets.
- **Migrations** run in each pod before the service starts. A database lock lets only one of several copies do the work.
  A migration must also work with the previous version of the code, because both run for a moment.
- **Containers** run without root rights and can't change their own files. Network rules allow only the calls in the
  [architecture diagram](ARCHITECTURE.md).
- **Going back:** a failed deployment returns to the previous version by itself. Database changes stay.

## Files

| Path | Contents |
|---|---|
| `infrastructure/kubernetes/base` | What every environment shares |
| `infrastructure/kubernetes/local`, `staging`, `production` | The differences. `azure` is shared by the last two |
| `infrastructure/gateway` | The gateway settings, for Docker Compose and Kubernetes |
| `infrastructure/azure/main.bicep` | All Azure resources of one environment |
| `infrastructure/azure/setup.sh` | Passwords, database logins and rights, once for each environment |
| `scripts/render_kubernetes.py` | Fills in the addresses of the Azure resources |
| `scripts/smoke.py` | Checks a deployed environment from outside |
| `.github/workflows` | `checks`, `security`, `release` and `deploy` |

## Try the Kubernetes files on your computer

Needs Docker, [kind](https://kind.sigs.k8s.io) and kubectl. Stop Docker Compose first, because both use port 8080.

```bash
python scripts/init_env.py
python scripts/local_cluster.py
python scripts/seed.py
```

`kind delete cluster --name medinexus` removes it with its data.

## First deployment

**This creates resources that cost money from the first hour.** The largest are API Management, AKS, AI Search and, in
production, the highly available PostgreSQL. Look at the
[price calculator](https://azure.microsoft.com/pricing/calculator/) before you start. To use resources that you have
already, the Bicep files must first be changed to refer to them.

1. Create the app registration as described in [ENVIRONMENT_SETUP.md](ENVIRONMENT_SETUP.md).
2. Choose a GPT model and version that your region offers.
3. Deploy, in Git Bash, for `staging` and later for `production`:

   ```bash
   export ENTRA_CLIENT_ID=... ADMINISTRATOR_OBJECT_ID=... CONTACT_EMAIL=... CHAT_MODEL=... CHAT_MODEL_VERSION=...
   export GITHUB_REPOSITORY=owner/name
   export POSTGRES_ADMIN_PASSWORD="$(openssl rand -hex 24)"   # Keep it in your password manager.
   az group create -n medinexus-staging -l <region>
   az deployment group what-if -g medinexus-staging -n main -p infrastructure/azure/staging.bicepparam
   az deployment group create -g medinexus-staging -n main -p infrastructure/azure/staging.bicepparam
   infrastructure/azure/setup.sh medinexus-staging
   ```

   `ADMINISTRATOR_OBJECT_ID` is an Entra ID group. For a single user, add `-p administratorType=User`.
4. Add the `applicationUrl` that the deployment returns to the app registration, as a redirect address for a single-page
   application.

## Connect GitHub

GitHub signs in to Azure with OpenID Connect, so no password is stored in GitHub. These settings are not secrets.

1. Create two environments, `staging` and `production`. Add yourself as a required reviewer to `production`. Required
   reviewers need a public repository or a paid plan.
2. In each environment, set the variables `AZURE_CLIENT_ID` (output `githubClientId`), `AZURE_TENANT_ID`,
   `AZURE_SUBSCRIPTION_ID` and `AZURE_RESOURCE_GROUP`. In `production` also set `STAGING_REGISTRY` (output `registry` of
   staging).
3. Let production copy the images from staging: give the identity `mnx-production-github` the role **AcrPull** on
   staging's registry.
4. Set the repository variable `DEPLOY` to `true`. Before that, a merge runs the checks and deploys nothing.

## Not finished

- **Load a document in staging.** The sample script uses the demo users, so documents are uploaded in the application.
- **Real payer.** Production has none, and submitting a case there says that the payer can't be reached.
- **HTTPS inside the network.** API Management uses HTTPS towards the user, and plain HTTP to the gateway.
- **Private addresses for the Azure services.** Except for PostgreSQL, they have public addresses that accept only the
  services' identities. Private endpoints would close them.
- **Monitoring in the cluster.** The pods are marked for Prometheus, and its rules and dashboard are in
  `infrastructure/monitoring`, but Prometheus, Grafana, ELK and Langfuse are not installed in AKS by these files. Container
  logs go to Azure Monitor.
