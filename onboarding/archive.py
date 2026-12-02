"""The archive: hashes only, files fetched again on demand (issue 2.7).

Render's free tier has no persistent disk, so no vendor file is ever stored. Instead:

- At intake, each attachment is downloaded once to record its SHA-256 and size.
- At finalisation (approved or rejected), ``finalise()`` downloads each document
  again, checks the hash still matches and stamps ``archived_at``. A mismatch or a
  Gmail failure is audited and the document stays unarchived (``retry`` later).
- ``record_pack()`` builds the record pack on demand: a zip with ``manifest.json``
  (vendor, every version, every check result, decisions, documents with their
  hashes, the archive summary, emails and the audit trail) plus the files, fetched
  from Gmail and hash-checked, or listed as missing.
- ``summarise()`` (issue 11.6) writes the **archive summary** with every run: one
  ``ArchiveEntry`` per document in use, holding the file's details, what the vendor
  declared it proves and what was read from it, field by field. It comes from what
  intake stored, so the record survives the email being deleted. Each fetch from
  Gmail stamps ``Document.verified_at``, or ``missing_since`` when the file is gone.
"""

import hashlib
import io
import json
import zipfile
from dataclasses import dataclass, field

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction

from . import clock, runs
from .audit import record, snapshot
from .gmail import GmailError, get_gmail_service
from .models import ArchiveEntry, AuditEvent, Document

DOCUMENT_FIELDS = ["doc_type", "filename", "file_format", "gmail_message_id", "sha256", "size", "held", "archived_at",
                   "verified_at", "missing_since"]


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
            mark_missing(document, str(exc), actor=actor)
            continue
        digest = hashlib.sha256(data).hexdigest()
        if document.sha256 and digest != document.sha256:
            _failed(result, document, f"SHA-256 changed: {document.sha256} → {digest}", actor)
            continue
        with transaction.atomic():
            document.archived_at = document.verified_at = clock.now()
            document.missing_since = None
            document.save(update_fields=["archived_at", "verified_at", "missing_since"])
            record("document.archived", actor=actor, target=document,
                   after={"sha256": digest, "size": len(data), "verified": True})
        result.archived.append(document)
    with transaction.atomic():
        record("vendor.archived", actor=actor, target=vendor, after={
            "archived": len(result.archived), "failed": len(result.failed), "storage": "hashes only",
        })
    return result


def mark_verified(document):
    """The file was fetched from Gmail with its hash intact (11.6)."""
    document.verified_at, document.missing_since = clock.now(), None
    document.save(update_fields=["verified_at", "missing_since"])


def mark_missing(document, error: str, *, actor="system"):
    """The file can no longer be fetched from Gmail (11.6): stamped once, with the date found missing."""
    if document.missing_since is not None:
        return
    with transaction.atomic():
        document.missing_since = clock.now()
        document.save(update_fields=["missing_since"])
        record("document.missing", actor=actor, target=document, after={"error": error[:300]})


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
        "archive": [
            {"document": e.document_id, "version": e.submission.version, "file": e.file, "declared": e.declared,
             "reading": e.reading, "matches": e.matches, "cross": e.cross, "created_at": e.created_at}
            for e in ArchiveEntry.objects.filter(document__vendor=vendor).select_related("submission")
            .order_by("document_id", "submission__version")
        ],
        "emails": [
            snapshot(e, ["direction", "kind", "subject", "sender", "recipients", "status", "error", "created_at"])
            for e in vendor.emails.order_by("created_at", "pk")
        ],
        "runs": [runs.export(s) for s in submissions],  # every verification run in full (#97)
        "audit_trail": [
            {**snapshot(e, ["action", "actor_type", "object_id", "before", "after", "created_at"]),
             "actor": str(e.actor_user) if e.actor_user else e.actor_type}
            for e in AuditEvent.objects.filter(vendor=vendor).order_by("created_at", "pk")
        ],
        "generated_at": clock.now(),
        "storage": "Hashes only. Files are fetched from Gmail when the pack is built and checked against sha256; "
                   "the archive summary keeps what was read from each one.",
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
                mark_missing(document, str(exc), actor=actor)
                continue
            if document.sha256 and hashlib.sha256(content).hexdigest() != document.sha256:
                entry.update(included=False, reason="SHA-256 no longer matches; not included.")
                continue
            mark_verified(document)
            pack.writestr(name, content)
            entry.update(included=True, path=name)
            files.append(name)
        pack.writestr("manifest.json", json.dumps(data, cls=DjangoJSONEncoder, indent=2, ensure_ascii=False))
        for run in data["runs"]:
            pack.writestr(f"runs/run-{run['run']['version']}.json",
                          json.dumps(run, cls=DjangoJSONEncoder, indent=2, ensure_ascii=False))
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
        "runs/run-N.json is each verification run in full: what started it, the rules version, the checks\n"
        "that set its status, coverage, and every check with its rule, what it read, its evidence and notes.\n"
        "Files were fetched from Gmail when this pack was built; each one matched its recorded SHA-256.\n"
    )


