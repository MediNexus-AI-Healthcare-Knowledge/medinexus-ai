"""Connects the application to the Azure services in azure.env, and checks each connection with one small request.

Usage: python scripts/check_azure.py
The first run creates azure.env with an empty place for every value. Run it again after each change. Services that you
leave empty keep using their local stand-ins. It works with and without Docker.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import init_env

ROOT = Path(__file__).parent.parent
FILE = ROOT / "azure.env"
EXAMPLE = ROOT / "azure.env.example"
# Which services were switched to Azure, so that emptying a value switches only those back. It holds no secrets.
APPLIED = ROOT / "data" / "azure-applied.json"
SETTING = re.compile(r"^[ \t]*(\w+)[ \t]*=(.*)$", re.MULTILINE)

ORCHESTRATION, KNOWLEDGE, DOCUMENT, AUDIT = (
    f"{name}-service" for name in ("agent-orchestration", "knowledge", "document", "audit-evaluation")
)
BUS_USERS = (ORCHESTRATION, KNOWLEDGE, DOCUMENT, "workflow-service", AUDIT)

CHAT_CHECK = """
from app.adapters.language_model import build_language_model
build_language_model(settings).classify("How long are visiting hours?", [])
"""
EMBEDDING_CHECK = """
from app.adapters.embeddings import build_embedder
build_embedder(settings).embed(["visiting hours"])
"""
# Uses an index of its own, and removes it again.
SEARCH_CHECK = """
from datetime import date
from medinexus_shared.security import Role
from app.adapters.azure_index import AzureSearchIndex
from app.adapters.index import SearchFilter
settings.search_index_name = "medinexus-connection-check"
index = AzureSearchIndex(settings, 8)
try:
    index.search("visiting hours", [0.1] * 8, SearchFilter(roles=[Role.CLINICIAN], on=date.today()), 1)
finally:
    index._indexes.delete_index(settings.search_index_name)
"""
EXTRACTION_CHECK = """
from pathlib import Path
from app.adapters.extraction import build_extractor
pages = build_extractor(settings).extract(Path("../../samples/PDF").read_bytes(), "application/pdf")
if not pages or not pages[0].text:
    raise RuntimeError("no text was found in the sample file")
"""
STORAGE_CHECK = """
from app.adapters.storage import build_storage
storage = build_storage(settings)
storage.save("connection-check.txt", b"ok", "text/plain")
if storage.read("connection-check.txt") != b"ok":
    raise RuntimeError("the test file came back changed")
"""
SAFETY_CHECK = """
from app.adapters.content_safety import build_content_safety
if not build_content_safety(settings).screen_question("How long are visiting hours?").allowed:
    raise RuntimeError("a harmless question was refused")
"""
# Creates the topics and subscriptions that are missing. Then it opens a connection for messages, and sends none.
BUS_CHECK = """
from azure.servicebus import ServiceBusClient
from medinexus_shared.messaging.servicebus_bus import create_missing_topics
connection_string = settings.servicebus_connection_string.get_secret_value()
create_missing_topics(connection_string)
with ServiceBusClient.from_connection_string(connection_string, retry_total=1) as client:
    with client.get_topic_sender("document.uploaded"):
        pass
"""
RUN = """
import json, sys
from app.config import Settings
try:
    settings = Settings()
{check}
except Exception as error:
    while error.__cause__ is not None:
        error = error.__cause__
    status = getattr(error, "status_code", None) or getattr(getattr(error, "response", None), "status_code", None)
    print(json.dumps({{"type": type(error).__name__, "status": status, "message": str(error)}}))
    sys.exit(1)
