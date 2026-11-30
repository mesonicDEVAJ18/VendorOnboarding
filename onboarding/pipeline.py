"""Where inputs enter the pipeline: the vendor form and emailed documents (Flow 2).

The run is live from the invite: the status page shows stages 0–5 waiting, and
every input (the form, a documents email) is stored as a new submission version
and the whole pipeline runs on it. No status is decided until both the form and
some documents are in.

    submission = pipeline.submit_form(vendor, fields, token=request.access_token)

Emails go out after the commit; callers never send inside ``atomic()``.
"""

from django.db import transaction
from django.db.models import Max

from . import access, clock
from .rules import engine
from .audit import record, snapshot
from .models import Document, Outcome, ResubmissionRequest, Submission, Vendor

# Every Submission column that holds a vendor-entered value (versioned, diffed, copied forward).
SUBMISSION_FIELDS = [
    "legal_name", "trade_name", "entity_type", "country", "state_region", "address", "postal_code",
    "registration_number", "contact_name", "phone", "contact_email", "tax_ids", "gst_registered",
    "gst_declaration", "bank_country", "account_holder_name", "currency", "account_number",
    "account_number_confirm", "bank_id_type", "bank_id_value", "insurance_expiry", "trc_expiry",
]


class FormClosed(Exception):
    """The vendor already submitted the form; later changes are corrections (Flow 3)."""


class CorrectionClosed(Exception):
    """Nothing is waiting to be fixed: the vendor is no longer ``action_needed``."""


def latest_submission(vendor) -> Submission | None:
    return vendor.submissions.order_by("-version").first()


def flagged_fields(submission: Submission | None) -> list[str]:
    """Every field named by ``submission``'s fix items: what a correction may change (Flow 3)."""
    if submission is None:
        return []
    flags = []
    for result in submission.check_results.filter(outcome=Outcome.FIX).order_by("stage", "id"):
        flags += [name for name in result.fields if name not in flags]
    return flags


def changed_fields(previous: Submission | None, values: dict) -> list[str]:
    """The fields whose value differs from ``previous`` (all non-empty ones for a first version)."""
    if previous is None:
        return [name for name in SUBMISSION_FIELDS if values.get(name) not in ("", None, [], False)]
    before = snapshot(previous, SUBMISSION_FIELDS)
    after = snapshot(Submission(**values), SUBMISSION_FIELDS)
    return [name for name in SUBMISSION_FIELDS if before.get(name) != after.get(name)]


def new_version(vendor, *, kind, values: dict, actor, changed: list[str] | None = None) -> Submission:
    """Store a new submission version (call inside ``atomic()`` with the vendor row locked)."""
    previous = latest_submission(vendor)
    version = (vendor.submissions.aggregate(n=Max("version"))["n"] or 0) + 1
    if changed is None:
        changed = changed_fields(previous, values)
    submission = Submission.objects.create(
        vendor=vendor, version=version, kind=kind, changed_fields=changed, **values
    )
    record("submission.created", actor=actor, target=submission, after={
        "version": version, "kind": kind, "changed_fields": changed,
    })
    return submission


def set_status(vendor, status, *, actor="system"):
    """Change the vendor's status and audit it (inside the caller's ``atomic()``)."""
    if vendor.status == status:
        return
    before = snapshot(vendor, ["status"])
    vendor.status = status
    vendor.save(update_fields=["status", "updated_at"])
    record("vendor.status_changed", actor=actor, target=vendor, before=before,
           after=snapshot(vendor, ["status"]))


def submit_form(vendor, values: dict, *, token) -> Submission:
    """The vendor's first submission from the form link. Spends the link.

    Raises FormClosed if a submission already exists (the link would be spent anyway).
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        if vendor.submissions.exists():
            raise FormClosed(f"{vendor.reference} already submitted the form.")
        access.consume(token)
        submission = new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")
        # Documents emailed before the form feed into this first version.
        vendor.documents.filter(submission__isnull=True, held=False).update(submission=submission)
        set_status(vendor, Vendor.Status.SUBMITTED, actor="vendor")
        engine.run(submission, trigger="form", actor="vendor")
    return submission


def documents_received(vendor, documents) -> Submission | None:
    """New documents from the vendor: store a ``documents`` version and re-run everything.

    Before the form is in, the documents wait for it (the status page shows them).
    After a final status, nothing re-runs here: renewals are Flow 5 (issue 5.4).
    Call inside the intake's transaction.
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        types = sorted({d.doc_type for d in documents})
        if vendor.status in access.FINAL_STATUSES:
            record("document.after_final", actor="vendor", target=vendor, after={"documents": types})
            return None
        submission = _documents_version(vendor, types)
        if submission is None:
            return None
        Document.objects.filter(pk__in=[d.pk for d in documents]).update(submission=submission)
        engine.run(submission, trigger="documents", actor="vendor")
    return submission


