"""The archive: hashes only, files fetched again on demand (issue 2.7).

Render's free tier has no persistent disk, so no vendor file is ever stored. Instead:

- At intake, each attachment is downloaded once to record its SHA-256 and size.
- At finalisation (approved or rejected), ``finalise()`` downloads each document
  again, checks the hash still matches and stamps ``archived_at``. A mismatch or a
  Gmail failure is audited and the document stays unarchived (``retry`` later).
- ``record_pack()`` builds the record pack on demand: a zip with ``manifest.json``
  (vendor, every version, every check result, decisions, documents with their
  hashes, emails and the audit trail) plus the files, fetched from Gmail and
  hash-checked, or listed as missing.
"""

import hashlib
import io
import json
import zipfile
from dataclasses import dataclass, field

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction

from . import clock
from .audit import record, snapshot
from .gmail import GmailError, get_gmail_service
from .models import AuditEvent, Document

DOCUMENT_FIELDS = ["doc_type", "filename", "gmail_message_id", "sha256", "size", "held", "archived_at"]


@dataclass
class ArchiveResult:
    archived: list[Document] = field(default_factory=list)
    failed: list[tuple[Document, str]] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not self.failed


def finalise(vendor, *, actor="system") -> ArchiveResult:
    """Verify every document not yet archived. Call outside ``atomic()`` (it calls Gmail)."""
    service = get_gmail_service()
    result = ArchiveResult()
    for document in vendor.documents.filter(archived_at__isnull=True).order_by("pk"):
        try:
            data = service.get_attachment(document.gmail_message_id, document.gmail_attachment_id,
                                          filename=document.filename)
        except GmailError as exc:
            _failed(result, document, f"Gmail: {exc}", actor)
            continue
        digest = hashlib.sha256(data).hexdigest()
        if document.sha256 and digest != document.sha256:
            _failed(result, document, f"SHA-256 changed: {document.sha256} → {digest}", actor)
            continue
        with transaction.atomic():
            document.archived_at = clock.now()
            document.save(update_fields=["archived_at"])
            record("document.archived", actor=actor, target=document,
                   after={"sha256": digest, "size": len(data), "verified": True})
        result.archived.append(document)
    with transaction.atomic():
        record("vendor.archived", actor=actor, target=vendor, after={
            "archived": len(result.archived), "failed": len(result.failed), "storage": "hashes only",
        })
    return result


def _failed(result, document, error, actor):
    with transaction.atomic():
        record("document.archive_failed", actor=actor, target=document, after={"error": error[:500]})
    result.failed.append((document, error))


# --- Record pack ---------------------------------------------------------------------------


def manifest(vendor) -> dict:
    """Everything on file for ``vendor``, as JSON-safe data. Never token hashes or passwords."""
    submissions = list(vendor.submissions.order_by("version"))
    return {
        "vendor": snapshot(vendor),
        "submissions": [
            {**snapshot(s), "check_results": [snapshot(r) for r in s.check_results.order_by("stage", "id")]}
            for s in submissions
        ],
        "decisions": [snapshot(d) for d in vendor.decisions.order_by("created_at", "pk")],
        "documents": [snapshot(d, DOCUMENT_FIELDS) for d in vendor.documents.order_by("pk")],
        "emails": [
            snapshot(e, ["direction", "kind", "subject", "sender", "recipients", "status", "error", "created_at"])
            for e in vendor.emails.order_by("created_at", "pk")
        ],
        "audit_trail": [
            {**snapshot(e, ["action", "actor_type", "object_id", "before", "after", "created_at"]),
             "actor": str(e.actor_user) if e.actor_user else e.actor_type}
            for e in AuditEvent.objects.filter(vendor=vendor).order_by("created_at", "pk")
        ],
        "generated_at": clock.now(),
        "storage": "Hashes only. Files are fetched from Gmail when the pack is built and checked against sha256.",
    }


def record_pack(vendor, *, actor) -> bytes:
    """The zip: manifest.json, README.txt and files/ (fetched now, hash-checked)."""
    service = get_gmail_service()
    data = manifest(vendor)
    files = []
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as pack:
        for document, entry in zip(vendor.documents.order_by("pk"), data["documents"]):
            name = f"files/{document.pk:05d}_{_safe(document.filename)}"
            try:
                content = service.get_attachment(document.gmail_message_id, document.gmail_attachment_id,
                                                 filename=document.filename)
            except GmailError as exc:
                entry.update(included=False, reason=f"Not retrievable from Gmail: {exc}"[:300])
                continue
            if document.sha256 and hashlib.sha256(content).hexdigest() != document.sha256:
                entry.update(included=False, reason="SHA-256 no longer matches; not included.")
                continue
            pack.writestr(name, content)
            entry.update(included=True, path=name)
            files.append(name)
        pack.writestr("manifest.json", json.dumps(data, cls=DjangoJSONEncoder, indent=2, ensure_ascii=False))
        pack.writestr("README.txt", _readme(vendor, data, files))
    with transaction.atomic():
        record("vendor.record_pack_downloaded", actor=actor, target=vendor,
               after={"files": len(files), "documents": len(data["documents"])})
    return buffer.getvalue()


def _safe(filename: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in filename)[:120] or "file"


def _readme(vendor, data, files) -> str:
    return (
        f"Record pack for {vendor.reference} · {vendor.name}\n"
        f"Status: {vendor.get_status_display()}\n"
        f"Versions: {len(data['submissions'])} · Decisions: {len(data['decisions'])} · "
        f"Documents: {len(data['documents'])} ({len(files)} included) · Audit events: {len(data['audit_trail'])}\n\n"
        "manifest.json holds every submission version with its check results, every decision,\n"
        "each document's Gmail IDs and SHA-256, every email and the full audit trail.\n"
        "Files were fetched from Gmail when this pack was built; each one matched its recorded SHA-256.\n"
    )
