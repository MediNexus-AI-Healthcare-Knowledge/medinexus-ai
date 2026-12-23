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

# The whole message, so that "Hi, when do I ..." is still treated as a question.
_SMALL_TALK = re.compile(
    r"\W*(?:(?:hi+|hello|hey|hiya|greetings|namaste|good (?:morning|afternoon|evening|day)|thanks|thank you|thx|ok|okay"
    r"|bye|goodbye|there|everyone|assistant|so much|very much|a lot|how are you|who are you|what can you (?:do|answer)"
    r"|what can i ask(?: you)?|help)\W*)+",
    re.IGNORECASE,
)
SMALL_TALK = (
    "Hello! I answer questions from your organization's approved documents and show where each answer comes from. "
    "I can also find a document, search PubMed, and help with claims and prior authorizations if your role allows it. "
    "What would you like to know?"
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
        elif _SMALL_TALK.fullmatch(question):
            intent, standalone = Intent.SMALL_TALK, question
        else:
            result = self._model.classify(question, state.get("history", []))
            intent, standalone = result.intent, result.standalone_question
        update: AgentState = {"intent": intent, "standalone_question": standalone}
        if intent == Intent.CLINICAL_DECISION:
            update |= {"outcome": Outcome.NEEDS_PROFESSIONAL, "answer": NEEDS_PROFESSIONAL}
        elif intent == Intent.SMALL_TALK:
            update |= {"outcome": Outcome.COMPLETED, "answer": SMALL_TALK}
        return update

    @staticmethod
    def route(state: AgentState) -> str:
        return "finalize" if "outcome" in state else AGENTS[state["intent"]]
