"""OpenTelemetry tracing. It does nothing until an address to send traces to is configured.

Traces carry names, durations and identifiers. They never carry questions, answers or document text, unless
LANGFUSE_CAPTURE_CONTENT is turned on, and then only the agents' spans, sent only to Langfuse.
"""

import base64
from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import context, propagate, trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Span, SpanKind, Status, StatusCode

from .settings import BaseServiceSettings

AGENTS = "medinexus.agents"
CONTENT = ("langfuse.observation.input", "langfuse.observation.output", "langfuse.trace.input", "langfuse.trace.output")

_tracer = trace.get_tracer("medinexus")
_agent_tracer = trace.get_tracer(AGENTS)


class _Selected(SpanExporter):
    """Passes on only the agents' spans, or every span without the agents' content."""

    def __init__(self, exporter: SpanExporter, agents_only: bool):
        self._exporter = exporter
        self._agents_only = agents_only

    def export(self, spans: list[ReadableSpan]) -> SpanExportResult:
        if self._agents_only:
            spans = [span for span in spans if span.instrumentation_scope.name == AGENTS]
        else:
            spans = [_without_content(span) for span in spans]
        return self._exporter.export(spans) if spans else SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        self._exporter.shutdown()

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return self._exporter.force_flush(timeout_millis)


def _without_content(span: ReadableSpan) -> ReadableSpan:
    if not any(name in CONTENT for name in span.attributes or {}):
        return span
    return ReadableSpan(
        name=span.name,
        context=span.context,
        parent=span.parent,
        resource=span.resource,
        attributes={name: value for name, value in span.attributes.items() if name not in CONTENT},
        events=span.events,
        links=span.links,
        kind=span.kind,
        status=span.status,
        start_time=span.start_time,
        end_time=span.end_time,
        instrumentation_scope=span.instrumentation_scope,
    )


def langfuse_authorization(settings: BaseServiceSettings) -> str:
    pair = f"{settings.langfuse_public_key}:{settings.langfuse_secret_key.get_secret_value()}"
    return f"Basic {base64.b64encode(pair.encode()).decode()}"


def configure_tracing(service: str, settings: BaseServiceSettings) -> None:
    exporters = []
    if settings.otel_exporter_otlp_endpoint or settings.langfuse_base_url:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    if settings.otel_exporter_otlp_endpoint:
        endpoint = f"{settings.otel_exporter_otlp_endpoint.rstrip('/')}/v1/traces"
        exporters.append(_Selected(OTLPSpanExporter(endpoint=endpoint), agents_only=False))
    if settings.langfuse_base_url:
        endpoint = f"{settings.langfuse_base_url.rstrip('/')}/api/public/otel/v1/traces"
        headers = {"Authorization": langfuse_authorization(settings), "x-langfuse-ingestion-version": "4"}
        exporters.append(_Selected(OTLPSpanExporter(endpoint=endpoint, headers=headers), agents_only=True))
    if not exporters:
        return
    resource = Resource.create({"service.name": service, "deployment.environment.name": settings.environment})
    provider = TracerProvider(resource=resource)
    for exporter in exporters:
        provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)


@contextmanager
def span(
    name: str,
    kind: SpanKind = SpanKind.INTERNAL,
    parent: dict[str, str] | context.Context | None = None,
    agents: bool = False,
    **attributes,
) -> Iterator[Span]:
    """Measures a piece of work. The parent can be the headers that came with a request or an event."""
    within = propagate.extract(parent) if type(parent) is dict else parent
    tracer = _agent_tracer if agents else _tracer
    # The text of an exception can hold personal data, so only its type is recorded.
    with tracer.start_as_current_span(
        name, within, kind, {k: v for k, v in attributes.items() if v is not None}, record_exception=False,
        set_status_on_exception=False,
    ) as current:  # fmt: skip
        try:
            yield current
        except Exception as exc:
            current.set_status(Status(StatusCode.ERROR, type(exc).__name__))
            raise


def trace_headers() -> dict[str, str]:
    """What the receiver of a call or an event needs to continue the trace."""
    headers: dict[str, str] = {}
    propagate.inject(headers)
    return headers


def current_trace_id() -> str | None:
    span_context = trace.get_current_span().get_span_context()
    return trace.format_trace_id(span_context.trace_id) if span_context.is_valid else None


@contextmanager
def detached_span(name: str, agents: bool = False, **attributes) -> Iterator[tuple[Span, context.Context]]:
    """For work that is spread over several threads, such as a streamed answer.

    It doesn't become the current span. Pass the returned context on as the parent of the parts.
    """
    tracer = _agent_tracer if agents else _tracer
    current = tracer.start_span(name, attributes=attributes)
    try:
        yield current, trace.set_span_in_context(current)
    except Exception as exc:
        current.set_status(Status(StatusCode.ERROR, type(exc).__name__))
        raise
    finally:
        current.end()
