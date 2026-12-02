"""Where inputs enter the pipeline: the form, emailed documents, corrections (Flows 2–3).

Every input is stored at once, but every check runs again only when the **expected
changes** are all in (``onboarding.expected``): first the form and the first documents
email; after a pending email, every item on its fix list. One verification run then
takes everything received since the last one, as one new submission version.

    submission = pipeline.submit_form(vendor, fields, token=request.access_token)

Under review, nothing was asked of the vendor, so a new document re-runs everything at
once. After a final status nothing re-runs, except an approved vendor's open renewal
(issue 5.4): the new expiry date and file, then one ``renewal`` run. Emails go out after
the commit; callers never send inside ``atomic()``.
"""

from django.db import transaction
from django.db.models import Max

from . import access, clock, expected
from .rules import engine
from .audit import record, snapshot
from .models import Document, Outcome, ResubmissionRequest, StagedCorrection, Submission, Vendor
from .rules.packs import pack_for

# Every Submission column that holds a vendor-entered value (versioned, diffed, copied forward).
SUBMISSION_FIELDS = [
    "legal_name", "trade_name", "entity_type", "country", "state_region", "address", "postal_code",
    "registration_number", "contact_name", "phone", "contact_email", "tax_ids", "gst_registered",
    "gst_declaration", "bank_country", "account_holder_name", "currency", "account_number",
    "account_number_confirm", "bank_id_type", "bank_id_value", "insurance_expiry", "trc_expiry",
]


class FormClosed(Exception):
    """The vendor already submitted the form (later changes are corrections, Flow 3), or the
    onboarding is finished."""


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


def new_version(vendor, *, kind, values: dict, actor, changed: list[str] | None = None,
                sources: dict | None = None) -> Submission:
    """Store a new submission version (call inside ``atomic()`` with the vendor row locked).

    ``sources`` (the form, 11.5) says where each value came from; any other version carries the
    previous version's sources forward, with every field it changes marked "typed"."""
    previous = latest_submission(vendor)
    version = (vendor.submissions.aggregate(n=Max("version"))["n"] or 0) + 1
    if changed is None:
        changed = changed_fields(previous, values)
    if sources is None:
        sources = carried_sources(previous, values, changed)
    submission = Submission.objects.create(
        vendor=vendor, version=version, kind=kind, changed_fields=changed, field_sources=sources, **values
    )
    record("submission.created", actor=actor, target=submission, after={
        "version": version, "kind": kind, "changed_fields": changed,
    })
    return submission


def carried_sources(previous: Submission | None, values: dict, changed: list[str]) -> dict:
    """The previous version's field sources, with each field changed since marked "typed" (11.5)."""
    sources = dict(previous.field_sources or {}) if previous is not None else {}
    for name in changed:
        if name.startswith("documents.") or name in ("gst_registered", "gst_declaration", "contact_email"):
            continue
        if name == "tax_ids":
            before = {t["type"]: t["value"] for t in (previous.tax_ids if previous else []) if isinstance(t, dict)}
            after = {t["type"]: t["value"] for t in values.get("tax_ids", []) if isinstance(t, dict)}
            for tax_type in set(before) | set(after):
                if before.get(tax_type) != after.get(tax_type):
                    key = f"tax_ids.{tax_type}"
                    if after.get(tax_type):
                        sources[key] = {"source": "typed"}
                    else:
                        sources.pop(key, None)
        elif values.get(name) in ("", None):
            sources.pop(name, None)
        else:
            sources[name] = {"source": "typed"}
    return sources


def set_status(vendor, status, *, actor="system"):
    """Change the vendor's status and audit it (inside the caller's ``atomic()``)."""
    if vendor.status == status:
        return
    before = snapshot(vendor, ["status"])
    vendor.status = status
    vendor.save(update_fields=["status", "updated_at"])
    record("vendor.status_changed", actor=actor, target=vendor, before=before,
           after=snapshot(vendor, ["status"]))


