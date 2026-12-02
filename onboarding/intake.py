"""Inbox intake: stage 0's input (issue 2.5, design.pdf §6 stage 0).

Vendors reply to our emails with documents attached. ``poll()`` reads new mail
through the Gmail service and processes every inbound message not yet processed:

1. Match it to a vendor by the reference in the subject (``VND-0042``).
2. Compare the sender with the invited address. Documents from anyone else are
   **held**: stored, never processed until the invited address confirms
   (``onboarding.holds``, issue 4.4; a confirmation email goes to the invited address).
   This applies during an approved vendor's renewal too (7.3); a finished onboarding
   with no renewal open holds nothing new.
3. Name each attachment's type from a word in its file name (``PAN_acme.pdf``, ``acme-pan.pdf``);
   anything else is ``UNKNOWN`` and stage 0 asks for it again.
4. Download each attachment once to hash it and take its format from its first bytes
   (PDF, JPEG or PNG, issue 11.1). Store the Gmail message and attachment IDs, the
   SHA-256, the size and the format; never the file (archive = hashes). Read it then
   too (``onboarding.reader``, epic #84): only the identifiers and fields found are kept.
5. Hand the vendor's new documents to the pipeline, which re-runs every stage once
   the expected changes are all in (``onboarding.expected``).

Each message is processed in its own transaction and stamped ``processed_at``, so a
failure (Gmail down mid-download) leaves it for the next poll; nothing is lost.

Triggers: the vendor's status-page Refresh (``reference=``, throttled per vendor), the
team's "Check inbox" button and ``manage.py process_inbox``.
"""

import hashlib
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import datetime

from django.conf import settings
from django.core.cache import cache
from django.db import transaction

from . import access, clock, expected, holds, pipeline
from .audit import record, snapshot
from .gmail import GmailError, get_gmail_service
from .models import Document, DocumentReading, DocumentType, EmailLog, Vendor
from .reader import read as reader
from .reader.sniff import file_format

logger = logging.getLogger(__name__)

REFERENCE_RE = re.compile(r"\bVND-\d{4,}\b", re.IGNORECASE)
KNOWN_TYPES = frozenset(t for t in DocumentType.values if t != DocumentType.UNKNOWN)
# Words in a file name: anything that isn't a letter or digit separates them.
WORD_SEP_RE = re.compile(r"[^A-Za-z0-9]+")

# Seconds between polls: per vendor (status-page Refresh) and for everyone else (team, command).
VENDOR_THROTTLE = 30
TEAM_THROTTLE = 15


@dataclass
class PollResult:
    fetched: int = 0
    processed: list[EmailLog] = field(default_factory=list)
    throttled: bool = False
    error: str = ""
    # Vendors whose status this poll changed: (reference, before, after).
    changes: list[tuple[str, str, str]] = field(default_factory=list)
    started_at: datetime | None = None
    # When throttled: the last team check's summary (see last_check()), so the caller can
    # report that result with its time instead of a stale "checked recently" (#60).
    last: dict | None = None

    @property
    def documents(self) -> int:
        return sum(log.documents.count() for log in self.processed)

    def summary(self) -> dict:
        return {
            "started": self.started_at.isoformat() if self.started_at else None,
            "finished": True, "fetched": self.fetched, "processed": len(self.processed),
            "documents": self.documents, "changes": [list(c) for c in self.changes], "error": self.error,
        }


LAST_CHECK_KEY = "intake:last"


def last_check() -> dict | None:
    """The latest team check: {"started", "finished", "processed", "documents", "changes", "error"}."""
    return cache.get(LAST_CHECK_KEY)


def classify(filename: str) -> str:
    """The document type named anywhere in the file name, as a whole word, else UNKNOWN.

    PAN_acme.pdf, acme-pan.pdf and "Acme GST certificate.pdf" are all identified; the
    extension is ignored, and the word must stand alone (PANCARD and GSTIN name nothing).
    A name with two different types (PAN_and_GST.pdf) is ambiguous: UNKNOWN, and the
    vendor picks the type on the status page.
    """
    stem, _ = os.path.splitext((filename or "").strip())
    found = {word.upper() for word in WORD_SEP_RE.split(stem)} & KNOWN_TYPES
    return found.pop() if len(found) == 1 else DocumentType.UNKNOWN


def reference_in(subject: str) -> str | None:
    match = REFERENCE_RE.search(subject or "")
    return match.group(0).upper() if match else None


def poll(*, reference: str | None = None, throttle: bool = True) -> PollResult:
    """Read the inbox and process everything new. Never raises for Gmail failures."""
    if throttle:
        key, seconds = (f"intake:poll:{reference}", VENDOR_THROTTLE) if reference else ("intake:poll", TEAM_THROTTLE)
        if not cache.add(key, 1, timeout=seconds):
            return PollResult(throttled=True, last=None if reference else last_check())

    holds.expire_overdue()  # no reply from the invited address in time → review (4.4)
    service = get_gmail_service()
    query = settings.GMAIL_INBOX_QUERY + (f' subject:"{reference}"' if reference else "")
    result = PollResult(started_at=clock.now())
    if reference is None:  # a team check: others who click meanwhile see it is still running
        cache.set(LAST_CHECK_KEY, {"started": result.started_at.isoformat(), "finished": False}, None)
    fetched = {}
    try:
        for message in service.fetch_inbox(query):
            fetched[message.message_id] = message
    except GmailError as exc:
        result.error = str(exc)  # already logged as a failed inbound EmailLog
    result.fetched = len(fetched)
    result.processed = process_pending(service, fetched, changes=result.changes)
    if reference is None:
        cache.set(LAST_CHECK_KEY, result.summary(), None)
    return result


