"""Cleans extracted text and splits it into chunks that keep their section title and page numbers."""

import re
from collections import Counter
from dataclasses import dataclass, field

from medinexus_shared.schemas import ExtractedPage

_NUMBERED_HEADING = re.compile(r"^\d+(?:\.\d+)*[.)]?\s+[A-Z][^.!?;:]{2,80}$")
_MARKDOWN_HEADING = re.compile(r"^#{1,6}\s+(.{2,100})$")
_CAPITALS_HEADING = re.compile(r"^[A-Z][A-Z0-9 ,/&()-]{5,80}$")
_PAGE_NUMBER = re.compile(r"^(?:page\s+)?\d+(?:\s*(?:of|/)\s*\d+)?$", re.IGNORECASE)
_BULLET = re.compile(r"^(?:[-*•‣▪]|\(?[a-z0-9]{1,2}[.)])\s+", re.IGNORECASE)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")
_ABBREVIATION = re.compile(r"(?:\b(?:e\.g|i\.e|etc|vs|Dr|Mr|Ms|Mrs|No|Fig|approx|al)\.|\b[A-Z]\.)$")


@dataclass
class Chunk:
    text: str
    section: str | None
    page_start: int
    page_end: int


@dataclass
class _Section:
    title: str | None
    sentences: list[tuple[str, int]] = field(default_factory=list)


def split_sentences(text: str) -> list[str]:
    sentences: list[str] = []
    for part in _SENTENCE_END.split(text.strip()):
        if sentences and _ABBREVIATION.search(sentences[-1]):
            sentences[-1] += " " + part
        elif part:
            sentences.append(part)
    return sentences


def _heading(line: str) -> str | None:
    if match := _MARKDOWN_HEADING.match(line):
        return match.group(1).strip()
    if _NUMBERED_HEADING.match(line) or _CAPITALS_HEADING.match(line):
        return line
    return None


def _clean_pages(pages: list[ExtractedPage]) -> list[tuple[int, list[str]]]:
    cleaned = []
    for page in pages:
        text = page.text.replace("\x00", "").replace("\u00ad", "").replace("\u00a0", " ")
        text = re.sub(r"(\w)-\n(?=[a-z])", r"\1-", text)
        cleaned.append((page.page_number, [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]))

    # A line at the top or bottom of most pages is a running header or footer.
    edges = Counter()
    for _, lines in cleaned:
        filled = [line for line in lines if line]
        edges.update({*filled[:1], *filled[-1:]})
    repeated = {line for line, count in edges.items() if len(cleaned) >= 3 and count > len(cleaned) / 2}
    return [
        (number, ["" if line in repeated or _PAGE_NUMBER.match(line) else line for line in lines])
        for number, lines in cleaned
    ]


def _sections(pages: list[ExtractedPage]) -> list[_Section]:
    sections = [_Section(title=None)]
    paragraph: list[str] = []
    paragraph_page = 1

    def flush():
        if paragraph:
            sections[-1].sentences += [(s, paragraph_page) for s in split_sentences(" ".join(paragraph))]
            paragraph.clear()

    for number, lines in _clean_pages(pages):
        for line in lines:
            title = _heading(line)
            if title:
                flush()
                sections.append(_Section(title=title))
            elif not line:
                flush()
            else:
                if _BULLET.match(line):
                    flush()
                if not paragraph:
                    paragraph_page = number
                paragraph.append(line)
        # A sentence can run on to the next page, so only a finished paragraph ends here.
        if paragraph and paragraph[-1].endswith((".", "!", "?", ":")):
            flush()
    flush()
    return [s for s in sections if s.sentences]


def _split_long(sentence: str, limit: int) -> list[str]:
    """Break text with no sentence ends, such as a flattened table, at spaces."""
    parts = []
    while len(sentence) > limit:
        cut = sentence.rfind(" ", 1, limit)
        cut = cut if cut > 0 else limit
        parts.append(sentence[:cut])
        sentence = sentence[cut:].lstrip()
    return [*parts, sentence] if sentence else parts


def chunk_pages(pages: list[ExtractedPage], max_size: int) -> list[Chunk]:
    chunks: list[Chunk] = []

    def emit(section: _Section, items: list[tuple[str, int]]):
        chunks.append(Chunk(" ".join(s for s, _ in items), section.title, items[0][1], items[-1][1]))

    for section in _sections(pages):
        pieces = [(part, page) for s, page in section.sentences for part in _split_long(s, max_size)]
        current: list[tuple[str, int]] = []
        size = 0
        for piece in pieces:
            if current and size + len(piece[0]) + 1 > max_size:
                emit(section, current)
                # Repeat the last sentence, so that a statement split by the boundary keeps its context.
                overlap = current[-1]
                keep = len(overlap[0]) + len(piece[0]) + 1 <= max_size and len(overlap[0]) <= max_size // 3
                current = [overlap] if keep else []
                size = len(overlap[0]) if keep else 0
            current.append(piece)
            size += len(piece[0]) + 1
        if current:
            emit(section, current)
    return chunks
