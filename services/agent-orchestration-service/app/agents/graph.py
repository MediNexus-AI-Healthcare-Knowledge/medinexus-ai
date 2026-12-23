import time
from collections.abc import Callable, Iterator

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from .. import prompts
from ..adapters import ContentSafety, KnowledgeClient, LanguageModel
from ..config import Settings
from ..schemas import Outcome, TraceStep
from .knowledge import KnowledgeAgent
from .orchestrator import OrchestratorAgent
from .state import AgentContext, AgentState
from .verification import VerificationAgent

BLOCKED = "I can't help with that request. Ask a question about a guideline, policy or procedure."
INSUFFICIENT = {
    "no_matching_document": "I couldn't find an approved, current document that covers this and that you can access.",
    "documents_do_not_answer": "I found related documents, but they don't answer this question.",
    "answer_not_verified": "I found related documents, but I couldn't confirm an answer against them.",
}
INSUFFICIENT_NEXT_STEP = (
    " The question was recorded as a knowledge gap. Ask the responsible department if it is urgent."
)


class AgentGraph:
    def __init__(self, settings: Settings, model: LanguageModel, knowledge: KnowledgeClient, safety: ContentSafety):
        self._safety = safety
        self.model_name = model.name
        orchestrator = OrchestratorAgent(model)
        knowledge_agent = KnowledgeAgent(knowledge, model, safety, settings.retrieval_top_k)
        verification = VerificationAgent(model, settings.max_draft_attempts)

        graph = StateGraph(AgentState, context_schema=AgentContext)
        graph.add_node("screening", traced("screening", self._screen, _describe_screening))
        graph.add_node("orchestrator", traced("orchestrator", orchestrator, _describe_routing))
        graph.add_node("knowledge", traced("knowledge", knowledge_agent, _describe_retrieval))
        graph.add_node("verification", traced("verification", verification, _describe_verification))
        graph.add_node("finalize", traced("finalize", self._finalize, lambda state, update: ("Finished", {})))
        graph.add_edge(START, "screening")
        graph.add_conditional_edges("screening", _after_screening, ["orchestrator", "finalize"])
        graph.add_conditional_edges("orchestrator", OrchestratorAgent.route, ["knowledge", "finalize"])
        graph.add_conditional_edges("knowledge", KnowledgeAgent.route, ["verification", "finalize"])
        graph.add_conditional_edges("verification", VerificationAgent.route, ["knowledge", "finalize"])
        graph.add_edge("finalize", END)
        self._graph = graph.compile()

    def run(self, question: str, history: list[dict], user_token: str) -> Iterator[tuple[TraceStep | None, AgentState]]:
        """Yields each step as it finishes, then the final state."""
        state: AgentState = {}
        steps_seen = 0
        for state in self._graph.stream(
            {"question": question, "history": history, "trace": []},
            context={"user_token": user_token},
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
        if state["outcome"] == Outcome.INSUFFICIENT_EVIDENCE:
            return {"answer": INSUFFICIENT[state["gap_reason"]] + INSUFFICIENT_NEXT_STEP, "citations": []}
        if state["outcome"] == Outcome.ANSWERED and not self._safety.screen_answer(state["answer"]).allowed:
            return {"outcome": Outcome.BLOCKED, "answer": BLOCKED, "citations": [], "notices": []}
        return {}


def _after_screening(state: AgentState) -> str:
    return "finalize" if "outcome" in state else "orchestrator"


def traced(agent: str, node: Callable, describe: Callable[[AgentState, AgentState], tuple[str, dict]]) -> Callable:
    """Adds the agent's name, decision and duration to the shared trace."""
    needs_runtime = agent == "knowledge"

    def run(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
        started = time.perf_counter()
        update = node(state, runtime) if needs_runtime else node(state)
        action, details = describe(state, update)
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


def _describe_verification(state: AgentState, update: AgentState) -> tuple[str, dict]:
    if update["problems"]:
        return "Refused the draft", {"problems": update["problems"]}
    return "Confirmed every statement", {"sources": len(update["citations"])}