def submit_form(vendor, values: dict, *, token, sources: dict | None = None) -> Submission:
    """The vendor's first submission from the form link. Spends the link.

    Stores version 1. Every check runs on it once the first documents email is in too
    (at once if the documents came first). Returns version 1 either way.
    Raises FormClosed if a submission already exists (the link would be spent anyway) or the
    onboarding is finished (auto-closed while a form link was still live).
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        if vendor.submissions.exists():
            raise FormClosed(f"{vendor.reference} already submitted the form.")
        if vendor.status in access.FINAL_STATUSES:
            raise FormClosed(f"{vendor.reference} is {vendor.status}.")
        access.consume(token)
        if sources is None:  # not from the web form: every value typed
            sources = carried_sources(None, values, changed_fields(None, values))
        submission = new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor", sources=sources)
        set_status(vendor, Vendor.Status.SUBMITTED, actor="vendor")
        _advance(vendor, trigger="form", actor="vendor")
    return submission


def documents_received(vendor, documents) -> Submission | None:
    """New documents from the vendor. Returns the verification run they started, or None.

    The documents are stored either way; every check runs once nothing expected is
    outstanding. Under review they re-run everything at once. After a final status
    nothing re-runs, unless an approved vendor has a renewal open (issue 5.4). Call
    inside the intake's transaction.
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        if vendor.status in access.FINAL_STATUSES and not expected.renewing(vendor):
            types = sorted({d.doc_type for d in documents})
            record("document.after_final", actor="vendor", target=vendor, after={"documents": types})
            return None
        return _advance(vendor, trigger="documents", actor="vendor")


def sender_flagged(vendor, *, trigger, actor, hold=None) -> Submission | None:
    """A sender hold was declined or expired (issue 4.4): a risk signal, so every check runs now.

    It skips the expected-changes gate: a person must look whatever else is outstanding,
    and INTAKE_SENDER sends the run to review. Before the form and the vendor's own
    documents are in there is nothing to run; the first run then picks it up. During a
    renewal (7.3) it is a renewal run; renewals still missing their date or file stay open.
    Call inside ``atomic()`` with the vendor row locked. Returns the run's version or None.
    """
    if vendor.status in access.FINAL_STATUSES and not expected.renewing(vendor):
        return None
    latest = latest_submission(vendor)
    if latest is None or not vendor.documents.filter(held=False).exists():
        record("pipeline.waiting", actor="system", target=vendor, after={
            "trigger": trigger, "waiting": ["form"] if latest is None else ["documents"],
        })
        return None
    return _run(vendor, latest, trigger=trigger, actor=actor, source={"hold": hold.pk} if hold else None)


class DocumentsClosed(Exception):
    """The onboarding is finished: its documents are archived and can't change."""


def assign_document_types(vendor, types: dict[int, str]) -> tuple[list[Document], Submission | None]:
    """The vendor names what each document is, on the status page ({document pk: type}).

    Each change is audited (``document.type_assigned``); then, as when a file arrives,
    every check runs if that completes the expected changes. Held documents and unknown
    ids are ignored. Returns (changed documents, the run it started or None).
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        if vendor.status in access.FINAL_STATUSES and not expected.renewing(vendor):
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
        submission = _advance(vendor, trigger="document_types", actor="vendor")
    return changed, submission


def submit_correction(vendor, values: dict, *, token) -> Submission | None:
    """A correction from the correction link (issue 3.2). Spends the link.

    ``values`` is the complete merged submission (the caller keeps every field the fix
    list did not unlock). It is staged, and every check runs on a new ``correction``
    version once nothing else on the fix list is outstanding (the documents asked for).
    Returns that version, or None while it waits.
    Raises CorrectionClosed unless the vendor is ``action_needed``.
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        decision = expected.action_needed_decision(vendor)
        if decision is None:
            raise CorrectionClosed(f"{vendor.reference} is {vendor.status}; nothing to correct.")
        access.consume(token)
        _stage(vendor, decision, values, kind=StagedCorrection.Kind.CORRECTION)
        return _advance(vendor, trigger=Submission.Kind.CORRECTION, actor="vendor")


