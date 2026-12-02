"""Read one attachment: its PDF text layer (issue 11.2), or OCR for scans and photos (11.3),
then the identifiers in it.

``read(data, fmt)`` never raises. A file that can't be read is ``not_read`` with the
reason, so every document check that needs it is "not applicable", never a silent pass.
Only the identifiers, numbers and metadata are kept; the text is dropped here.
"""

import time
from dataclasses import dataclass, field

from . import extract, ocr, sniff, text

READ, NOT_READ = "read", "not_read"
TEXT_LAYER, OCR = "text_layer", "ocr"


@dataclass
class Reading:
    status: str
    reason: str = ""
    source: str = ""
    engine: str = ""
    pages: int = 0
    metadata: dict = field(default_factory=dict)
    fields: dict = field(default_factory=dict)
    identifiers: list[str] = field(default_factory=list)
    duration_ms: int = 0

    @property
    def is_read(self) -> bool:
        return self.status == READ


def from_text(content: str, **kwargs) -> Reading:
    """A Reading of ``content`` (shared by the text layer and OCR)."""
    ids = extract.identifiers(content)
    return Reading(status=READ, fields={"ids": ids, "numbers": extract.numbers(content)},
                   identifiers=extract.flatten(ids), **kwargs)


def read(data: bytes, fmt: str | None = None) -> Reading:
    started = time.perf_counter()
    reading = _read(data, sniff.file_format(data) if fmt is None else fmt)
    reading.duration_ms = round((time.perf_counter() - started) * 1000)
    return reading


def _read(data: bytes, fmt: str) -> Reading:
    if not data:
        return Reading(NOT_READ, "empty file")
    if fmt not in sniff.FORMATS:
        return Reading(NOT_READ, "not a PDF, JPEG or PNG")
    if fmt != sniff.PDF:
        return _ocr(data, fmt, {})
    try:
        content, metadata, pages = text.read_pdf(data)
    except text.Unreadable as exc:
        return Reading(NOT_READ, str(exc), source=TEXT_LAYER, engine=text.ENGINE)
    if not content.strip():
        return _ocr(data, fmt, metadata)  # a scanned PDF: no text layer
    return from_text(content, source=TEXT_LAYER, engine=text.ENGINE, pages=pages, metadata=metadata)


def _ocr(data: bytes, fmt: str, metadata: dict) -> Reading:
    """Tesseract (11.3). Anything that stops it (not installed, timeout, nothing legible) is "not read"."""
    engine = ocr.version()
    try:
        content, pages = ocr.read_text(data, fmt)
    except ocr.OcrError as exc:
        return Reading(NOT_READ, str(exc), source=OCR, engine=engine, metadata=metadata)
    if len(content.strip()) < 3:
        return Reading(NOT_READ, "no legible text (blank, blurry or handwritten)", source=OCR, engine=engine,
                       pages=pages, metadata=metadata)
    return from_text(content, source=OCR, engine=engine, pages=pages, metadata=metadata)
