# Local development

Start the application as described in the [README](../README.md).

| Address | What it is |
|---|---|
| <http://localhost:8080> | The application, through the gateway |
| `http://localhost:8010/docs` | The mock payer. Without Docker only, because Docker doesn't publish this port |
| `http://localhost:8001` to `8006`, path `/docs` | Each service's API, in the order of the table in [MICROSERVICES.md](MICROSERVICES.md) |

## Monitoring

Optional, and needs Docker and about 4 GB of memory:

```bash
docker compose -f docker-compose.yml -f infrastructure/monitoring/docker-compose.yml up --build --detach --wait
```

| Address | What it is |
|---|---|
| <http://localhost:3000> | Grafana: health, speed, errors, resources and recent logs |
| <http://localhost:9090/alerts> | Prometheus and its five alerts |
| <http://localhost:5601> | Kibana. In Discover, choose "MediNexus logs" or "MediNexus traces" and search for a `trace_id` or `correlation_id` |

Langfuse has its own file, described in [ENVIRONMENT_SETUP.md](ENVIRONMENT_SETUP.md). To run both, give all three files with
`-f`. Use the same files for `down`. Alerts are shown but not sent to anyone.

## Set up Python and Node

Needed for tests and editor support, not for running the application.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows. On macOS or Linux: source .venv/bin/activate
pip install -r requirements-dev.txt

cd frontend
npm install
```

Use Python 3.12 or newer, and Node 22.12 or newer.

## Common tasks

| Task | Command |
|---|---|
| Rebuild one service after a change | `docker compose up --build --detach --wait knowledge-service` |
| Follow one service's log | `docker compose logs --follow agent-orchestration-service` |
| Frontend with instant reload, on port 5173 | `cd frontend` then `npm run dev` |
| Try the Kubernetes files | `python scripts/local_cluster.py`, see [DEPLOYMENT.md](DEPLOYMENT.md) |
| Check style | `ruff check .` and `ruff format .` |
| Update the API documentation | `python scripts/make_api_docs.py` |
| Change a dependency | Edit `requirements.in`, then run `scripts/lock.sh` in Git Bash. Needs uv |

**Database change.** Edit the service's `app/models.py`. With the application running, set `DATABASE_URL` to that
database and run `alembic revision --autogenerate -m "what changed"` in the service's folder. The local PostgreSQL port
isn't published, so add `ports: ["127.0.0.1:5432:5432"]` to it while you do this. Review the new file before using it.

## Running without Docker

`python scripts/run_local.py` keeps its data and one log per service in `data/local/`. Delete that folder to start again.
This mode creates tables directly and doesn't run migrations, so after a change to a database model, or of an Azure service that holds data, it renames the folder
and starts empty. It rebuilds the frontend when its source files changed. Events that are still waiting are lost when it stops. If a document stays unfinished, use the reprocess endpoint.

Azure services come from `azure.env`, see [ENVIRONMENT_SETUP.md](ENVIRONMENT_SETUP.md). Other language model settings are
still read from each service's `.env`. Without Docker, Ollama's address is
`http://localhost:11434/v1`.

## If something goes wrong

| Problem | Likely cause and fix |
|---|---|
| `Run python scripts/init_env.py first` | The settings files don't exist. Run that command |
| `password authentication failed` | The settings were recreated but the database kept its old passwords. `docker compose down --volumes` fixes it and **deletes local data** |
| `port is already allocated` | Another program uses port 8080 or 8001 to 8006. Stop it, or change the first port number in `docker-compose.yml` |
| A document stays on "Waiting" | Look at `docker compose logs document-service knowledge-service` |
| `the index was built with ...` | The embedding model changed. See [ENVIRONMENT_SETUP.md](ENVIRONMENT_SETUP.md) |
| "The payer can't be reached" after an update, with Docker | The new settings are missing. Run `python scripts/init_env.py`, then start again |
| PubMed can't be reached | The computer or its network blocks `eutils.ncbi.nlm.nih.gov` |
| A service isn't healthy | Open its `/health/ready` page to see which dependency is unavailable |
