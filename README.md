# MediNexus AI

A healthcare knowledge assistant. It answers staff questions from approved guidelines, policies and procedures, checks
every answer against its sources, and shows the citations. It is built from six FastAPI services, LangGraph agents and a
React frontend, and is designed for Azure.

> For development with synthetic documents only. It is not a medical device, and it must not be used with real patient
> data.

## What works now

- Upload a document, have a second person approve it, ask a question, and get a verified answer with citations.
- Start a claim or a prior authorization request in the chat, submit it to a pretend payer, and see the decision.
- Work with claims and requests on their own pages, look back at your conversations, and follow use and problems on the
  Admin and Monitoring pages (reviewer / admin only).
- Find a document and its status, or search PubMed for research.
- Score the answers to a set of test questions, and check that the audit trail is unchanged.
- Follow requests in Grafana, Kibana and Langfuse, if you start those extras.

This runs entirely on your computer, with or without Docker, or in a local Kubernetes cluster. The AI models work with
real Azure. The other Azure integrations and the deployment are written but have not been run against real resources.
[docs/ROADMAP.md](docs/ROADMAP.md) lists what is done and what is pending.

## Start it

You need Docker Desktop and Python 3.12 or newer. Run these in the project folder:

```bash
python scripts/init_env.py
docker compose up --build --detach --wait
docker compose run --rm seed
```

The first command creates local settings with random passwords. The last one loads six sample files. Then open
<http://localhost:8080>, choose **Doctor / nurse**, and ask:

> When must the rapid response team be called after a positive sepsis screen?

You should get 15 minutes from the current SOP and 20 minutes from an older emergency reference, with one warning that
the two documents disagree and one that the older document is overdue for review.

To try a prior authorization, sign out, choose **Authorization coordinator**, and write:

> Start a prior authorization for member TEST-1234, code 72148, for a lumbar spine MRI, because back pain continues after
> six weeks of conservative treatment

The assistant creates a draft and shows what the policy asks for. Nothing is sent until you press the submit button.

### Without Docker

Docker Desktop needs hardware virtualization. If your computer doesn't have it, use Python 3.12 or newer and Node 22.12
or newer instead. In the project folder on Windows:

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python scripts/run_local.py
```

When it says "Open http://localhost:8080", open a second terminal in the same folder and load the samples:

```powershell
.venv\Scripts\activate
python scripts/seed.py
```

This uses SQLite files and an in-memory Redis in place of the real servers. The services are the same. It passes the same
end-to-end tests, and has been tried on Windows.

### Update from an earlier version

Extract the new version over the old one, so that your settings are kept. With Docker, run `python scripts/init_env.py` again, which adds
the new settings and keeps your passwords, then `docker compose up --build --detach --wait`. Without Docker, run
`pip install -r requirements-dev.txt` and `python scripts/run_local.py` again. If the database structure changed, it sets
your earlier data aside in the `data` folder and starts empty.

### Stop it

Press Ctrl+C for the version without Docker. For Docker, run `docker compose down`. Your data stays. Add `--volumes` to delete the data too.

## The default answers come from quotes, not from an AI model

Without a language model configured, the assistant quotes the best matching sentences and labels its answers that way. It
matches words, not meaning. To use Azure, fill in `azure.env` and run `python scripts/check_azure.py`. For that and for
Ollama, see [docs/ENVIRONMENT_SETUP.md](docs/ENVIRONMENT_SETUP.md).

## Folders

```text
frontend/         React and TypeScript application
services/         the six services, each with its own code, tests, migrations, settings and Dockerfile
shared/           token checks, event and API contracts, logging, application factory
infrastructure/   gateway, database setup, monitoring, Kubernetes and Azure
samples/          synthetic documents
scripts/          setup, seeding, tests, documentation and deployment
tests/            tests of the running application (e2e, browser, security) and the evaluation questions (evaluation)
docs/             documentation
```

## Documentation

| Read this | To find out |
|---|---|
| [REQUIREMENTS](docs/REQUIREMENTS.md) | Who it is for and what it must do |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | How the parts fit, and which Azure resources are needed |
| [MICROSERVICES](docs/MICROSERVICES.md) | What each service owns, and the events between them |
| [AGENT_DESIGN](docs/AGENT_DESIGN.md) | The seven agents and the verification rules |
| [RAG_WORKFLOW](docs/RAG_WORKFLOW.md) | How documents are indexed and questions answered |
| [API_DOCUMENTATION](docs/API_DOCUMENTATION.md) | Every endpoint |
| [DATABASE_DESIGN](docs/DATABASE_DESIGN.md) | Tables and ownership |
| [SECURITY](docs/SECURITY.md) | Protections in place, and what is missing |
| [ENVIRONMENT_SETUP](docs/ENVIRONMENT_SETUP.md) | Settings, Ollama, Azure, Entra ID, Key Vault and Langfuse |
| [LOCAL_DEVELOPMENT](docs/LOCAL_DEVELOPMENT.md) | Changing and debugging the code, and monitoring |
| [TESTING](docs/TESTING.md) | Running the tests |
| [DEPLOYMENT](docs/DEPLOYMENT.md) | Kubernetes, Azure and GitHub Actions |
| [ROADMAP](docs/ROADMAP.md) | Progress |
