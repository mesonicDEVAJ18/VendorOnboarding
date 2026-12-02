"""The PDF text layer with pypdf (issue 11.2), plus the file's metadata.

The text stays in memory: the caller extracts the fields it needs and drops it.
"""

import io
import logging

import pypdf

logger = logging.getLogger(__name__)

MAX_PAGES = 10  # certificates and letters are a page or two; a long statement needs only its header
ENGINE = f"pypdf {pypdf.__version__}"


class Unreadable(Exception):
    """The PDF can't be opened (broken, or encrypted with a password)."""


def _date(value) -> str:
    """A PDF date ("D:20240131120000+05'30'") as an ISO date, or the raw string."""
    try:
        from pypdf._utils import parse_iso8824_date  # noqa: PLC0415 (private but stable since 3.x)
        return parse_iso8824_date(value).isoformat()
    except Exception:  # noqa: BLE001 - metadata is informative only
        return str(value or "")[:40]


def read_pdf(data: bytes) -> tuple[str, dict, int]:
    """(text of the first MAX_PAGES pages, metadata, page count). Raises Unreadable."""
    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                if not reader.decrypt(""):
                    raise Unreadable("encrypted with a password")
            except Exception as exc:  # noqa: BLE001
                raise Unreadable("encrypted with a password") from exc
        pages = len(reader.pages)
        parts = []
        for page in reader.pages[:MAX_PAGES]:
            try:
                parts.append(page.extract_text() or "")
            except Exception as exc:  # noqa: BLE001 - one bad page shouldn't lose the rest
                logger.info("pypdf could not read a page: %s", exc)
        info = reader.metadata or {}
        metadata = {
            "producer": str(info.get("/Producer") or "")[:200],
            "creator": str(info.get("/Creator") or "")[:200],
            "created": _date(info.get("/CreationDate")) if info.get("/CreationDate") else "",
            "modified": _date(info.get("/ModDate")) if info.get("/ModDate") else "",
            "pages": pages,
        }
        return "\n".join(parts), metadata, pages
    except Unreadable:
        raise
    except Exception as exc:  # noqa: BLE001 - pypdf raises many types for broken files
        raise Unreadable(f"not a readable PDF ({type(exc).__name__})") from exc