"""


@dataclass
class Connection:
    name: str
    needs: tuple[str, ...]
    settings: dict[str, dict[str, str]]  # For each service: its settings, with {NAME} for a value of azure.env.
    check: str
    checked_in: str
    hints: dict[int, str] = field(default_factory=dict)


MODEL = "the deployment name. Copy it from the Name column in Foundry, not the name of the model"
CONNECTIONS = [
    Connection(
        "AI model for answers",
        ("AZURE_AI_ENDPOINT", "AZURE_AI_KEY", "AZURE_CHAT_DEPLOYMENT"),
        {
            ORCHESTRATION: {
                "LLM_PROVIDER": "azure",
                "LLM_BASE_URL": "{AZURE_AI_ENDPOINT}",
                "LLM_API_KEY": "{AZURE_AI_KEY}",
                "LLM_MODEL": "{AZURE_CHAT_DEPLOYMENT}",
            },
            AUDIT: {
                "JUDGE_PROVIDER": "azure",
                "JUDGE_BASE_URL": "{AZURE_AI_ENDPOINT}",
                "JUDGE_API_KEY": "{AZURE_AI_KEY}",
                "JUDGE_MODEL": "{AZURE_CHAT_DEPLOYMENT}",
                "JUDGE_EMBEDDING_MODEL": "{AZURE_EMBEDDING_DEPLOYMENT}",
            },
        },
        CHAT_CHECK,
        ORCHESTRATION,
        {404: f"Check AZURE_CHAT_DEPLOYMENT: it must be {MODEL}."},
    ),
    Connection(
        "AI model for search",
        ("AZURE_AI_ENDPOINT", "AZURE_AI_KEY", "AZURE_EMBEDDING_DEPLOYMENT"),
        {
            KNOWLEDGE: {
                "EMBEDDING_PROVIDER": "azure",
                "EMBEDDING_BASE_URL": "{AZURE_AI_ENDPOINT}",
                "EMBEDDING_API_KEY": "{AZURE_AI_KEY}",
                "EMBEDDING_MODEL": "{AZURE_EMBEDDING_DEPLOYMENT}",
                "EMBEDDING_DIMENSIONS": "1024",
            }
        },
        EMBEDDING_CHECK,
        KNOWLEDGE,
        {
            404: f"Check AZURE_EMBEDDING_DEPLOYMENT: it must be {MODEL}.",
            400: "Use a text-embedding-3 model. Older ones can't make vectors of the size that is needed.",
        },
    ),
    Connection(
        "Azure AI Search",
        ("AZURE_SEARCH_ENDPOINT", "AZURE_SEARCH_KEY"),
        {
            KNOWLEDGE: {
                "SEARCH_PROVIDER": "azure",
                "SEARCH_ENDPOINT": "{AZURE_SEARCH_ENDPOINT}",
                "SEARCH_API_KEY": "{AZURE_SEARCH_KEY}",
            }
        },
        SEARCH_CHECK,
        KNOWLEDGE,
        {403: "Check AZURE_SEARCH_KEY: it must be an admin key, not a query key, and keys must be allowed under Keys."},
    ),
    Connection(
        "Document Intelligence",
        ("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT", "AZURE_DOCUMENT_INTELLIGENCE_KEY"),
        {
            DOCUMENT: {
                "EXTRACTION_PROVIDER": "azure",
                "DOCUMENT_INTELLIGENCE_ENDPOINT": "{AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT}",
                "DOCUMENT_INTELLIGENCE_KEY": "{AZURE_DOCUMENT_INTELLIGENCE_KEY}",
            }
        },
        EXTRACTION_CHECK,
        DOCUMENT,
    ),
    Connection(
        "Content Safety",
        ("AZURE_CONTENT_SAFETY_ENDPOINT", "AZURE_CONTENT_SAFETY_KEY"),
        {
            ORCHESTRATION: {
                "CONTENT_SAFETY_PROVIDER": "azure",
                "CONTENT_SAFETY_ENDPOINT": "{AZURE_CONTENT_SAFETY_ENDPOINT}",
                "CONTENT_SAFETY_KEY": "{AZURE_CONTENT_SAFETY_KEY}",
            }
        },
        SAFETY_CHECK,
        ORCHESTRATION,
    ),
    Connection(
        "Storage account",
        ("AZURE_STORAGE_CONNECTION_STRING",),
        {DOCUMENT: {"STORAGE_PROVIDER": "azure", "STORAGE_CONNECTION_STRING": "{AZURE_STORAGE_CONNECTION_STRING}"}},
        STORAGE_CHECK,
        DOCUMENT,
        {403: "The key is wrong, or the storage account's network settings refuse this computer."},
    ),
    Connection(
        "Service Bus",
        ("AZURE_SERVICE_BUS_CONNECTION_STRING",),
        {
            service: {
                "EVENT_BUS": "servicebus",
                "SERVICEBUS_CONNECTION_STRING": "{AZURE_SERVICE_BUS_CONNECTION_STRING}",
            }
            for service in BUS_USERS
        },
        BUS_CHECK,
        "workflow-service",
        {400: "The namespace must be in the Standard tier or higher, because the Basic tier has no topics."},
    ),
]


def read_values() -> dict[str, str]:
    """Creates azure.env when it doesn't exist. Accepts quotes and spaces, and the BOM that Notepad can add."""
    if not FILE.exists():
        shutil.copyfile(EXAMPLE, FILE)
    known = [name for name, _ in SETTING.findall(EXAMPLE.read_text(encoding="utf-8"))]
    found = {name: value.strip().strip("\"'").strip() for name, value in SETTING.findall(FILE.read_text("utf-8-sig"))}
    values = {name: found.get(name, "") for name in known}
    for name, value in values.items():
        if value and name.endswith("_ENDPOINT"):
            address = urlsplit(value if "://" in value else f"https://{value}")
            host = address.netloc
            values[name] = f"{address.scheme}://{host}"
            if name == "AZURE_AI_ENDPOINT":
                # The portal also shows other addresses of the same resource. The model API is at this one.
                host = host.replace(".cognitiveservices.azure.com", ".openai.azure.com")
                values[name] = f"{address.scheme}://{host}/openai/v1/"
    return values


def missing(connection: Connection, values: dict[str, str]) -> list[str]:
    return [name for name in connection.needs if not values[name]]


def complete(values: dict[str, str]) -> list[Connection]:
    return [connection for connection in CONNECTIONS if not missing(connection, values)]


