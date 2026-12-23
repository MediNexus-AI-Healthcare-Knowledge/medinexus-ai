from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI
from sqlalchemy import text

from medinexus_shared.messaging import EventBus, build_event_bus
from medinexus_shared.schemas import EventType
from medinexus_shared.utilities.app import create_service_app
from medinexus_shared.utilities.database import create_session_factory

from .adapters import (
    DocumentClient,
    KnowledgeClient,
    LanguageModel,
    PubMedClient,
    WorkflowClient,
    build_content_safety,
    build_language_model,
)
from .agents import AgentGraph, Tools
from .config import Settings
from .memory import ChatMemory
from .routes import router
from .service import ChatService


def create_app(
    settings: Settings | None = None,
    events: EventBus | None = None,
    tools: Tools | None = None,
    model: LanguageModel | None = None,
    redis_client: redis.Redis | None = None,
) -> FastAPI:
    settings = settings or Settings()
    events = events or build_event_bus(settings, "agent-orchestration-service")
    tools = tools or Tools(
        knowledge=KnowledgeClient(settings.knowledge_service_url),
        documents=DocumentClient(settings.document_service_url),
        workflow=WorkflowClient(settings.workflow_service_url),
        pubmed=PubMedClient(settings.pubmed_url, settings.pubmed_api_key, settings.pubmed_max_results),
    )
    redis_client = redis_client or redis.Redis.from_url(
        settings.redis_url.get_secret_value(), socket_timeout=3, health_check_interval=30
    )
    memory = ChatMemory(redis_client, settings.requests_per_minute)
    graph = AgentGraph(settings, model or build_language_model(settings), tools, build_content_safety(settings))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        events.start()
        yield
        events.stop()
        tools.close()
        app.state.session_factory.kw["bind"].dispose()

    def check_database(app: FastAPI):
        with app.state.session_factory() as session:
            session.execute(text("select 1"))

    app = create_service_app(
        "agent-orchestration-service",
        "The LangGraph agents, chat and conversation history.",
        settings,
        lifespan,
        lambda app: {"database": lambda: check_database(app), "events": events.ping, "redis": memory.ping},
    )
    app.state.session_factory = create_session_factory(settings.database_url.get_secret_value())
    app.state.chat = ChatService(app.state.session_factory, graph, memory, events, settings.langfuse_capture_content)
    events.subscribe(EventType.APPROVAL_DECIDED, app.state.chat.on_decision)
    app.include_router(router)
    return app
