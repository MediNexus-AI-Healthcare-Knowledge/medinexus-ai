"""Runs the whole application without Docker, for computers where Docker can't run.

Needs Python 3.12 or newer with requirements-dev.txt installed, and Node to build the frontend once.
Usage: python scripts/run_local.py

It replaces three parts of the approved setup, on this computer only: SQLite files instead of PostgreSQL, an
in-memory Redis, and a small proxy instead of Nginx. Docker Compose stays the reference for local development.
"""

import contextlib
import hashlib
import logging
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Iterable
from pathlib import Path

import httpx
import uvicorn
from check_azure import apply, check_all, complete, read_values, settings_for
from fakeredis import TcpFakeServer
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import FileResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import Route

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data" / "local"
DIST = ROOT / "frontend" / "dist"
GATEWAY_PORT = 8080
REDIS_PORT = 6390
PAYER_PORT = 8010
SEARCH_INDEX = "medinexus-run-local"
PORTS = {
    "identity-service": 8001,
    "agent-orchestration-service": 8002,
    "knowledge-service": 8003,
    "document-service": 8004,
    "workflow-service": 8005,
    "audit-evaluation-service": 8006,
}
# The same routes as infrastructure/gateway/gateway.conf.template.
ROUTES = {
    "auth": "identity-service",
    "users": "identity-service",
    "chat": "agent-orchestration-service",
    "conversations": "agent-orchestration-service",
    "messages": "agent-orchestration-service",
    "search": "knowledge-service",
    "documents": "document-service",
    "approvals": "workflow-service",
    "claims": "workflow-service",
    "authorizations": "workflow-service",
    "audit-events": "audit-evaluation-service",
    "knowledge-gaps": "audit-evaluation-service",
    "evaluations": "audit-evaluation-service",
}

DELETE_INDEX = """
import sys
from azure.core.credentials import AzureKeyCredential
from azure.search.documents.indexes import SearchIndexClient
from app.config import Settings
settings = Settings()
credential = AzureKeyCredential(settings.search_api_key.get_secret_value())
client = SearchIndexClient(settings.search_endpoint, credential)
if sys.argv[1] in list(client.list_index_names()):
    client.delete_index(sys.argv[1])
"""

# Creates the tables, then starts the service.
START = """
import sys
import uvicorn
from app.main import create_app
app = create_app()
if hasattr(app.state, "session_factory"):
    from app.models import Base
    Base.metadata.create_all(app.state.session_factory.kw["bind"])
uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_config=None)
"""


def environment(service: str, secret: str, azure: dict[str, dict[str, str]]) -> dict[str, str]:
    """These win over the service's .env file, whose addresses only exist inside Docker."""
    folder = DATA / service
    folder.mkdir(parents=True, exist_ok=True)
    return {
        **os.environ,
        "PYTHONPATH": ".",
        "ENVIRONMENT": "local",
        "AUTH_MODE": "dev",
        "AUTH_JWKS_URL": "http://127.0.0.1:8001/api/v1/auth/jwks",
        "IDENTITY_SERVICE_URL": "http://127.0.0.1:8001",
        "KNOWLEDGE_SERVICE_URL": "http://127.0.0.1:8003",
        "DOCUMENT_SERVICE_URL": "http://127.0.0.1:8004",
        "WORKFLOW_SERVICE_URL": "http://127.0.0.1:8005",
        "PAYER_URL": f"http://127.0.0.1:{PAYER_PORT}",
        "PAYER_API_KEY": secret,
        "SERVICE_CLIENT_ID": service,
        "SERVICE_CLIENT_SECRET": secret,
        "EVENT_BUS": "redis",
        "REDIS_URL": f"redis://127.0.0.1:{REDIS_PORT}/0",
        "DATABASE_URL": f"sqlite:///{(folder / 'service.db').as_posix()}",
        "DEV_SIGNING_KEY_PATH": str(folder / "dev-signing-key.pem"),
        "STORAGE_PROVIDER": "folder",
        "STORAGE_FOLDER": str(folder / "files"),
        "LOCAL_INDEX_PATH": str(folder / "index.db"),
        # Not the index that Docker uses, because the two have different documents.
        "SEARCH_INDEX_NAME": SEARCH_INDEX,
        **azure.get(service, {}),
    }


