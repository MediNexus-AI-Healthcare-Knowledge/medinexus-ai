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

Create the resources listed in [ARCHITECTURE.md](ARCHITECTURE.md). You can switch one service at a time. Sign in with a
managed identity where possible, and leave the key settings empty. From your own computer, use keys, because the
containers have no identity.

| Resource | Service | Settings |
|---|---|---|
| Azure AI Foundry, GPT deployment | agent-orchestration | `LLM_PROVIDER=azure`, `LLM_BASE_URL=https://<resource>.openai.azure.com/openai/v1/`, `LLM_MODEL=<deployment>`, `LLM_API_KEY` |
| Azure AI Foundry, embedding deployment | knowledge | `EMBEDDING_PROVIDER=azure`, `EMBEDDING_BASE_URL` as above, `EMBEDDING_MODEL=<deployment>`, `EMBEDDING_API_KEY` |
| Azure AI Search | knowledge | `SEARCH_PROVIDER=azure`, `SEARCH_ENDPOINT=https://<name>.search.windows.net`, `SEARCH_API_KEY` |
| Document Intelligence | document | `EXTRACTION_PROVIDER=azure`, `DOCUMENT_INTELLIGENCE_ENDPOINT`, `DOCUMENT_INTELLIGENCE_KEY` |
| Content Safety | agent-orchestration | `CONTENT_SAFETY_PROVIDER=azure`, `CONTENT_SAFETY_ENDPOINT`, `CONTENT_SAFETY_KEY` |
| Storage account | document | `STORAGE_ACCOUNT_URL`, and an empty `STORAGE_CONNECTION_STRING`. Needs an identity |
| Service Bus | all except identity | `EVENT_BUS=servicebus`, `SERVICEBUS_NAMESPACE=<name>.servicebus.windows.net`. Needs an identity |

The knowledge service creates its search index. After changing the search or embedding provider, reprocess every
document, or start with empty data. The storage container, Service Bus topics and subscriptions must exist already.

**None of these has been tested against real Azure resources yet.** Never put a key in `.env.example` or in Git.

## Entra ID

Create an app registration with app roles whose values match the roles in [REQUIREMENTS.md](REQUIREMENTS.md), plus
`service` for the managed identities. The service settings are described in each `.env.example`. The frontend's Entra
sign-in comes in Phase 7, so keep `AUTH_MODE=dev` until then.