def settings_for(service: str, connections: list[Connection], values: dict[str, str]) -> dict[str, str]:
    return {
        name: value.format(**values)
        for connection in connections
        for name, value in connection.settings.get(service, {}).items()
    }


def write_settings(path: Path, settings: dict[str, str]) -> None:
    text = path.read_text(encoding="utf-8")
    for name, value in settings.items():
        line = f"{name}={value}"
        text, count = re.subn(rf"^{name}=.*$", lambda _, line=line: line, text, flags=re.MULTILINE)
        if not count:
            text = f"{text.rstrip()}\n{line}\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def apply(values: dict[str, str]) -> None:
    """Writes the values to the services' .env files, which Docker reads. Without Docker these need not exist."""
    before = json.loads(APPLIED.read_text(encoding="utf-8")) if APPLIED.exists() else []
    now = complete(values)
    emptied = [item for item in CONNECTIONS if item.name in before and item not in now]
    for path in ROOT.glob("services/*/.env"):
        service = path.parent.name
        template = dict(SETTING.findall(path.with_name(".env.example").read_text(encoding="utf-8")))
        local = {name: template.get(name, "") for item in emptied for name in item.settings.get(service, {})}
        write_settings(path, local | settings_for(service, now, values))
    APPLIED.parent.mkdir(exist_ok=True)
    APPLIED.write_text(json.dumps([item.name for item in now]), encoding="utf-8")


def explain(connection: Connection, problem: dict) -> str:
    kind, status, message = problem["type"], problem["status"], problem["message"]
    network = "Connect" in kind or "Timeout" in kind or "ServiceRequest" in kind
    if status in connection.hints:
        hint = connection.hints[status]
    elif status in (401, 403) or "Authentication" in kind:
        hint = "The key is wrong, or it belongs to another resource."
    elif status == 429:
        hint = "The connection works, but the limit of this resource is used up. Try again in a minute."
    elif kind == "ServiceBusConnectionError":
        hint = "This network blocks port 5671, which Service Bus needs. Use another one, or leave Service Bus empty."
    elif network or "resolve" in message or "getaddrinfo" in message:
        hint = "The address can't be reached. Check it for typing errors, and check the network."
    else:
        hint = "Check the values, and copy them again from the portal."
    return f"{hint}\n           Azure said: {' '.join(message.split())[:300]}"


def check(connection: Connection, values: dict[str, str]) -> str | None:
    """Uses the service's own code for the request. Returns what is wrong, or None."""
    settings = settings_for(connection.checked_in, [connection], values)
    code = connection.check.replace("samples/PDF", f"samples/{next((ROOT / 'samples').glob('*.pdf')).name}")
    body = "".join(f"    {line}\n" for line in code.strip().splitlines())
    result = subprocess.run(
        [sys.executable, "-c", RUN.format(check=body)],
        cwd=ROOT / "services" / connection.checked_in,
        env={**os.environ, "PYTHONPATH": ".", "PYTHONUTF8": "1", "ENVIRONMENT": "local", **settings},
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode == 0:
        return None
    lines = result.stdout.strip().splitlines() or [""]
    try:
        text = explain(connection, json.loads(lines[-1]))
    except ValueError:
        text = "The check itself failed. Is requirements-dev.txt installed? " + result.stderr.strip()[-300:]
    for name, value in values.items():
        if value and not name.endswith(("_ENDPOINT", "_DEPLOYMENT")):
            text = text.replace(value, "[hidden]")
    return text


def check_all(values: dict[str, str]) -> bool:
    good = True
    for connection in CONNECTIONS:
        absent = missing(connection, values)
        if len(absent) == len(connection.needs):
            print(f"  local    {connection.name}")
        elif absent and not (connection.name.startswith("AI model") and absent[0].endswith("_DEPLOYMENT")):
            print(f"  PROBLEM  {connection.name}: fill in {', '.join(absent)}")
            good = False
        elif absent:
            print(f"  local    {connection.name} ({absent[0]} is empty)")
        elif problem := check(connection, values):
            print(f"  PROBLEM  {connection.name}: {problem}")
            good = False
        else:
            print(f"  ok       {connection.name}")
    return good


def main() -> int:
    is_new = not FILE.exists()
    values = read_values()
    if is_new:
        print(f"Created {FILE}\nFill in your Azure values there, save it, and run this command again.")
        return 0
    if not any(values.values()):
        print(f"{FILE} is still empty, so everything uses its local stand-in.")
        apply(values)
        return 0
    print("Checking the connections. This takes up to a minute.")
    if not check_all(values):
        print("\nNothing was changed. Correct azure.env, or empty the values of a service to use its stand-in.")
        return 1
    if len(list(ROOT.glob("services/*/.env"))) < len(list(ROOT.glob("services/*/.env.example"))):
        init_env.main()
    apply(values)
    print("\nNow start the application again:")
    print("  without Docker:  python scripts/run_local.py")
    print("  with Docker:     docker compose up --detach --wait")
    print("Documents that were uploaded before a change of storage or search must be uploaded again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
