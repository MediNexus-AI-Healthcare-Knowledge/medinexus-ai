import pytest
from helpers import hit

from app.agents.verification import check_statement, conflict_notices, review_notices, without_remarks
from app.text import split_sentences

PASSAGES = [
    hit("Call the rapid response team within 15 minutes of a positive screen."),
    hit("Clean hands before touching a patient.", "Hand Hygiene", "d2"),
]


@pytest.mark.parametrize(
    "statement",
    [
        "Call the rapid response team within 15 minutes of a positive screen. [1]",
        "The rapid response team must be called within fifteen minutes [1].",
        "Clean hands before touching a patient, and call the rapid response team within 15 minutes [1][2].",
    ],
)
def test_supported_statements(statement):
    assert check_statement(statement, PASSAGES) is None


@pytest.mark.parametrize(
    ("statement", "problem"),
    [
        ("Call the rapid response team within 15 minutes.", "No source is cited"),
        ("Call the rapid response team within 15 minutes [7].", "does not exist"),
        ("Call the rapid response team within 15 minutes [0].", "does not exist"),
        ("Call the rapid response team within 30 minutes [1].", "does not contain 30"),
        ("Call the rapid response team within 15 minutes [2].", "does not contain 15"),
        ("Give broad-spectrum antibiotics and intravenous fluids immediately [1].", "does not appear to say"),
    ],
)
def test_unsupported_statements(statement, problem):
    assert problem in check_statement(statement, PASSAGES)


def test_version_of_the_cited_document_is_not_a_fact():
    passages = [hit("Call the rapid response team within 15 minutes of a positive screen.", version_number=2)]
    assert check_statement("Version 2 says to call the rapid response team within 15 minutes [1].", passages) is None
    assert "does not contain 2" in check_statement("Call the rapid response team within 2 minutes [1].", passages)
    assert "does not contain 3" in check_statement("Version 3 says to call the rapid response team [1].", passages)


@pytest.mark.parametrize(
    "remark",
    [
        # Written by a real model on 2026-12-23.
        "The sources disagree.",
        "These sources disagree. [1][2]",
        "The times differ between these sources [1][2].",
        "However, the two documents are inconsistent.",
    ],
)
def test_remark_about_disagreement_is_taken_out(remark):
    fact = "Call the rapid response team within 15 minutes of a positive screen [1]."
    assert without_remarks(f"{remark} {fact}", PASSAGES) == fact
    assert without_remarks(f"{fact}\n{remark}", PASSAGES) == fact


@pytest.mark.parametrize(
    "draft",
    [
        "The sources disagree.",
        "The sources differ, so wait 45 minutes before calling [1].",
        "Give antibiotics immediately [1].",
        "Because the guidelines conflict, give broad-spectrum antibiotics and fluids immediately to every patient [1].",
    ],
)
def test_other_unsupported_statements_stay_and_are_refused(draft):
    assert without_remarks(draft, PASSAGES) == draft
    assert check_statement(draft, PASSAGES)


def test_policy_about_conflicts_is_kept():
    policy = [hit("Report a conflict between policies to the quality office.")]
    draft = "Report a conflict between policies to the quality office [1]."
    assert without_remarks(draft, policy) == draft


def test_citations_stay_with_their_sentence():
    text = "First fact. [1] Second fact [2]. Third fact.[1][2]\nFourth e.g. Fact [1]."
    assert split_sentences(text) == [
        "First fact. [1]",
        "Second fact [2].",
        "Third fact.[1][2]",
        "Fourth e.g. Fact [1].",
    ]


def test_conflicting_figures_are_reported():
    other = hit("Call the rapid response team within 20 minutes of a positive screen.", "Quick Reference", "d3")
    assert conflict_notices([PASSAGES[0]], [*PASSAGES, other]) == [
        '"Quick Reference" and "Sepsis SOP" give different figures. Confirm which one applies.'
    ]


def test_no_conflict_within_a_document_or_between_different_topics():
    same_document = hit("Call the rapid response team within 20 minutes of a positive screen.")
    unrelated = hit("Submit clean claims within 90 days of the date of service.", "Claims", "d4")
    assert conflict_notices([PASSAGES[0]], [PASSAGES[0], same_document, unrelated]) == []


def test_review_notice():
    overdue = hit("text", review_overdue=True, review_date="2025-06-01")
    assert review_notices([overdue, PASSAGES[0]]) == [
        '"Sepsis SOP" was due for review on 2025-06-01. Check that it is still correct.'
    ]
