import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from medinexus_shared.utilities.telemetry import span

from .. import prompts
from ..adapters import ContentSafety, DocumentClient, KnowledgeClient, LanguageModel, PubMedClient, WorkflowClient
from ..config import Settings
from ..schemas import Intent, Outcome, TraceStep
from .documents import DocumentAgent
from .knowledge import KnowledgeAgent
from .orchestrator import AGENTS, OrchestratorAgent
from .research import ResearchAgent
from .state import AgentContext, AgentState
from .verification import VerificationAgent
from .workflow import AUTHORIZATIONS, CLAIMS, WorkflowAgent

BLOCKED = "I can't help with that request. Ask a question about a guideline, policy or procedure."
INSUFFICIENT = {
    "no_matching_document": "I couldn't find an approved, current document that covers this and that you can access.",
    "documents_do_not_answer": "I found related documents, but they don't answer this question.",
    "answer_not_verified": "I found related documents, but I couldn't confirm an answer against them.",
}
NO_DOCUMENTS = (
    "There are no approved documents that you can read yet, so I can't answer questions about guidelines or policies. "
    "A knowledge manager can upload them on the Documents page, and a reviewer approves them."
)
NO_RESEARCH = "I couldn't find PubMed abstracts that answer this. Try fewer or more general words."
INSUFFICIENT_NEXT_STEP = (
    " The question was recorded as a knowledge gap. Ask the responsible department if it is urgent."
)


@dataclass(frozen=True)
class Tools:
    """The systems that the agents can use."""

    knowledge: KnowledgeClient
    documents: DocumentClient
    workflow: WorkflowClient
    pubmed: PubMedClient

    def close(self) -> None:
        for tool in (self.knowledge, self.documents, self.workflow, self.pubmed):
            tool.close()


class AgentGraph:
    def __init__(self, settings: Settings, model: LanguageModel, tools: Tools, safety: ContentSafety):
        self._safety = safety
        self.model_name = model.name
        agents = {
            "screening": (self._screen, _describe_screening),
            "orchestrator": (OrchestratorAgent(model), _describe_routing),
            "knowledge": (
                KnowledgeAgent(tools.knowledge, tools.documents, model, safety, settings.retrieval_top_k),
                _describe_retrieval,
            ),
            "research": (ResearchAgent(tools.pubmed, model, safety), _describe_retrieval),
            "document": (DocumentAgent(tools.documents), _describe_documents),
            "claims": (WorkflowAgent(CLAIMS, tools.workflow, model), _describe_case),
            "authorization": (WorkflowAgent(AUTHORIZATIONS, tools.workflow, model), _describe_case),
            "verification": (VerificationAgent(model, settings.max_draft_attempts), _describe_verification),
            "finalize": (self._finalize, lambda state, update: ("Finished", {})),
        }
        graph = StateGraph(AgentState, context_schema=AgentContext)
        for name, (node, describe) in agents.items():
            graph.add_node(name, traced(name, node, describe))
        graph.add_edge(START, "screening")
        graph.add_conditional_edges("screening", _next("orchestrator"), ["orchestrator", "finalize"])
        graph.add_conditional_edges("orchestrator", OrchestratorAgent.route, [*AGENTS.values(), "finalize"])
        for name in ("claims", "authorization"):
            graph.add_conditional_edges(name, _next("knowledge"), ["knowledge", "finalize"])
        for name in ("knowledge", "research"):
            graph.add_conditional_edges(name, _next("verification"), ["verification", "finalize"])
        graph.add_edge("document", "finalize")
        graph.add_conditional_edges("verification", VerificationAgent.route, ["knowledge", "research", "finalize"])
        graph.add_edge("finalize", END)
        self._graph = graph.compile()

    def run(
        self, question: str, history: list[dict], context: AgentContext
    ) -> Iterator[tuple[TraceStep | None, AgentState]]:
        """Yields each step as it finishes, then the final state."""
        state: AgentState = {}
        steps_seen = 0
        for state in self._graph.stream(
            {"question": question, "history": history, "trace": []},
            context=context,
            stream_mode="values",
        ):
            for step in state["trace"][steps_seen:]:
                yield step, state
            steps_seen = len(state["trace"])
        yield None, state

    def _screen(self, state: AgentState) -> AgentState:
        result = self._safety.screen_question(state["question"])
        return {} if result.allowed else {"outcome": Outcome.BLOCKED, "answer": BLOCKED}

    def _finalize(self, state: AgentState) -> AgentState:
        if "case_answer" in state:
            return self._finalize_case(state)
        if state["outcome"] == Outcome.INSUFFICIENT_EVIDENCE:
            if state["intent"] == Intent.RESEARCH:
                return {"answer": NO_RESEARCH, "citations": [], "notices": []}
            if state["gap_reason"] == "no_documents":
                return {"answer": NO_DOCUMENTS, "citations": []}
            return {"answer": INSUFFICIENT[state["gap_reason"]] + INSUFFICIENT_NEXT_STEP, "citations": []}
        if state["outcome"] == Outcome.ANSWERED and not self._safety.screen_answer(state["answer"]).allowed:
            return {"outcome": Outcome.BLOCKED, "answer": BLOCKED, "citations": [], "notices": []}
        return {}

    def _finalize_case(self, state: AgentState) -> AgentState:
        """The case exists either way. The policy answer is added only if it was verified."""
        update: AgentState = {"outcome": Outcome.COMPLETED}
        if state["outcome"] == Outcome.ANSWERED and self._safety.screen_answer(state["answer"]).allowed:
            return update | {"answer": f"{state['case_answer']}\n\nApproved policy says: {state['answer']}"}
        answer = f"{state['case_answer']}\n\nI found no approved policy about this that you can access."
        return update | {"answer": answer, "citations": [], "notices": []}