# --- Archive summary (issue 11.6) -------------------------------------------------------------


def declared_for(doc_type: str, submission) -> dict:
    """What the vendor declared a document of ``doc_type`` proves: the submission's values it supports."""
    from .rules.packs import GSTIN, PAN, TAX_ID, tax_value  # noqa: PLC0415

    if doc_type == "PAN":
        return {"PAN": tax_value(submission, PAN), "legal_name": submission.legal_name}
    if doc_type == "GST":
        if not submission.gst_registered:
            return {"gst_declaration": submission.gst_declaration}
        return {"GSTIN": tax_value(submission, GSTIN), "legal_name": submission.legal_name,
                "trade_name": submission.trade_name, "entity_type": submission.entity_type,
                "state_region": submission.state_region}
    if doc_type == "BANK":
        return {"account_holder_name": submission.account_holder_name, "account_number": submission.account_number,
                "bank_id": f"{(submission.bank_id_type or '').upper()} {submission.bank_id_value}".strip(),
                "bank_country": submission.bank_country}
    if doc_type == "MSME":
        return {"legal_name": submission.legal_name, "state_region": submission.state_region}
    if doc_type == "INSURANCE":
        return {"insurance_expiry": submission.insurance_expiry, "legal_name": submission.legal_name}
    if doc_type == "TRC":
        return {"trc_expiry": submission.trc_expiry, "country": submission.country,
                "TAX_ID": tax_value(submission, TAX_ID), "legal_name": submission.legal_name}
    return {}


def _jsonable(value):
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder))


def summarise(submission, ctx, results) -> list[ArchiveEntry]:
    """One ArchiveEntry per document in use for this run (call inside the run's transaction)."""
    from .reader import compare  # noqa: PLC0415

    by_code = {r.code: r for r in results}
    cross_result = by_code.get("DOC_CROSS_MATCH")
    cross_rows = (cross_result.evidence or {}).get("matches", []) if cross_result else []
    reused_result = by_code.get("RISK_DOCUMENT_IDS_REUSED")
    reused = (reused_result.evidence or {}) if reused_result else {}
    entries = []
    for document in [*ctx.documents.values(), *ctx.unrecognised]:
        reading = ctx.reading(document)
        matches = []
        if reading is None:
            read = {"status": "not_read", "reason": "not read at intake", "type_declared": document.doc_type}
        else:
            read = {"status": reading.status, "reason": reading.reason, "source": reading.source,
                    "engine": reading.engine, "read_at": reading.created_at, "pages": reading.pages,
                    "metadata": reading.metadata, "type_read": reading.type_read,
                    "type_declared": document.doc_type,
                    "file_name_type": reading.declared_type or document.doc_type,
                    "identifiers": reading.identifiers}
            if reading.is_read:
                matches = (compare.identifiers(document.doc_type, reading, submission)
                           + compare.details(document.doc_type, reading, submission)
                           + compare.expiry(document.doc_type, reading, submission))
                if document.doc_type == "BANK":
                    matches += compare.micr(reading, submission, ctx.lists)
        mine = set(reading.identifiers) if reading is not None else set()
        cross = {}
        if document.doc_type in ("PAN", "GST") and cross_rows:
            cross["pan_consistency"] = cross_rows[0].get("result")
        shared = sorted(mine & set(reused.get("identifiers", [])))
        if shared:
            cross["ids_on_other_vendors"] = {"identifiers": shared, "vendors": reused.get("other_vendors", [])}
        email = document.email
        entries.append(ArchiveEntry.objects.create(
            document=document, submission=submission,
            file=_jsonable({"type": document.doc_type, "filename": document.filename, "format": document.file_format,
                            "sender": email.sender if email else "", "subject": email.subject if email else "",
                            "received_at": document.created_at, "size": document.size, "sha256": document.sha256}),
            declared=_jsonable(declared_for(document.doc_type, submission)),
            reading=_jsonable(read), matches=_jsonable(matches), cross=_jsonable(cross),
        ))
    return entries
