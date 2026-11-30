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

from . import access
from .rules import engine
from .audit import record, snapshot
from .models import Submission, Vendor

# Every Submission column that holds a vendor-entered value (versioned, diffed, copied forward).
SUBMISSION_FIELDS = [
    "legal_name", "trade_name", "entity_type", "country", "state_region", "address", "postal_code",
    "registration_number", "contact_name", "phone", "contact_email", "tax_ids", "gst_registered",
    "gst_declaration", "bank_country", "account_holder_name", "currency", "account_number",
    "account_number_confirm", "bank_id_type", "bank_id_value", "insurance_expiry", "trc_expiry",
]


class FormClosed(Exception):
    """The vendor already submitted the form; later changes are corrections (Flow 3)."""


def latest_submission(vendor) -> Submission | None:
    return vendor.submissions.order_by("-version").first()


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
        set_status(vendor, Vendor.Status.SUBMITTED, actor="vendor")
        engine.run(submission, trigger="form", actor="vendor")
    return submission