def _next(agent: str) -> Callable[[AgentState], str]:
    """Go to this agent, unless an outcome was already reached."""
    return lambda state: "finalize" if "outcome" in state else agent


def traced(agent: str, node: Callable, describe: Callable[[AgentState, AgentState], tuple[str, dict]]) -> Callable:
    """Adds the agent's name, decision and duration to the shared trace."""
    needs_runtime = agent in AGENTS.values()

    def run(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
        started = time.perf_counter()
        parent = runtime.context["trace_parent"]
        kind = {"langfuse.observation.type": "agent"}
        with span(agent, parent=parent, agents=True, **kind) as current:
            update = node(state, runtime) if needs_runtime else node(state)
            action, details = describe(state, update)
            current.set_attribute("langfuse.observation.metadata.action", action)
        elapsed = round((time.perf_counter() - started) * 1000)
        return {**update, "trace": [TraceStep(agent=agent, action=action, duration_ms=elapsed, details=details)]}

    return run


def _describe_screening(state: AgentState, update: AgentState) -> tuple[str, dict]:
    return ("Blocked the question" if "outcome" in update else "Screened the question"), {}


def _describe_routing(state: AgentState, update: AgentState) -> tuple[str, dict]:
    details = {"intent": update["intent"], "prompt_version": prompts.VERSION}
    if update["standalone_question"] != state["question"]:
        details["standalone_question"] = update["standalone_question"]
    return f"Classified as {update['intent'].replace('_', ' ')}", details


def _describe_retrieval(state: AgentState, update: AgentState) -> tuple[str, dict]:
    if "passages" not in update:
        return "Rewrote the draft", {"attempt": update["attempts"]}
    details = {"passages": [{"chunk_id": p.chunk_id, "score": p.score} for p in update["passages"]]}
    return f"Found {len(update['passages'])} passages", details


def _describe_documents(state: AgentState, update: AgentState) -> tuple[str, dict]:
    return "Looked up documents", {}


def _describe_case(state: AgentState, update: AgentState) -> tuple[str, dict]:
    if "case_answer" in update:
        return "Created a draft", {"number": update["actions"][0].number}
    return "Checked the case", {"outcome": update["outcome"]}


def _describe_verification(state: AgentState, update: AgentState) -> tuple[str, dict]:
    if update["problems"]:
        return "Refused the draft", {"problems": update["problems"]}
    return "Confirmed every statement", {"sources": len(update["citations"])}