def azure_settings() -> dict[str, dict[str, str]]:
    """The settings of each service for the Azure services in azure.env."""
    values = read_values()
    if any(values.values()):
        print("Checking the Azure services in azure.env")
        if not check_all(values):
            raise SystemExit("Correct azure.env, or empty the values of a service to use its local stand-in.")
    apply(values)
    return {service: settings_for(service, complete(values), values) for service in PORTS}


def service_for(path: str) -> str | None:
    parts = path.strip("/").split("/")
    if parts[:2] != ["api", "v1"] or len(parts) < 3:
        return None
    # For services only. They call each other directly.
    internal = parts[2:] == ["auth", "service-token"] or parts[-1] in ("content", "processing-status")
    if internal:
        return None
    return ROUTES.get(parts[2])


# The services are on this computer, so a network proxy must not be used to reach them.
client = httpx.AsyncClient(timeout=300, trust_env=False)


async def gateway(request: Request) -> Response:
    path = request.url.path
    if not path.startswith("/api/"):
        file = (DIST / path.lstrip("/")).resolve()
        return FileResponse(file if file.is_file() and file.is_relative_to(DIST.resolve()) else DIST / "index.html")
    if path.startswith("/api/v1/health/"):
        service, path = f"{path.rsplit('/', 1)[-1]}-service", "/health/ready"
        service = service if service in PORTS else None
    else:
        service = service_for(path)
    if service is None:
        return PlainTextResponse("Not found at the gateway", 404)
    url = httpx.URL(f"http://127.0.0.1:{PORTS[service]}{path}", query=request.url.query.encode())
    headers = [(k, v) for k, v in request.headers.raw if k not in (b"host", b"connection")]
    outgoing = client.build_request(request.method, url, headers=headers, content=await request.body())
    try:
        reply = await client.send(outgoing, stream=True)
    except httpx.HTTPError:
        return PlainTextResponse("The service isn't running", 502)
    skipped = ("connection", "transfer-encoding")
    kept = {k: v for k, v in reply.headers.items() if k not in skipped}
    return StreamingResponse(reply.aiter_raw(), reply.status_code, kept, background=BackgroundTask(reply.aclose))


def fingerprint(files: Iterable[Path]) -> str:
    digest = hashlib.sha256()
    for file in sorted(files):
        digest.update(file.relative_to(ROOT).as_posix().encode() + file.read_bytes())
    return digest.hexdigest()


def set_aside_old_data(azure: dict[str, dict[str, str]]) -> None:
    """Starts empty when the earlier data can't be used any more.

    The tables are created from the models, not by migrations. And documents are lost to the application when their
    files or search index are moved to Azure, or back.
    """
    marker = DATA / "models.sha256"
    current = fingerprint(ROOT.glob("services/*/app/models.py"))
    settings = azure["knowledge-service"] | azure["document-service"]
    settings["STORAGE_ACCOUNT"] = settings.get("STORAGE_CONNECTION_STRING", "").partition("AccountKey=")[0]
    places = [settings.get(name) for name in ("EMBEDDING_MODEL", "SEARCH_ENDPOINT", "STORAGE_ACCOUNT")]
    if any(places):
        current += hashlib.sha256(repr(places).encode()).hexdigest()
    if DATA.exists() and (not marker.exists() or marker.read_text(encoding="utf-8") != current):
        kept = DATA.with_name(f"local-{time.strftime('%Y%m%d-%H%M%S')}")
        DATA.rename(kept)
        print(f"The database structure or the Azure services changed. Starting empty. The earlier data is in {kept}")
    if not DATA.exists() and "SEARCH_ENDPOINT" in azure["knowledge-service"]:
        # The index still holds the documents of the earlier data. Only this script uses this index.
        subprocess.run(
            [sys.executable, "-c", DELETE_INDEX, SEARCH_INDEX],
            cwd=ROOT / "services" / "knowledge-service",
            env={**os.environ, "PYTHONPATH": ".", **azure["knowledge-service"]},
            check=True,
        )
    DATA.mkdir(parents=True, exist_ok=True)
    marker.write_text(current, encoding="utf-8")


