from dataclasses import dataclass

from langgraph.runtime import Runtime

from medinexus_shared.schemas import ApiError

from ..adapters import LanguageModel, WorkflowClient
from ..adapters.workflow_client import CasePath
from ..schemas import Action, Outcome
from .state import AgentContext, AgentState

STATUS_TEXT = {
    "draft": "a draft that hasn't been submitted",
    "submitting": "being submitted",
    "pending": "waiting for the payer's decision",
    "needs_information": "waiting for more information from you",
    "approved": "approved by the payer",
    "denied": "denied by the payer",
}


@dataclass(frozen=True)
class WorkflowKind:
    path: CasePath
    label: str
    action: str
    required: dict[str, str]
    policy_question: str
    example: str


CLAIMS = WorkflowKind(
    path="claims",
    label="claim",
    action="submit_claim",
    required={
        "member_reference": "the synthetic member reference",
        "service_code": "the five-character service code",
        "description": "what the service was",
        "amount": "the amount in dollars",
        "date_of_service": "the date of service",
    },
    policy_question="What must be checked before a claim submission?",
    example="Start a claim for member TEST-1234, code 72148, for a lumbar spine MRI on 2026-12-01, $800",
)
AUTHORIZATIONS = WorkflowKind(
    path="authorizations",
    label="prior authorization request",
    action="submit_authorization",
    required={
        "member_reference": "the synthetic member reference",
        "service_code": "the five-character service code",
        "description": "what service is requested",
    },
    policy_question="What must a prior authorization request for {description} include?",
    example=(
        "Start a prior authorization for member TEST-1234, code 72148, for a lumbar spine MRI, "
        "because back pain continues after six weeks of conservative treatment"
    ),
)


class WorkflowAgent:
    """The Claims agent and the Authorization agent. They prepare and track cases.

    They can't submit one. The user gets a button for that, and the Workflow Service checks the user's role.
    """

    def __init__(self, kind: WorkflowKind, workflow: WorkflowClient, model: LanguageModel):
        self._kind = kind
        self._workflow = workflow
        self._model = model

    def __call__(self, state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
        token = runtime.context["user_token"]
        request = self._model.read_case(self._kind.path, state["standalone_question"])
        try:
            if request.action == "start":
                return self._start(request.fields, token, runtime.context.get("conversation_id"))
            return self._track(request.number, token)
        except ApiError as exc:
            if exc.status_code == 403:
                answer = f"Your role doesn't allow you to work on a {self._kind.label}. I can answer policy questions."
                return {"outcome": Outcome.NOT_PERMITTED, "answer": answer}
            if exc.status_code == 422:
                answer = f"The {self._kind.label} wasn't created, because some details aren't valid. {self._example()}"
                return {"outcome": Outcome.NEEDS_INFORMATION, "answer": answer}
            raise

    def _start(self, fields: dict, token: str, conversation_id: str | None) -> AgentState:
        missing = [text for name, text in self._kind.required.items() if not fields.get(name)]
        if missing:
            wanted = missing[0] if len(missing) == 1 else f"{', '.join(missing[:-1])} and {missing[-1]}"
            answer = f"To start a {self._kind.label}, I still need {wanted}. {self._example()}"
            return {"outcome": Outcome.NEEDS_INFORMATION, "answer": answer}
        case = self._workflow.create_draft(self._kind.path, {**fields, "conversation_id": conversation_id}, token)
        answer = (
            f"I created {self._kind.label} {case['number']} as a draft for {case['description']}, code "
            f"{case['service_code']}, member {case['member_reference']}{_details(case)}. Nothing has been sent to the "
            "payer. Check the details, then submit it yourself."
        )
        return {
            "case_answer": answer,
            "actions": [self._submit_action(case)],
            # Hand over to the Knowledge agent, which adds what the approved policy asks for.
            "standalone_question": self._kind.policy_question.format(description=case["description"]),
        }

    def _track(self, number: str | None, token: str) -> AgentState:
        cases = self._workflow.find(self._kind.path, number, token)
        if not cases:
            missing = f"There is no {self._kind.label} {number}." if number else f"There is no {self._kind.label} yet."
            return {"outcome": Outcome.NOT_FOUND, "answer": missing}
        if number and cases[0]["status"] == "pending":
            cases = [self._workflow.refresh(self._kind.path, cases[0]["id"], token)]
        lines = [_status(case) for case in cases]
        if number:
            return {
                "outcome": Outcome.COMPLETED,
                "answer": lines[0],
                "actions": [self._submit_action(cases[0])] if cases[0]["status"] == "draft" else [],
            }
        heading = "These are the newest entries. Ask for one by its number to get the payer's latest answer."
        return {"outcome": Outcome.COMPLETED, "answer": "\n".join([heading, *(f"• {line}" for line in lines)])}

    def _submit_action(self, case: dict) -> Action:
        return Action(
            type=self._kind.action, case_id=case["id"], number=case["number"], label=f"Submit {case['number']} to payer"
        )

    def _example(self) -> str:
        return f'Write it in one message, for example: "{self._kind.example}".'


def _details(case: dict) -> str:
    parts = []
    if "amount" in case:
        parts.append(f"{case['amount']} dollars, service on {case['date_of_service']}")
    if case.get("urgent"):
        parts.append("marked urgent")
    return "".join(f", {part}" for part in parts)


def _status(case: dict) -> str:
    reason = f" {case['status_reason']}" if case["status_reason"] else ""
    return f"{case['number']} ({case['description']}) is {STATUS_TEXT[case['status']]}.{reason}"
