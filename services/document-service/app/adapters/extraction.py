import io
from typing import Protocol

from medinexus_shared.schemas import ExtractedPage

from ..config import Settings

MIN_CHARACTERS_PER_PAGE = 20


class ExtractionError(Exception):
    """The file itself is the problem, so trying again won't help. The message is shown to the user."""


class TextExtractor(Protocol):
    def extract(self, data: bytes, content_type: str) -> list[ExtractedPage]: ...


def _plain_text(data: bytes) -> list[ExtractedPage]:
    return [ExtractedPage(page_number=1, text=data.decode("utf-8-sig"))]


class LocalExtractor:
    """Reads the text layer of a PDF. It has no OCR, so a scanned file is refused rather than half read."""

    def extract(self, data: bytes, content_type: str) -> list[ExtractedPage]:
        if content_type != "application/pdf":
            return _plain_text(data)

        from pypdf import PdfReader
        from pypdf.errors import PyPdfError

        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise ExtractionError("The PDF is password protected. Upload an unlocked copy.")
            pages = [ExtractedPage(page_number=i, text=p.extract_text() or "") for i, p in enumerate(reader.pages, 1)]
        except (PyPdfError, ValueError, KeyError) as exc:
            raise ExtractionError("The PDF is damaged and can't be read.") from exc

        scanned = [str(p.page_number) for p in pages if len(p.text.strip()) < MIN_CHARACTERS_PER_PAGE]
        if len(scanned) == len(pages):
            raise ExtractionError("The PDF is a scan. Reading it needs Azure Document Intelligence.")
        return pages


class DocumentIntelligenceExtractor:
    """Azure Document Intelligence. The layout model returns text for digital and scanned pages."""

    def __init__(self, settings: Settings):
        from azure.ai.documentintelligence import DocumentIntelligenceClient
        from azure.core.credentials import AzureKeyCredential
        from azure.identity import DefaultAzureCredential

        key = settings.document_intelligence_key
        credential = AzureKeyCredential(key.get_secret_value()) if key else DefaultAzureCredential()
        self._client = DocumentIntelligenceClient(settings.document_intelligence_endpoint, credential)

    def extract(self, data: bytes, content_type: str) -> list[ExtractedPage]:
        if content_type != "application/pdf":
            return _plain_text(data)

        from azure.core.exceptions import HttpResponseError

        try:
            result = self._client.begin_analyze_document(
                "prebuilt-layout", io.BytesIO(data), content_type="application/octet-stream"
            ).result()
        except HttpResponseError as exc:
            if exc.status_code == 400:
                raise ExtractionError("Document Intelligence can't read this file.") from exc
            raise
        return [
            ExtractedPage(page_number=page.page_number, text="\n".join(line.content for line in page.lines or []))
            for page in result.pages
        ]


def build_extractor(settings: Settings) -> TextExtractor:
    return DocumentIntelligenceExtractor(settings) if settings.extraction_provider == "azure" else LocalExtractor()
