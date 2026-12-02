"""Read one attachment (issue 11.2): its text layer, then the identifiers in it.

``read(data, fmt)`` never raises. A file that can't be read is ``not_read`` with the
reason, so every document check that needs it is "not applicable", never a silent pass.
Only the identifiers, numbers and metadata are kept; the text is dropped here.
"""

import time
from dataclasses import dataclass, field

from . import extract, sniff, text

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
        return Reading(NOT_READ, "image: no text layer (needs OCR)")
    try:
        content, metadata, pages = text.read_pdf(data)
    except text.Unreadable as exc:
        return Reading(NOT_READ, str(exc), source=TEXT_LAYER, engine=text.ENGINE)
    if not content.strip():
        return Reading(NOT_READ, "no text layer (a scan; needs OCR)", source=TEXT_LAYER, engine=text.ENGINE,
                       pages=pages, metadata=metadata)
    return from_text(content, source=TEXT_LAYER, engine=text.ENGINE, pages=pages, metadata=metadata)
