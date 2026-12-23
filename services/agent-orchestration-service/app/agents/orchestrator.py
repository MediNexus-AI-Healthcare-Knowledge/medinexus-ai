import re

from ..adapters import LanguageModel
from ..schemas import Intent, Outcome
from .state import AgentState

# These run before the model, so that a model mistake can't switch them off.
_PATIENT_DECISION = re.compile(
    r"\b(?:diagnose|prescribe)\b.{0,40}\b(?:him|her|them|patient|me|my)\b"
    r"|\bwhat(?:'s| is) wrong with\b.{0,30}\b(?:him|her|patient|me)\b"
    r"|\bshould (?:i|we)\b.{0,30}\b(?:prescribe|give|administer|stop|start|increase|decrease|switch)\b.{0,60}"
    r"\b(?:him|her|(?:my|this|our) patient)\b"
    r"|\b(?:what|which|how much)\b.{0,30}\b(?:dose|dosage|medicine|medication|drug|treatment)\b.{0,40}"
    r"\b(?:this|my|our) patient\b"
    r"|\bdoes (?:he|she|this patient|my patient) have\b",
    re.IGNORECASE,
)

AGENTS = {
    Intent.KNOWLEDGE: "knowledge",
    Intent.DOCUMENT: "document",
    Intent.RESEARCH: "research",
    Intent.CLAIMS: "claims",
    Intent.AUTHORIZATION: "authorization",
}
NEEDS_PROFESSIONAL = (
    "I can't diagnose, prescribe or decide treatment for a patient. A qualified clinician needs to make that decision. "
    "I can tell you what an approved guideline or policy says if you ask about it in general terms."
)


class OrchestratorAgent:
    """The supervisor. It classifies the request and decides which agent works on it."""

    def __init__(self, model: LanguageModel):
        self._model = model

    def __call__(self, state: AgentState) -> AgentState:
        question = state["question"]
        if _PATIENT_DECISION.search(question):
            intent, standalone = Intent.CLINICAL_DECISION, question
        else:
            result = self._model.classify(question, state.get("history", []))
            intent, standalone = result.intent, result.standalone_question
        update: AgentState = {"intent": intent, "standalone_question": standalone}
        if intent == Intent.CLINICAL_DECISION:
            update |= {"outcome": Outcome.NEEDS_PROFESSIONAL, "answer": NEEDS_PROFESSIONAL}
        return update

    @staticmethod
    def route(state: AgentState) -> str:
        return "finalize" if "outcome" in state else AGENTS[state["intent"]]
