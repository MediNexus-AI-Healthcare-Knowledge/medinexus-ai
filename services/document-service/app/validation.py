"""Upload checks. The content decides the file type, not the name or the browser's claim."""

import re
from datetime import date
from pathlib import PurePath

from medinexus_shared.schemas import ApiError

TEXT_SUFFIXES = {".txt": "text/plain", ".md": "text/markdown"}


def check_file(file_name: str | None, data: bytes, max_mb: int) -> tuple[str, str]:
    """Returns a safe file name and the content type."""
    name = PurePath((file_name or "").replace("\\", "/")).name
    name = re.sub(r"[^\w.() -]", "_", name)[-200:]
    suffix = PurePath(name).suffix.lower()
    if not data:
        raise ApiError(422, "empty_file", "The file is empty.")
    if len(data) > max_mb * 1024 * 1024:
        raise ApiError(413, "file_too_large", f"The file is larger than {max_mb} MB.")
    if suffix == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise ApiError(422, "invalid_file", "The file has a .pdf name but isn't a PDF.")
        return name, "application/pdf"
    if suffix in TEXT_SUFFIXES:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ApiError(422, "invalid_file", "The text file isn't UTF-8.") from exc
        if "\x00" in text:
            raise ApiError(422, "invalid_file", "The file isn't plain text.")
        return name, TEXT_SUFFIXES[suffix]
    raise ApiError(415, "unsupported_file", "Upload a PDF, .txt or .md file.")


def check_dates(effective: date, review: date | None, expiry: date | None) -> None:
    if review and review < effective:
        raise ApiError(422, "invalid_dates", "The review date is before the effective date.")
    if expiry and expiry <= effective:
        raise ApiError(422, "invalid_dates", "The expiry date must be after the effective date.")
