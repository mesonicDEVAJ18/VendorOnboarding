"""What the next verification run is waiting for: the vendor's list of expected changes.

Every check runs again only once each change we asked for is in, not on every input:

- **Before the first decision**: the form and the first documents email. The run
  starts when both are in, whichever comes last.
- **Action needed**: one item per fix on the pending email's list (the decided run's
  ``fix`` rows, in stage order). A missing document is one item per document type.
  A correction (or full resubmission) answers every field item; the run then judges
  whether each one is fixed. A document item is in once a usable file of that type is.
  An unrecognised file is in once every such file has a type, or a recognised one arrives.
- **Approved with a renewal open** (issue 5.4): per dated document, the new expiry date
  (from the renewal link) and a new file of that type, arrived after the renewal opened.
- **Any other status**: nothing is expected (under review re-runs on new documents).

The pipeline (``pipeline._advance``) and the status page both read ``expected_changes()``.
It is computed from what is stored (versions, documents, staged corrections, audit
events), so it never drifts from the inputs themselves.
"""

from dataclasses import dataclass
from datetime import datetime

from django.contrib.contenttypes.models import ContentType
from django.utils.translation import gettext_lazy as _

from .models import AuditEvent, Decision, Document, DocumentType, Outcome, Renewal, StagedCorrection, Vendor
from .rules.packs import pack_for


@dataclass
class Item:
    key: str  # "form", "documents", "documents.GST", or the fix row's check code
    kind: str  # form · documents · fields · files
    label: str
    received_at: datetime | None = None

    @property
    def received(self) -> bool:
        return self.received_at is not None


def action_needed_decision(vendor) -> Decision | None:
    """The decision whose fix list the vendor is answering, while ``action_needed``."""
    if vendor.status != Vendor.Status.ACTION_NEEDED:
        return None
    return vendor.decisions.filter(status=Decision.Status.ACTION_NEEDED).order_by("-created_at", "-pk").first()


def staged_for(vendor, decision) -> list[StagedCorrection]:
    """Corrections sent since ``decision`` that no run has taken yet, oldest first."""
    if decision is None:
        return []
    return list(vendor.staged_corrections.filter(decision=decision, submission__isnull=True)
                .order_by("created_at", "pk"))


def open_renewals(vendor) -> list[Renewal]:
    """The vendor's renewals still waiting for a date or a file (issue 5.4)."""
    return list(vendor.renewals.filter(status=Renewal.Status.OPEN).order_by("expires_on", "pk"))


def renewing(vendor) -> bool:
    """An approved vendor with a renewal open: its new date and file feed one renewal run."""
    return vendor.status == Vendor.Status.APPROVED and vendor.renewals.filter(status=Renewal.Status.OPEN).exists()


def complete_renewals(vendor) -> list[Renewal]:
    """Open renewals whose new date and new file are both in (issue 7.3).

    Normally a renewal run starts only then, so every open renewal is complete. A sender
    hold declined or unanswered during a renewal runs every check at once; renewals still
    missing their date or file stay open, keep the date on record, and the daily job goes
    on with them after the review.
    """
    received = {item.key for item in _renewal_list(vendor) if item.received}
    return [r for r in open_renewals(vendor)
            if f"renewal.{r.doc_type}" in received and f"documents.{r.doc_type}" in received]


def expected_changes(vendor) -> list[Item]:
    if vendor.status in (Vendor.Status.INVITED, Vendor.Status.SUBMITTED) and not vendor.decisions.exists():
        return _before_first_run(vendor)
    if vendor.status == Vendor.Status.APPROVED:
        return _renewal_list(vendor)
    decision = action_needed_decision(vendor)
    if decision is None or decision.submission is None:
        return []
    return _fix_list(vendor, decision)


def outstanding(vendor) -> list[Item]:
    return [item for item in expected_changes(vendor) if not item.received]


def _before_first_run(vendor) -> list[Item]:
    first = vendor.submissions.order_by("version").first()
    document = vendor.documents.filter(held=False).order_by("created_at", "pk").first()
    return [
        Item("form", "form", _("Your details, on the onboarding form"), first.created_at if first else None),
        Item("documents", "documents", _("Your documents, as a reply to our email"),
             document.created_at if document else None),
    ]