def current_values(vendor) -> dict:
    """The vendor's details as they stand: the latest staged correction, else the latest version."""
    staged = expected.staged_for(vendor, expected.action_needed_decision(vendor))
    if staged:
        return _thaw(staged[-1].values)
    latest = latest_submission(vendor)
    return {name: getattr(latest, name) for name in SUBMISSION_FIELDS} if latest else {}


# --- When a verification run starts ------------------------------------------------------


def _stage(vendor, decision, values, *, kind, grant=None) -> StagedCorrection:
    changed = changed_fields(Submission(**current_values(vendor)), values)
    staged = StagedCorrection.objects.create(
        vendor=vendor, decision=decision, kind=kind, values=_freeze(values), changed_fields=changed, grant=grant,
    )
    record("correction.staged", actor="vendor", target=staged, after={
        "kind": kind, "changed_fields": changed, "grant": grant.pk if grant else None,
    })
    return staged


def _freeze(values: dict) -> dict:
    return {name: values[name] for name in SUBMISSION_FIELDS if name in values}


def _thaw(values: dict) -> dict:
    return {name: Submission._meta.get_field(name).to_python(value) for name, value in values.items()}


def _advance(vendor, *, trigger, actor) -> Submission | None:
    """Run every check if the expected changes are all in; otherwise log what is awaited.

    Call inside ``atomic()`` with the vendor row locked. Returns the run's version or None.
    """
    latest = latest_submission(vendor)
    if vendor.status in access.FINAL_STATUSES and not expected.renewing(vendor):
        return None  # finished: nothing was asked of the vendor
    if vendor.status == Vendor.Status.UNDER_REVIEW:
        # Nothing was asked of the vendor: a new or retyped document re-runs everything at once.
        if latest is None:
            return None
        return _run(vendor, latest, trigger=trigger, actor=actor)
    waiting = expected.outstanding(vendor)
    if latest is None or waiting:
        record("pipeline.waiting", actor="system", target=vendor, after={
            "trigger": trigger, "waiting": [item.key for item in waiting] or ["form"],
        })
        return None
    return _run(vendor, latest, trigger=trigger, actor=actor)


def _run(vendor, latest, *, trigger, actor, source=None) -> Submission:
    """One verification run on everything received since the last one.

    The run records what it answers (#95): ``source`` (a sender hold), plus the emails that
    brought its documents and the corrections it takes."""
    source = dict(source or {})
    unlinked = list(vendor.documents.filter(submission__isnull=True, held=False))
    if not latest.check_results.exists():
        submission = latest  # version 1, which waited for the first documents
    elif expected.renewing(vendor):
        submission = _renewal_version(vendor, latest, unlinked)
    else:
        staged = expected.staged_for(vendor, expected.action_needed_decision(vendor))
        values = _thaw(staged[-1].values) if staged else {name: getattr(latest, name) for name in SUBMISSION_FIELDS}
        if any(s.kind == StagedCorrection.Kind.FULL_RESUBMISSION for s in staged):
            kind = Submission.Kind.FULL_RESUBMISSION
        elif staged:
            kind = Submission.Kind.CORRECTION
        else:
            kind = Submission.Kind.DOCUMENTS
        doc_types = {d.doc_type for d in unlinked} | _retyped_since(vendor, latest)
        changed = changed_fields(latest, values) + [f"documents.{t}" for t in sorted(doc_types)]
        submission = new_version(vendor, kind=kind, values=values, actor="vendor", changed=changed)
        for item in staged:
            item.submission = submission
            item.save(update_fields=["submission"])
            if item.grant_id:
                _close_grant(item.grant, submission)
        if staged:
            source["staged"] = [item.pk for item in staged]
    Document.objects.filter(pk__in=[d.pk for d in unlinked]).update(submission=submission)
    if emails := _emails(submission):
        source["emails"] = emails
    engine.run(submission, trigger=trigger, actor=actor, source=source)
    return submission


