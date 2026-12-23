import re
from itertools import combinations

from medinexus_shared.schemas import SearchHit

from ..adapters import LanguageModel
from ..schemas import Citation, Intent, Outcome
from ..text import CITATION, cited_numbers, content_words, numbers, split_sentences
from .state import AgentState

MIN_WORD_SUPPORT = 0.5
MIN_CONFLICT_SIMILARITY = 0.6
EXCERPT_LENGTH = 600
DISAGREEMENT = "The sources give different information. Confirm which one applies."

_SOURCES = r"\b(?:sources|documents|guidelines|policies|procedures)\b"
_DIFFER = r"\b(?:disagree|differ|conflict|contradict|(?:is|are) (?:different|inconsistent|conflicting))\b"
_ABOUT_SOURCES = re.compile(f"{_SOURCES}.*{_DIFFER}|{_DIFFER}.*{_SOURCES}", re.IGNORECASE)
_VERSION = re.compile(r"\bv(?:ersion)?\s?(\d+)\b", re.IGNORECASE)


class VerificationAgent:
    """Checks a draft against the passages it cites. Nothing reaches the user without passing."""

    def __init__(self, model: LanguageModel, max_attempts: int):
        self._model = model
        self._max_attempts = max_attempts

    def __call__(self, state: AgentState) -> AgentState:
        passages = state["passages"]
        draft = without_remarks(state["draft"], passages)
        disagree = state.get("sources_disagree", False) or draft != state["draft"]
        statements = split_sentences(draft)
        problems = [problem for s in statements if (problem := check_statement(s, passages))]
        if not problems:
            # The model's opinion can only refuse an answer. It can't rescue one that failed the checks above.
            unsupported = self._model.unsupported(statements, passages)
            problems = [f'The sources do not fully support: "{statements[i]}"' for i in unsupported]

        if problems:
            update: AgentState = {"problems": problems}
            if state["attempts"] >= self._max_attempts:
                update |= {"outcome": Outcome.INSUFFICIENT_EVIDENCE, "gap_reason": "answer_not_verified"}
            return update

        used = cited_numbers(draft)
        cited = [passages[n - 1] for n in used]
        renumber = {old: new for new, old in enumerate(used, 1)}
        answer = CITATION.sub(lambda m: f"[{renumber[int(m.group(1))]}]", draft)
        # Studies are expected to report different figures, so a difference between them is no conflict.
        conflicts = [] if state["intent"] == Intent.RESEARCH else conflict_notices(cited, passages)
        if disagree and not conflicts:
            conflicts = [DISAGREEMENT]
        return {
            "problems": [],
            "outcome": Outcome.ANSWERED,
            "answer": answer,
            "citations": [to_citation(number, hit) for number, hit in enumerate(cited, 1)],
            "notices": [*state.get("notices", []), *review_notices(cited), *conflicts],
        }

    @staticmethod
    def route(state: AgentState) -> str:
        if "outcome" in state:
            return "finalize"
        return "research" if state["intent"] == Intent.RESEARCH else "knowledge"


def without_remarks(draft: str, passages: list[SearchHit]) -> str:
    """Takes out remarks such as "The sources disagree.", which no source can support. A notice says it instead.

    Only a short sentence without figures that would be refused is taken out, so nothing unchecked can stay.
    """
    kept = draft
    for statement in split_sentences(draft):
        text = CITATION.sub("", statement)
        is_remark = _ABOUT_SOURCES.search(text) and len(text.split()) <= 12 and not re.search(r"\d", text)
        if is_remark and check_statement(statement, passages):
            kept = kept.replace(statement, "", 1)
    kept = "\n".join(" ".join(line.split()) for line in kept.splitlines() if line.strip())
    return kept if kept and kept != draft else draft


def check_statement(statement: str, passages: list[SearchHit]) -> str | None:
    """Returns the problem with a statement, or None when it passes."""
    text = CITATION.sub("", statement).strip()
    cited = cited_numbers(statement)
    if not cited:
        return f'No source is cited for: "{text}"'
    if any(not 1 <= number <= len(passages) for number in cited):
        return f'A source that does not exist is cited for: "{text}"'
    source = " ".join(
        f"{passages[n - 1].title} {passages[n - 1].section or ''} {passages[n - 1].content}" for n in cited
    )
    # "Version 2 says" names the source. The number must not count as a fact, or as support for one.
    versions = {str(passages[n - 1].version_number) for n in cited}
    facts = _VERSION.sub(lambda match: "" if match.group(1) in versions else match.group(), text)
    missing = numbers(facts) - numbers(source)
    if missing:
        return f'The cited source does not contain {", ".join(sorted(missing))}: "{text}"'
    words = content_words(text)
    if words and len(words & content_words(source)) / len(words) < MIN_WORD_SUPPORT:
        return f'The cited source does not appear to say: "{text}"'
    return None


def to_citation(number: int, hit: SearchHit) -> Citation:
    excerpt = (
        hit.content if len(hit.content) <= EXCERPT_LENGTH else hit.content[:EXCERPT_LENGTH].rsplit(" ", 1)[0] + "…"
    )
    return Citation(
        number=number,
        document_id=hit.document_id,
        version_id=hit.version_id,
        version_number=hit.version_number,
        title=hit.title,
        category=hit.category,
        section=hit.section,
        page_start=hit.page_start,
        page_end=hit.page_end,
        effective_date=hit.effective_date,
        review_overdue=hit.review_overdue,
        excerpt=excerpt,
        source_type=getattr(hit, "source_type", "document"),
        url=getattr(hit, "url", None),
        publication=getattr(hit, "publication", None),
    )


def review_notices(cited: list[SearchHit]) -> list[str]:
    overdue = {hit.title: hit.review_date for hit in cited if hit.review_overdue}
    return [f'"{title}" was due for review on {day}. Check that it is still correct.' for title, day in overdue.items()]


def conflict_notices(cited: list[SearchHit], passages: list[SearchHit]) -> list[str]:
    """Finds near-identical statements with different numbers in two documents.

    This catches conflicting limits and time periods. It can't find conflicts that are worded differently.
    """
    cited_documents = {hit.document_id for hit in cited}
    statements = [
        (hit, content_words(sentence), numbers(sentence))
        for hit in passages
        for sentence in split_sentences(hit.content)
    ]
    pairs = []
    for (a, a_words, a_numbers), (b, b_words, b_numbers) in combinations(statements, 2):
        if a.document_id == b.document_id or not {a.document_id, b.document_id} & cited_documents:
            continue
        if not (a_numbers and b_numbers) or a_numbers == b_numbers or min(len(a_words), len(b_words)) < 4:
            continue
        if len(a_words & b_words) / len(a_words | b_words) >= MIN_CONFLICT_SIMILARITY:
            pairs.append(tuple(sorted((a.title, b.title))))
    return [f'"{a}" and "{b}" give different figures. Confirm which one applies.' for a, b in dict.fromkeys(pairs)]