def process_pending(service, fetched: dict | None = None, changes: list | None = None) -> list[EmailLog]:
    """Process every received message not processed yet, oldest first.

    ``changes`` collects (reference, before, after) for each vendor whose status moved.
    """
    fetched = fetched or {}
    done = []
    pending = EmailLog.objects.filter(
        direction=EmailLog.Direction.IN, status=EmailLog.Status.RECEIVED, processed_at__isnull=True
    ).exclude(gmail_message_id="").order_by("created_at", "pk")
    for log in pending:
        inbound = fetched.get(log.gmail_message_id)
        try:
            if inbound is None:
                inbound = service.get_message(log.gmail_message_id)
            before = _status_of(inbound)
            if process_message(service, log, inbound):
                done.append(log)
                after = _status_of(inbound)
                if changes is not None and before and after and before[1] != after[1]:
                    changes.append((before[0], before[1], after[1]))
        except GmailError as exc:
            logger.warning("Intake of %s failed, will retry: %s", log.gmail_message_id, exc)
    return done


def _status_of(inbound) -> tuple[str, str] | None:
    ref = reference_in(inbound.subject)
    status = Vendor.objects.filter(reference=ref).values_list("status", flat=True).first() if ref else None
    return (ref, status) if status else None


def save_reading(document, reading) -> DocumentReading:
    """Store what was read from ``document`` (inside the caller's transaction) and audit it."""
    row = DocumentReading.objects.create(
        document=document, status=reading.status, reason=reading.reason[:200], source=reading.source,
        engine=reading.engine, pages=reading.pages, metadata=reading.metadata, fields=reading.fields,
        identifiers=reading.identifiers, type_read=reading.type_read, duration_ms=reading.duration_ms,
    )
    record("document.read", target=document, after={
        "status": reading.status, "reason": reading.reason, "source": reading.source, "engine": reading.engine,
        "identifiers": len(reading.identifiers), "type_read": reading.type_read, "duration_ms": reading.duration_ms,
    })
    retype(document, row)
    return row


def retype(document, reading: DocumentReading) -> bool:
    """File a document as the type its content reads as (11.4) when the file name said another one
    (or none) and the text carries none of that type's markers. The vendor is told by DOC_TYPE_MATCH;
    a type the vendor picks on the status page is never changed here."""
    read = reading.type_read
    if not read or read == document.doc_type or reading.markers(document.doc_type):
        return False
    before = document.doc_type
    document.doc_type = read
    document.save(update_fields=["doc_type"])
    reading.declared_type = before
    reading.save(update_fields=["declared_type"])
    record("document.retyped", target=document, before={"doc_type": before}, after={
        "doc_type": read, "markers": (reading.fields or {}).get("markers", {}),
    })
    return True


def process_message(service, log: EmailLog, inbound) -> bool:
    """Match one message, store its documents and feed the pipeline. False if already done."""
    ref = reference_in(inbound.subject)
    vendor = Vendor.objects.filter(reference=ref).first() if ref else None

    downloads = []
    if vendor is not None:
        # Hash every attachment before the transaction: a Gmail failure raises and the
        # message stays unprocessed for the next poll.
        for attachment in inbound.attachments:
            data = service.get_attachment(inbound.message_id, attachment.attachment_id,
                                          filename=attachment.filename)
            fmt = file_format(data)
            downloads.append((attachment, hashlib.sha256(data).hexdigest(), len(data), fmt, reader.read(data, fmt)))
            del data  # never kept

    with transaction.atomic():
        locked = EmailLog.objects.select_for_update().get(pk=log.pk)
        if locked.processed_at is not None:
            return False
        locked.processed_at = clock.now()
        if vendor is None:
            locked.save(update_fields=["processed_at"])
            record("email.unmatched", target=locked, after={
                "reference": ref, "sender": inbound.from_address, "subject": inbound.subject[:200],
            })
            return True

        sender_ok = inbound.from_address.lower() == vendor.invited_email.lower()
        locked.vendor = vendor
        locked.save(update_fields=["processed_at", "vendor"])
        documents = [
            Document.objects.create(
                vendor=vendor, email=locked, doc_type=classify(attachment.filename),
                filename=attachment.filename[:255], gmail_message_id=inbound.message_id,
                gmail_attachment_id=attachment.attachment_id, sha256=digest, size=size,
                file_format=fmt, held=not sender_ok,
            )
            for attachment, digest, size, fmt, _reading in downloads
        ]
        for document, (*_, reading) in zip(documents, downloads):
            save_reading(document, reading)
        record("email.matched", target=locked, vendor=vendor, after={
            "reference": ref, "sender": inbound.from_address, "sender_matched": sender_ok,
            "documents": [f"{d.doc_type}:{d.filename}" for d in documents],
        })
        for document in documents:
            record("document.held" if document.held else "document.received", actor="vendor" if sender_ok else "system",
                   target=document, after=snapshot(document, ["doc_type", "filename", "sha256", "size", "file_format", "held"]))
        usable = [d for d in documents if not d.held]
        if usable:
            pipeline.documents_received(vendor, usable)
        elif documents and (vendor.status not in access.FINAL_STATUSES or expected.renewing(vendor)):
            # Onboarding, or an approved vendor's renewal (7.3): ask the invited address.
            holds.hold(vendor, locked, documents, inbound.from_address)
    return True