def _emails(submission) -> list[int]:
    """The inbound emails that brought this run's documents (EmailLog pks, oldest first)."""
    return list(submission.documents.filter(email__isnull=False).order_by("email_id")
                .values_list("email_id", flat=True).distinct())


def _renewal_version(vendor, latest, unlinked) -> Submission:
    """The renewal run's version (5.4): the details on record with each renewed expiry date."""
    from . import renewals  # renewals imports the pipeline

    values = {name: getattr(latest, name) for name in SUBMISSION_FIELDS}
    pack = pack_for(latest.country)
    complete = expected.complete_renewals(vendor)  # all of them, unless a sender hold forced the run (7.3)
    for renewal in complete:
        rule = pack.document_rule(renewal.doc_type)
        if rule and rule.expiry_field and renewal.new_expiry:
            values[rule.expiry_field] = renewal.new_expiry
    doc_types = {d.doc_type for d in unlinked} | _retyped_since(vendor, latest)
    changed = changed_fields(latest, values) + [f"documents.{t}" for t in sorted(doc_types)]
    submission = new_version(vendor, kind=Submission.Kind.RENEWAL, values=values, actor="vendor", changed=changed)
    renewals.close_with(submission, complete)
    return submission


def renewal_input(vendor, *, trigger) -> Submission | None:
    """A renewal date came in (call inside ``atomic()`` with the vendor row locked)."""
    return _advance(vendor, trigger=trigger, actor="vendor")


def expiry_run(vendor) -> Submission:
    """A dated document expired with its renewal still open (5.4): every check runs on the
    details on record, so DOC_EXPIRY asks for the new one. Call inside ``atomic()`` with the
    vendor row locked, after the renewals are lapsed."""
    latest = latest_submission(vendor)
    values = {name: getattr(latest, name) for name in SUBMISSION_FIELDS}
    unlinked = list(vendor.documents.filter(submission__isnull=True, held=False))
    changed = [f"documents.{t}" for t in sorted({d.doc_type for d in unlinked})]
    submission = new_version(vendor, kind=Submission.Kind.RENEWAL, values=values, actor="system", changed=changed)
    Document.objects.filter(pk__in=[d.pk for d in unlinked]).update(submission=submission)
    engine.run(submission, trigger="expiry", actor="system", source={"emails": _emails(submission)} if unlinked else None)
    return submission


def _retyped_since(vendor, latest) -> set[str]:
    """Document types the vendor picked on the status page since ``latest`` was stored."""
    events = vendor.audit_events.filter(action="document.type_assigned", created_at__gt=latest.created_at)
    return {event.after["doc_type"] for event in events if event.after and event.after.get("doc_type")}


def _close_grant(grant, submission):
    before = snapshot(grant, ["submission"])
    grant.submission = submission
    grant.save(update_fields=["submission"])
    record("resubmission.used", actor="vendor", target=grant, before=before,
           after={**snapshot(grant, ["submission"]), "version": submission.version})


# --- Full resubmission (issue 3.3) ---------------------------------------------------------


def open_grant(vendor) -> ResubmissionRequest | None:
    """The granted request whose full form hasn't been sent yet, if any."""
    return vendor.resubmission_requests.filter(
        granted_at__isnull=False, submission__isnull=True, staged__isnull=True,
    ).first()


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


def submit_resubmission(vendor, values: dict, *, token) -> Submission | None:
    """The full form opened by a granted request. Spends the correction link and closes the grant.

    Staged like a correction: every check runs on a ``full_resubmission`` version once
    nothing else on the fix list is outstanding. Returns that version, or None while it
    waits. Raises CorrectionClosed without an open grant or once the vendor is no longer
    ``action_needed``.
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        grant = open_grant(vendor)
        decision = expected.action_needed_decision(vendor)
        if grant is None or decision is None:
            raise CorrectionClosed(f"{vendor.reference} has no open resubmission.")
        access.consume(token)
        _stage(vendor, decision, values, kind=StagedCorrection.Kind.FULL_RESUBMISSION, grant=grant)
        return _advance(vendor, trigger=Submission.Kind.FULL_RESUBMISSION, actor="vendor")
