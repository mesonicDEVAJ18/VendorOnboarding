"""Expiry renewals for approved vendors (issue 5.4, design.pdf §7 Flow 5).

The daily job watches every approved vendor's dated documents (the rule pack's
``expiry_required`` ones: insurance in India, the TRC elsewhere), using the expiry date
on the latest version:

- **30 days or less left**: a ``Renewal`` opens and notice 1 goes out (``email/renewal``)
  with a single-use renewal link (``/v/renew/<token>/``) for the new expiry date. The new
  file comes by email, as before.
- **7 days or less**: notice 2, with a fresh link. A renewal first seen this late gets
  only notice 2.
- **Expiry date reached, still open**: the renewal lapses and every check runs on the
  details on record (``pipeline.expiry_run``). DOC_EXPIRY fails, so the vendor moves to
  action needed and gets the pending email: Flow 3, the reminders and the auto-close
  take over (decided with the user).

While a renewal is open, the expected changes (``onboarding.expected``) are the new date
and a new file of that type. Once both are in, one ``renewal`` version runs the full
pipeline (``pipeline._run``); approved again sends "Renewal accepted" and archives the new
file. Every step is idempotent: a notice counts once it is sent; a failed one is retried
the next day.
"""

import logging
from datetime import date

from django.conf import settings
from django.db import transaction
from django.utils import formats, translation

from . import access, clock, expected, pipeline
from .audit import record, snapshot
from .emails import render_email
from .gmail import get_gmail_service
from .models import EmailLog, Renewal, Vendor
from .rules.packs import pack_for

logger = logging.getLogger(__name__)

FIRST_NOTICE_DAYS = 30  # the same window as DOC_EXPIRY's "expires soon" warning
SECOND_NOTICE_DAYS = 7


class RenewalClosed(Exception):
    """Nothing is up for renewal: the vendor isn't approved or every renewal is closed."""


def dated_documents(vendor, submission) -> list[tuple]:
    """(rule, expiry date) for each dated document of ``submission`` that the checks date."""
    pack = pack_for(submission.country)
    received = set(vendor.documents.filter(held=False).values_list("doc_type", flat=True))
    found = []
    for rule in pack.documents:
        if not rule.expiry_required:
            continue
        if not rule.required and rule.type not in received:
            continue  # optional and never sent: nothing to renew (as DOC_EXPIRY)
        expiry = getattr(submission, rule.expiry_field)
        if expiry is not None:
            found.append((rule, expiry))
    return found


def notice_level(days_left: int) -> int:
    """Which notice is due with ``days_left`` days to go: 0 (none yet), 1 or 2."""
    if days_left <= SECOND_NOTICE_DAYS:
        return 2
    if days_left <= FIRST_NOTICE_DAYS:
        return 1
    return 0


# --- The daily step ------------------------------------------------------------------------


def watch() -> dict:
    """Daily step: open renewals, send notices, and run the checks on documents that expired."""
    today = clock.now().date()
    counts = {"opened": 0, "notices": 0, "failed": 0, "expired": 0}
    for vendor in Vendor.objects.filter(status=Vendor.Status.APPROVED).order_by("pk"):
        latest = pipeline.latest_submission(vendor)
        if latest is None:
            continue
        due, lapsed = [], False
        for rule, expiry in dated_documents(vendor, latest):
            days_left = (expiry - today).days
            level = notice_level(days_left)
            if not level:
                continue
            renewal, created = Renewal.objects.get_or_create(vendor=vendor, doc_type=rule.type, expires_on=expiry)
            if created:
                counts["opened"] += 1
                with transaction.atomic():
                    record("renewal.opened", target=renewal, after={
                        "doc_type": rule.type, "expires_on": expiry, "days_left": days_left,
                    })
            if renewal.status != Renewal.Status.OPEN:
                continue
            if days_left <= 0:
                lapsed = True
            elif renewal.notices < level:
                due.append((renewal, level))
        if lapsed:
            if expiry_run(vendor) is not None:
                counts["expired"] += 1
            continue
        if due:
            log = notify(vendor, due)
            counts["notices" if log.status == EmailLog.Status.SENT else "failed"] += 1
    return counts


