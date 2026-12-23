import pytest
from helpers import hit

from app.agents.verification import check_statement, conflict_notices, review_notices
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