def _renewal_list(vendor) -> list[Item]:
    renewals = open_renewals(vendor)
    if not renewals:
        return []
    latest = vendor.submissions.order_by("-version").first()
    pack = pack_for(latest.country)
    documents = list(vendor.documents.filter(held=False))
    arrived = _arrival_times(vendor, documents)
    items = []
    for renewal in renewals:
        rule = pack.document_rule(renewal.doc_type)
        label = rule.label if rule else renewal.doc_type
        files = [arrived[d.pk] for d in documents
                 if d.doc_type == renewal.doc_type and arrived[d.pk] > renewal.created_at]
        items.append(Item(f"renewal.{renewal.doc_type}", "fields",
                          _("New expiry date of your %(doc)s") % {"doc": label}, renewal.date_entered_at))
        items.append(Item(f"documents.{renewal.doc_type}", "documents",
                          _("Your new %(doc)s, as a reply to our email") % {"doc": label}, min(files, default=None)))
    return items


def _fix_list(vendor, decision) -> list[Item]:
    run = decision.submission
    pack = pack_for(run.country)
    staged = staged_for(vendor, decision)
    corrected_at = staged[0].created_at if staged else None
    documents = list(vendor.documents.filter(held=False))
    arrived = _arrival_times(vendor, documents)

    def latest_of_type(doc_type, *, after=None):
        times = [arrived[d.pk] for d in documents if d.doc_type == doc_type
                 and (after is None or arrived[d.pk] > after)]
        return max(times) if times else None

    items, seen = [], set()
    for result in run.check_results.filter(outcome=Outcome.FIX).order_by("stage", "id"):
        doc_types = [f.split(".", 1)[1] for f in result.fields if f.startswith("documents.")]
        field_flags = [f for f in result.fields if not f.startswith("documents")]
        if "documents" in result.fields and not field_flags:
            items.append(Item(result.code, "files", result.vendor_message,
                              _files_resolved(documents, arrived, run, decision)))
        elif doc_types and not field_flags:
            for doc_type in doc_types:
                key = f"documents.{doc_type}"
                if key in seen:
                    continue
                seen.add(key)
                rule = pack.document_rule(doc_type)
                label = rule.label if rule else doc_type
                # Only a file after the decision answers it: the one on record is why it was asked
                # for (missing, expired, or the same file as another document).
                items.append(Item(key, "documents", label, latest_of_type(doc_type, after=decision.created_at)))
        else:
            # A field to correct, sometimes with a document (an expired insurance certificate:
            # a new expiry date or a new file). A correction answers every field item.
            new_file = max(filter(None, (latest_of_type(t, after=decision.created_at) for t in doc_types)),
                           default=None)
            received = min(filter(None, (corrected_at, new_file)), default=None)
            items.append(Item(result.code, "fields", result.vendor_message, received))
    return items


def _files_resolved(documents, arrived, run, decision):
    """When the run's unrecognised files stopped being a problem, or None."""
    unknown = [d for d in documents if d.submission_id == run.pk and d.doc_type == DocumentType.UNKNOWN]
    recognised = [arrived[d.pk] for d in documents
                  if d.doc_type != DocumentType.UNKNOWN and arrived[d.pk] > decision.created_at]
    if recognised:
        return min(recognised)
    if unknown:
        return None
    retyped = [arrived[d.pk] for d in documents if d.submission_id == run.pk]
    return max(retyped, default=decision.created_at)


def _arrival_times(vendor, documents) -> dict[int, datetime]:
    """Each document's arrival, or later: the vendor's latest pick of its type, or its release from a
    sender hold (4.4: a held file counts as received once the invited address confirms it)."""
    times = {d.pk: d.created_at for d in documents}
    content_type = ContentType.objects.get_for_model(Document)
    picks = AuditEvent.objects.filter(
        vendor=vendor, action__in=("document.type_assigned", "document.released"), content_type=content_type,
    ).values_list("object_id", "created_at")
    for object_id, created_at in picks:
        pk = int(object_id)
        if pk in times and created_at > times[pk]:
            times[pk] = created_at
    return times