def _documents_version(vendor, types) -> Submission | None:
    """A ``documents`` version: the latest fields again, with these document types changed.

    None (and logged) while the form isn't in yet: the documents wait for it.
    """
    latest = latest_submission(vendor)
    if latest is None:
        record("pipeline.waiting_for_form", actor="system", target=vendor, after={"documents": types})
        return None
    values = {name: getattr(latest, name) for name in SUBMISSION_FIELDS}
    return new_version(vendor, kind=Submission.Kind.DOCUMENTS, values=values, actor="vendor",
                       changed=[f"documents.{t}" for t in types])


class DocumentsClosed(Exception):
    """The onboarding is finished: its documents are archived and can't change."""


def assign_document_types(vendor, types: dict[int, str]) -> tuple[list[Document], Submission | None]:
    """The vendor names what each document is, on the status page ({document pk: type}).

    Each change is audited (``document.type_assigned``), then every stage runs again on a
    ``documents`` version, as when a file arrives. Held documents and unknown ids are
    ignored. Returns (changed documents, the new version or None).
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        if vendor.status in access.FINAL_STATUSES:
            raise DocumentsClosed(f"{vendor.reference} is {vendor.status}.")
        changed = []
        for document in vendor.documents.select_for_update().filter(pk__in=types, held=False).order_by("pk"):
            new_type = types[document.pk]
            if new_type == document.doc_type:
                continue
            before = snapshot(document, ["doc_type"])
            document.doc_type = new_type
            document.save(update_fields=["doc_type"])
            record("document.type_assigned", actor="vendor", target=document, before=before,
                   after={**snapshot(document, ["doc_type"]), "filename": document.filename})
            changed.append(document)
        if not changed:
            return [], None
        submission = _documents_version(vendor, sorted({d.doc_type for d in changed}))
        if submission is not None:
            engine.run(submission, trigger="document_types", actor="vendor")
    return changed, submission


def submit_correction(vendor, values: dict, *, token, kind=Submission.Kind.CORRECTION) -> Submission:
    """A correction from the correction link (issue 3.2): store a new version and re-run everything.

    ``values`` is the complete merged submission (the caller keeps every field the
    fix list did not unlock). Documents carry forward: the engine reads all of them.
    Spends the link. Raises CorrectionClosed unless the vendor is ``action_needed``.
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        if vendor.status != Vendor.Status.ACTION_NEEDED:
            raise CorrectionClosed(f"{vendor.reference} is {vendor.status}; nothing to correct.")
        access.consume(token)
        submission = new_version(vendor, kind=kind, values=values, actor="vendor")
        engine.run(submission, trigger=kind, actor="vendor")
    return submission


# --- Full resubmission (issue 3.3) ---------------------------------------------------------


def open_grant(vendor) -> ResubmissionRequest | None:
    """The granted request whose full resubmission hasn't been sent yet, if any."""
    return vendor.resubmission_requests.filter(granted_at__isnull=False, submission__isnull=True).first()


def request_resubmission(vendor, *, sections: list[str], reason: str) -> ResubmissionRequest:
    """The vendor asks to change fields outside the fix list. Auto-granted and logged.

    One open grant at a time: asking again returns the open one.
    Raises CorrectionClosed unless the vendor is ``action_needed``.
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        if vendor.status != Vendor.Status.ACTION_NEEDED:
            raise CorrectionClosed(f"{vendor.reference} is {vendor.status}; nothing to resubmit.")
        existing = open_grant(vendor)
        if existing is not None:
            return existing
        request = ResubmissionRequest.objects.create(vendor=vendor, fields_requested=list(sections), reason=reason)
        record("resubmission.requested", actor="vendor", target=request,
               after={"fields_requested": request.fields_requested, "reason": reason})
        before = snapshot(request, ["granted_at"])
        request.granted_at = clock.now()
        request.save(update_fields=["granted_at"])
        record("resubmission.granted", actor="system", target=request, before=before,
               after={**snapshot(request, ["granted_at"]), "automatic": True})
    return request


def submit_resubmission(vendor, values: dict, *, token) -> Submission:
    """The full form opened by a granted request: a ``full_resubmission`` version, every stage re-run.

    Spends the correction link and closes the grant. Raises CorrectionClosed without
    an open grant or once the vendor is no longer ``action_needed``.
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        grant = open_grant(vendor)
        if grant is None or vendor.status != Vendor.Status.ACTION_NEEDED:
            raise CorrectionClosed(f"{vendor.reference} has no open resubmission.")
        access.consume(token)
        submission = new_version(vendor, kind=Submission.Kind.FULL_RESUBMISSION, values=values, actor="vendor")
        before = snapshot(grant, ["submission"])
        grant.submission = submission
        grant.save(update_fields=["submission"])
        record("resubmission.used", actor="vendor", target=grant, before=before,
               after={**snapshot(grant, ["submission"]), "version": submission.version})
        engine.run(submission, trigger=Submission.Kind.FULL_RESUBMISSION, actor="vendor")
    return submission