def notify(vendor, due: list[tuple]) -> EmailLog:
    """One email for every renewal due a notice, with a fresh renewal link. Call outside ``atomic()``."""
    link = access.issue(vendor, access.Purpose.RENEWAL, actor="system")
    status = access.issue(vendor, access.Purpose.STATUS, actor="system")
    pack = pack_for(pipeline.latest_submission(vendor).country)
    with translation.override(vendor.language):
        items = [{
            "type": renewal.doc_type,
            "label": _label(pack, renewal.doc_type),
            "expires_on": formats.date_format(renewal.expires_on),
            "days_left": (renewal.expires_on - clock.now().date()).days,
        } for renewal, _ in due]
        email = render_email("email/renewal", {
            "vendor": vendor,
            "items": items,
            "cta_url": link.url,
            "cta_label": translation.gettext("Enter the new expiry date"),
            "status_url": status.url,
            "days": settings.VENDOR_LINK_TTL.days,
        })
    log = get_gmail_service().send(
        to=vendor.invited_email, subject=email.subject, text=email.text, html=email.html,
        kind=EmailLog.Kind.RENEWAL, vendor=vendor,
    )
    if log.status == EmailLog.Status.SENT:
        with transaction.atomic():
            for renewal, level in due:
                before = snapshot(renewal, ["notices"])
                renewal.notices = level
                renewal.save(update_fields=["notices"])
                record("renewal.notified", target=renewal, before=before, after={
                    "notices": level, "doc_type": renewal.doc_type, "expires_on": renewal.expires_on,
                })
    return log


def expiry_run(vendor):
    """A dated document expired before its renewal was done: lapse it and run every check.

    The run uses the details on record (the old date), so DOC_EXPIRY asks for the new
    document and date as a fix. Returns the run's version, or None if nothing ran.
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        if vendor.status != Vendor.Status.APPROVED:
            return None
        for renewal in expected.open_renewals(vendor):
            _close(renewal, Renewal.Status.LAPSED, actor="system")
        submission = pipeline.expiry_run(vendor)
    return submission


# --- The renewal page ----------------------------------------------------------------------


def enter_dates(vendor, dates: dict[str, date], *, token):
    """The vendor's new expiry dates from the renewal link ({doc type: date}). Spends the link.

    Each open renewal named gets its date (audited); every check then runs if its file
    is in too. Returns the run's version, or None while the file is awaited.
    Raises RenewalClosed when nothing is open.
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        open_now = {r.doc_type: r for r in expected.open_renewals(vendor)}
        if vendor.status != Vendor.Status.APPROVED or not open_now:
            raise RenewalClosed(f"{vendor.reference} has nothing to renew.")
        access.consume(token)
        for doc_type, new_expiry in dates.items():
            renewal = open_now.get(doc_type)
            if renewal is None:
                continue
            before = snapshot(renewal, ["new_expiry"])
            renewal.new_expiry = new_expiry
            renewal.date_entered_at = clock.now()
            renewal.save(update_fields=["new_expiry", "date_entered_at"])
            record("renewal.date_entered", actor="vendor", target=renewal, before=before, after={
                **snapshot(renewal, ["new_expiry"]), "doc_type": doc_type, "expires_on": renewal.expires_on,
            })
        return pipeline.renewal_input(vendor, trigger="renewal_date")


def close_with(submission, renewals=None):
    """The renewal run took these renewals, by default every complete one (call inside the run's ``atomic()``)."""
    for renewal in expected.complete_renewals(submission.vendor) if renewals is None else renewals:
        before = snapshot(renewal, ["submission"])
        renewal.submission = submission
        renewal.save(update_fields=["submission"])
        _close(renewal, Renewal.Status.DONE, actor="vendor", before=before,
               extra={"version": submission.version, "new_expiry": renewal.new_expiry})


def _close(renewal, status, *, actor, before=None, extra=None):
    before = {**(before or {}), **snapshot(renewal, ["status"])}
    renewal.status = status
    renewal.closed_at = clock.now()
    renewal.save(update_fields=["status", "closed_at"])
    record(f"renewal.{'renewed' if status == Renewal.Status.DONE else 'lapsed'}", actor=actor, target=renewal,
           before=before, after={**snapshot(renewal, ["status"]), "doc_type": renewal.doc_type,
                                 "expires_on": renewal.expires_on, **(extra or {})})


def _label(pack, doc_type) -> str:
    rule = pack.document_rule(doc_type)
    return str(rule.label) if rule else doc_type
