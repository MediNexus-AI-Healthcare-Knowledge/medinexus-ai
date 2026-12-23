# Environment setup

Each service reads its own `services/<name>/.env`. `python scripts/init_env.py` creates them from `.env.example`, which
explains every setting. Run it again after an update of the code: it adds new settings and changes nothing else. After a change, run `docker compose up --detach --wait` to apply it.

## Use a language model on your computer with Ollama

This gives real generated answers without Azure. Quality and speed depend on the model and your computer. The adapter is
tested against a stand-in server, not with Ollama itself.

1. Install Ollama and download a chat model and an embedding model:

   ```bash
   ollama pull <chat model>
   ollama pull nomic-embed-text
   ```

   Choose a chat model that supports structured outputs. Without Docker, use `localhost` in place of
   `host.docker.internal` below, and delete `data/local` in step 4.
2. In `services/agent-orchestration-service/.env`:

   ```ini
   LLM_PROVIDER=openai_compatible
   LLM_BASE_URL=http://host.docker.internal:11434/v1
   LLM_MODEL=<chat model>
   ```

3. In `services/knowledge-service/.env`:

   ```ini
   EMBEDDING_PROVIDER=openai_compatible
   EMBEDDING_BASE_URL=http://host.docker.internal:11434/v1
   EMBEDDING_MODEL=nomic-embed-text
   EMBEDDING_DIMENSIONS=768
   ```

4. Start again with an empty index, because vectors from different models can't be mixed. **This deletes the local
   documents and conversations:**

   ```bash
   docker compose down --volumes
   docker compose up --detach --wait
   docker compose run --rm seed
   ```

You can do step 2 alone. Then no data has to be deleted, and search keeps matching on words.

## PubMed and the payer

PubMed needs no account. `PUBMED_API_KEY` in the agent-orchestration service is optional and raises NCBI's request limit.
The computer must be able to reach `eutils.ncbi.nlm.nih.gov`.

`PAYER_URL` and `PAYER_API_KEY` in the workflow service point to the mock payer. No real payer is supported.

## Use Azure

All your Azure values go in one file, `azure.env`, in the project folder. It has an empty place for every value, with a
comment that says where to find it in the portal.

1. If the file isn't there, run `python scripts/check_azure.py`. The first run creates it.
2. Open it, for example with `notepad azure.env`. Fill in the services you have, and save. The others keep their local
   stand-ins.
3. Check the connections:

   ```bash
   python scripts/check_azure.py
   ```

   It makes one small request to each service, and prints `ok`, or what to correct. It never prints a key.
4. Start the application again: `python scripts/run_local.py`, which also does step 3, or with Docker
   `docker compose up --build --detach --wait`.

| Service | What it is used for | What the check does in Azure |
|---|---|---|
| AI models | Written answers, and search by meaning | One short question and one short text. Costs very little |
| AI Search | The search index | Creates the index `medinexus-connection-check` and removes it. The semantic ranker must be on |
| Document Intelligence | Reading scanned PDFs | Reads one sample file of one or two pages |
| Content Safety | Refusing harmful questions and prompt injection | Screens one harmless question |
| Storage account | The uploaded files | Creates the container `documents` and writes `connection-check.txt` |
| Service Bus | Events between the services | Creates the topics and subscriptions that are missing. Standard tier or higher |

When everything is right, the command writes the values to the services' `.env` files, which Docker reads. If you empty a
service's values again, the command switches it back. An Ollama setup isn't touched while the AI values are empty.

A change of storage, search or embedding model starts with empty data without Docker. With Docker, upload the documents
again, or start empty with `docker compose down --volumes`. With and without Docker use different search indexes.

**The AI models work with real Azure. The other services were tested with stand-in servers, Azurite and Microsoft's
Service Bus emulator only.**

PostgreSQL, Redis, Entra ID and Key Vault are not in this file. They aren't needed on your computer, and are set when the
application is deployed. There, services sign in with managed identities instead of keys. See [DEPLOYMENT.md](DEPLOYMENT.md).

`azure.env` and every `.env` are on Git's ignore list. Never put a key in a file that ends in `.example`.

## Entra ID

**Not tested against a real tenant yet.** It needs Docker, because `run_local.py` always uses the demo users.

1. Create an app registration. Add the address of the application, `http://localhost:8080`, as a redirect address of the
   type **Single-page application**.
2. Under **Expose an API**, accept the suggested `api://<client ID>` and add the scope `access_as_user`.
3. In the manifest, set `requestedAccessTokenVersion` to `2`.
4. Under **App roles**, add one role for each value in [REQUIREMENTS.md](REQUIREMENTS.md), for users, and `service`, for
   applications. Assign people to roles under **Enterprise applications**.
5. In every service's `.env`, set `AUTH_MODE=entra`, `AUTH_ISSUER`, `AUTH_AUDIENCE` and `AUTH_JWKS_URL` as its comments
   show, and `SERVICE_TOKEN_AUDIENCE=api://<client ID>`. In the identity service also set `ENTRA_TENANT_ID`,
   `ENTRA_CLIENT_ID` and `ENTRA_API_SCOPE=api://<client ID>/access_as_user`.

The services call each other with a managed identity that has the `service` role. Containers on your own computer have
no such identity, so signing in works there, but asking a question about documents needs the services to run in Azure.

## Key Vault

**Not tested against a real vault yet.** Set `KEY_VAULT_URL=https://<name>.vault.azure.net` in a service's settings. When
it starts, it reads every secret setting that is empty or missing, with a managed identity or your `az login`. The name of
the secret is the service and the setting with dashes: `DATABASE_URL` of the workflow service is
`workflow-service-database-url`. The identity needs the role **Key Vault Secrets User**.

## Langfuse

To run it on your computer, add its file. Traces then never leave the computer:

```bash
docker compose -f docker-compose.yml -f infrastructure/monitoring/langfuse.yml up --build --detach --wait
```

Open <http://localhost:3001> and sign in as `admin@medinexus.example` with `LANGFUSE_ADMIN_PASSWORD` from `.env`. For
another Langfuse server, set `LANGFUSE_BASE_URL`, `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` in the agent-orchestration and
audit-evaluation services instead. Without a language model there are agent traces, but no tokens or costs.

## The judge for RAGAS

In `services/audit-evaluation-service/.env`, set `JUDGE_PROVIDER`, `JUDGE_BASE_URL`, `JUDGE_MODEL` and, for answer relevancy,
`JUDGE_EMBEDDING_MODEL`. The values are like those of the language model above. Use a different and stronger model than the
one that writes the answers, if you can. Then run `python scripts/evaluate.py`.
