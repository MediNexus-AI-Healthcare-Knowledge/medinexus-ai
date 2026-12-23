# Security

## In place

| Area | Protection |
|---|---|
| Sign-in | Every service checks the token's signature, issuer, audience and expiry itself. Only RS256 is accepted |
| Roles | Each endpoint lists its roles. A user without a MediNexus role gets nothing |
| Document access | Role, approval and date filters run inside the search query. The user's own token is used for the search |
| Hidden documents | A document the user can't see returns the same "not found" as one that doesn't exist |
| Approval | A second person must approve. Neither the requester nor the uploader can approve a version |
| Uploads | Type is checked from the content, size is limited, names are cleaned, downloads are sent as attachments |
| Prompt injection | Questions and retrieved passages are screened, and prompts treat both as data |
| Answers | Unverified answers are withheld. See [AGENT_DESIGN.md](AGENT_DESIGN.md) |
| Patient decisions | Requests to diagnose, prescribe or dose for a patient are refused before any model is called |
| Payer submissions | Only a signed-in person with the right role can submit a case. Agents can create drafts and nothing more |
| Member references | Only synthetic ones, `TEST-` and digits, are accepted |
| PubMed | Receives topic words only. Numbers and identifiers are removed first. Names are removed only after words such as "patient" or "Dr" |
| Conversations | Private to the user who started them |
| Service calls | Internal endpoints need a service token and are closed at the gateway |
| Databases | One login per service, limited to its own schema |
| Secrets | Settings files are ignored by Git. Local passwords are random |
| Logs | Emails, phone numbers, record numbers and tokens are masked. Request bodies aren't logged, and database errors leave out the values |
| Audit trail | The database refuses changes, and each event holds the fingerprint of the one before it. The Admin page checks the chain |
| Traces | Hold no question, answer, address query or error text. Langfuse gets questions only if you turn that on, with identifiers masked |
| Browser | The content security policy allows only the application itself and Microsoft's sign-in |
| Oversight | Administrators see counts of answers and ratings, never another person's conversation. A knowledge gap shows the question with identifiers masked |
| Errors | Internal details stay in the log. The user gets a reference to quote |
| Limits | Per address at the gateway, and per user for chat |
| Containers | Services run as a user without root rights. In Kubernetes they also can't change their own files, and network rules allow only the calls that the architecture needs |
| Azure access | One identity for each service. Each one reads only its own secrets, topics and files |
| Scans | GitHub Actions looks for secrets in the history, and for known vulnerabilities in packages, images and Kubernetes files |

## Development mode

Development sign-in has no passwords. The gateway and services therefore listen on `127.0.0.1` only, and a service won't
start in this mode when `ENVIRONMENT` is `staging` or `production`.

## Not in place yet

| Gap | Planned |
|---|---|
| Entra ID and Key Vault against real resources. Both are built and tested with stand-ins only | When Azure access is available |
| Sign-in for Grafana, Prometheus and Kibana. Locally they have none and listen on this computer only | When monitoring is installed in AKS |
| HTTPS. Local traffic is plain HTTP. In Azure, API Management uses HTTPS towards the user, but not to the gateway inside the network | After the first deployment |
| Malware scanning of uploads, with Microsoft Defender for Storage | After the first deployment |
| Private endpoints for the Azure services other than PostgreSQL | After the first deployment |

## Known limits

- **Service readiness is public at the gateway.** `/api/v1/health/<service>` shows, without sign-in, whether each service
  and its dependencies are reachable. In Azure, API Management asks for a token first.
- **The audit chain shows changes, it doesn't prevent them all.** Someone with full rights on the database can turn the
  triggers off. A changed event, or one removed from the middle, is then found by the check. Two things are not: removing
  the newest events, and rebuilding the whole chain. Every fingerprint is therefore also written to the log, so compare
  the last one with the log. Keep the logs where database administrators can't change them.
- **Masking is best effort.** It finds common patterns only. It doesn't make text anonymous, and questions are stored as
  typed in the chat database. The interface asks users not to enter patient details.
- **The local safety rules are simple.** They catch known phrases. Azure AI Content Safety is required when deployed.
- **The patient decision check uses patterns.** With a language model, the Orchestrator agent also classifies the
  request, which catches more wordings.
