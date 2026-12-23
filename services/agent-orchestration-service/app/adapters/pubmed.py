"""PubMed through the NCBI E-utilities.

PubMed is public, so only search words may be sent, never a user's question.
"""

import logging
import threading
import time
from datetime import date
from xml.etree.ElementTree import Element

import httpx
from defusedxml import ElementTree
from pydantic import SecretStr

from medinexus_shared.schemas import ApiError, SearchHit
from medinexus_shared.utilities.telemetry import SpanKind, span

logger = logging.getLogger(__name__)
MAX_ABSTRACT = 4000
ATTEMPTS = 3
MONTHS = {
    m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)
}


class Passage(SearchHit):
    """A passage that can come from outside the organization."""

    source_type: str = "document"
    url: str | None = None
    publication: str | None = None


class PubMedClient:
    def __init__(
        self,
        base_url: str,
        api_key: SecretStr | None,
        max_results: int,
        transport: httpx.BaseTransport | None = None,
        retry_wait: float = 1.0,
    ):
        # Without an own transport, httpx uses the network proxy that the computer is set up with.
        self._http = httpx.Client(base_url=base_url, timeout=20, transport=transport)
        self._retry_wait = retry_wait
        self._key = api_key
        self._max_results = max_results
        # NCBI allows 3 requests per second without a key and 10 with one.
        self._gap = 0.11 if api_key else 0.35
        self._lock = threading.Lock()
        self._last = 0.0

    def search(self, words: list[str]) -> list[Passage]:
        term = " AND ".join(words) + " AND hasabstract"
        found = self._get("/esearch.fcgi", term=term, retmax=self._max_results, sort="relevance", retmode="json")
        ids = found.json().get("esearchresult", {}).get("idlist", [])
        if not ids:
            return []
        return parse_articles(self._get("/efetch.fcgi", id=",".join(ids), rettype="abstract", retmode="xml").content)

    def _get(self, path: str, **params) -> httpx.Response:
        params |= {"db": "pubmed", "tool": "medinexus"}
        with span(f"PubMed {path}", SpanKind.CLIENT):
            return self._send(path, params)

    def _send(self, path: str, params: dict) -> httpx.Response:
        if self._key:
            params["api_key"] = self._key.get_secret_value()
        for attempt in range(1, ATTEMPTS + 1):
            with self._lock:
                time.sleep(max(0.0, self._last + self._gap - time.monotonic()))
                self._last = time.monotonic()
            # The address in an error message can hold the API key, so only the kind of error is logged.
            try:
                response = self._http.get(path, params=params)
            except httpx.TransportError as exc:
                reason = type(exc).__name__
            else:
                if response.is_success:
                    return response
                reason = f"HTTP {response.status_code}"
                if response.status_code != 429 and response.status_code < 500:
                    break
            if attempt < ATTEMPTS:
                # NCBI counts requests per address, so other programs on the same network can use up the limit.
                time.sleep(self._retry_wait * attempt)
        logger.error("PubMed call failed", extra={"reason": reason})
        raise ApiError(503, "pubmed_unavailable", "PubMed can't be reached right now. Try again soon.")

    def close(self) -> None:
        self._http.close()


def parse_articles(xml: bytes) -> list[Passage]:
    passages = []
    for article in ElementTree.fromstring(xml).iter("PubmedArticle"):
        pmid = article.findtext("./MedlineCitation/PMID", "")
        # Text can hold nested tags such as <i>, so all of it has to be joined.
        parts = [_text(part) for part in article.iterfind(".//Abstract/AbstractText")]
        abstract = " ".join(part for part in parts if part)
        if not pmid or not abstract:
            continue
        if len(abstract) > MAX_ABSTRACT:
            abstract = abstract[:MAX_ABSTRACT].rsplit(". ", 1)[0] + "."
        published = _published(article.find(".//JournalIssue/PubDate"))
        passages.append(
            Passage(
                chunk_id=f"pubmed-{pmid}",
                document_id=f"PMID {pmid}",
                version_id=pmid,
                version_number=1,
                title=_text(article.find(".//ArticleTitle")) or f"PMID {pmid}",
                category="pubmed_abstract",
                department="PubMed",
                page_start=1,
                page_end=1,
                content=abstract,
                effective_date=published or date(1, 1, 1),
                score=0,
                source_type="research",
                url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                publication=_publication(article, published),
            )
        )
    return passages


def _text(element: Element | None) -> str:
    return " ".join("".join(element.itertext()).split()) if element is not None else ""


def _published(element: Element | None) -> date | None:
    if element is None:
        return None
    year = element.findtext("Year") or element.findtext("MedlineDate", "")[:4]
    if not year.isdigit():
        return None
    month = element.findtext("Month", "1")
    return date(int(year), int(month) if month.isdigit() else MONTHS.get(month[:3], 1), 1)


def _publication(article: Element, published: date | None) -> str:
    names = [name.text for name in article.iterfind(".//AuthorList/Author/LastName") if name.text]
    authors = f"{names[0]} et al." if len(names) > 1 else "".join(names)
    journal = article.findtext(".//Journal/ISOAbbreviation") or article.findtext(".//Journal/Title", "")
    return ", ".join(part for part in (authors, journal, str(published.year) if published else "") if part)