def build_frontend() -> None:
    folder = ROOT / "frontend"
    sources = [file for file in (folder / "src").rglob("*") if file.is_file()]
    current = fingerprint([*sources, folder / "index.html", folder / "package-lock.json"])
    marker = DIST / "source.sha256"
    if marker.exists() and marker.read_text(encoding="utf-8") == current:
        return
    npm = shutil.which("npm")
    if npm is None:
        raise SystemExit("The frontend isn't built, and Node isn't installed. Install Node 22.12 or newer.")
    print("Building the frontend. This happens only when it changed.")
    for arguments in (["ci", "--no-fund", "--no-audit"], ["run", "build"]):
        subprocess.run([npm, *arguments], cwd=folder, check=True)
    marker.write_text(current, encoding="utf-8")


def has_documents() -> bool:
    with contextlib.closing(sqlite3.connect(DATA / "document-service" / "service.db")) as database:
        return database.execute("select exists(select * from documents)").fetchone()[0] == 1


def wait_until_ready(processes: dict[str, subprocess.Popen]) -> None:
    deadline = time.monotonic() + 90
    for name, port in PORTS.items():
        while True:
            if processes[name].poll() is not None or time.monotonic() > deadline:
                raise SystemExit(f"{name} didn't start. Read {DATA / name / 'service.log'}")
            try:
                if httpx.get(f"http://127.0.0.1:{port}/health/ready", timeout=3, trust_env=False).is_success:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.3)
        print(f"ready: {name}")


def is_worth_showing(record: logging.LogRecord) -> bool:
    """On Windows, asyncio reports every connection that a browser closes early as an error. It is harmless."""
    return not (record.exc_info and isinstance(record.exc_info[1], ConnectionResetError))


def main() -> None:
    logging.getLogger("asyncio").addFilter(is_worth_showing)
    azure = azure_settings()
    build_frontend()
    set_aside_old_data(azure)
    redis = TcpFakeServer(("127.0.0.1", REDIS_PORT))
    threading.Thread(target=redis.serve_forever, daemon=True).start()
    secret = secrets.token_urlsafe(24)
    processes: dict[str, subprocess.Popen] = {}
    try:
        for name, port in PORTS.items():
            settings = environment(name, secret, azure)
            with (DATA / name / "service.log").open("w", encoding="utf-8") as log:
                processes[name] = subprocess.Popen(
                    [sys.executable, "-c", START, str(port)],
                    cwd=ROOT / "services" / name,
                    env=settings,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
        processes["mock-payer"] = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "--factory", "app.mock_payer:create_app", "--port", str(PAYER_PORT)],
            cwd=ROOT / "services" / "workflow-service",
            env=environment("workflow-service", secret, azure),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        wait_until_ready(processes)
        print(f"\nOpen http://localhost:{GATEWAY_PORT}   Stop with Ctrl+C. Logs and data are in {DATA}\n")
        if not has_documents():
            print("There are no documents yet. To load the samples, open a second terminal in this folder and run:")
            print("  python scripts/seed.py\n")
        app = Starlette(routes=[Route("/{path:path}", gateway, methods=["GET", "POST", "PUT", "PATCH", "DELETE"])])
        uvicorn.run(app, host="127.0.0.1", port=GATEWAY_PORT, log_level="warning")
    finally:
        for process in processes.values():
            process.terminate()
        for process in processes.values():
            process.wait(timeout=15)


if __name__ == "__main__":
    main()
