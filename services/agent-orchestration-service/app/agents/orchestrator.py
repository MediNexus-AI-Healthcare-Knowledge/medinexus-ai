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

NOT_AVAILABLE = {
    Intent.DOCUMENT: "Finding documents from the chat isn't available yet. Use the Documents page instead.",
    Intent.RESEARCH: "Searching published research isn't available yet. I can answer from approved internal documents.",
    Intent.CLAIMS: "Working on a claim isn't available yet. I can answer questions about claims policy.",
    Intent.AUTHORIZATION: (
        "Working on a prior authorization request isn't available yet. "
        "I can answer questions about prior authorization policy."
    ),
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
        elif intent in NOT_AVAILABLE:
            update |= {"outcome": Outcome.NOT_AVAILABLE, "answer": NOT_AVAILABLE[intent]}
        return update

    @staticmethod
    def route(state: AgentState) -> str:
        return "finalize" if "outcome" in state else "knowledge"
