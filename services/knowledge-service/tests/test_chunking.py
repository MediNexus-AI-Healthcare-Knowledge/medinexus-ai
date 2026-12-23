from pathlib import Path

import pytest

from app.chunking import chunk_pages, split_sentences
from medinexus_shared.schemas import ExtractedPage


def page(text, number=1):
    return ExtractedPage(page_number=number, text=text)


def test_sections_and_pages_are_kept():
    chunks = chunk_pages(
        [page("1. Purpose\nWhy we do this.\n2. Steps\nFirst step."), page("Second step.\nPage 2 of 2", 2)], 1000
    )
    assert [(c.section, c.text, c.page_start, c.page_end) for c in chunks] == [
        ("1. Purpose", "Why we do this.", 1, 1),
        ("2. Steps", "First step. Second step.", 1, 2),
    ]


def test_long_section_is_split_at_sentences_with_overlap():
    sentences = [f"Sentence number {i} is about this long." for i in range(20)]
    chunks = chunk_pages([page(" ".join(sentences))], 200)
    assert all(len(c.text) <= 200 for c in chunks)
    assert all(c.text.endswith(".") for c in chunks)
    joined = " ".join(c.text for c in chunks)
    assert all(s in joined for s in sentences)
    assert split_sentences(chunks[1].text)[0] == split_sentences(chunks[0].text)[-1]


def test_text_without_sentence_ends_is_still_split():
    chunks = chunk_pages([page("word " * 500 + "x" * 450)], 200)
    assert max(len(c.text) for c in chunks) <= 200


def test_running_footers_are_removed():
    pages = [page(f"Body text {i} is here.\nConfidential footer", i) for i in range(1, 5)]
    assert "Confidential" not in " ".join(c.text for c in chunk_pages(pages, 1000))


def test_numbered_steps_are_not_headings():
    chunks = chunk_pages([page("1. Wash hands with soap.\n2. Dry hands with a towel.")], 1000)
    assert len(chunks) == 1
    assert chunks[0].section is None


@pytest.mark.parametrize("text", ["See Dr. Smith first.", "Use e.g. Alcohol rub."])
def test_abbreviations_do_not_end_sentences(text):
    assert split_sentences(text) == [text]


def test_empty_document_has_no_chunks():
    assert chunk_pages([page("\n \n3\n")], 1000) == []


def test_sample_pdf():
    from pypdf import PdfReader

    reader = PdfReader(Path(__file__).parents[3] / "samples" / "sepsis-sop-v2.pdf")
    pages = [page(p.extract_text(), i) for i, p in enumerate(reader.pages, 1)]
    chunks = {c.section: c for c in chunk_pages(pages, 1000)}
    assert "within 15 minutes of a positive screen" in chunks["3. Escalation"].text
    assert chunks["3. Escalation"].page_end == 1
    assert chunks["4. Sample collection"].page_start == 2
    assert not any("Synthetic sample" in c.text for c in chunks.values())
