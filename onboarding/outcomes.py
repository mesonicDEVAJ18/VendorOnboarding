"""What happens after a status is decided (registered with ``engine.on_decision``).

Handlers run after the decision commits, outside any transaction, so they may email.
Flow 2 wires approval (issue 2.7), Flow 3 action needed (3.1), Flow 4 rejection (4.2)
and review alerts (4.3).
"""

from django.conf import settings
from django.utils import translation

from . import access, archive
from .emails import render_email
from .gmail import get_gmail_service
from .models import Decision, EmailLog, Outcome
from .rules.engine import on_decision


@on_decision(Decision.Status.APPROVED)
def approved(vendor, decision):
    """Approval email (with any warnings, such as a document expiring soon), then archive."""
    send_approval(vendor, decision)
    archive.finalise(vendor)


def send_approval(vendor, decision) -> EmailLog:
    link = access.issue(vendor, access.Purpose.STATUS, actor="system")
    warnings = [
        r.vendor_message for r in decision.submission.check_results.filter(outcome=Outcome.WARN)
        if r.vendor_message
    ] if decision.submission else []
    with translation.override(vendor.language):
        email = render_email("email/approval", {
            "vendor": vendor,
            "warnings": warnings,
            "cta_url": link.url,
            "cta_label": translation.gettext("See every check"),
            "days": settings.VENDOR_LINK_TTL.days,
        })
    return get_gmail_service().send(
        to=vendor.invited_email, subject=email.subject, text=email.text, html=email.html,
        kind=EmailLog.Kind.APPROVAL, vendor=vendor,
    )


@on_decision(Decision.Status.REJECTED)
def rejected(vendor, decision):
    """Rejection email with a generic reason, then archive (issue 4.2).

    Serves a system rejection (a duplicate) and a reviewer's reject alike.
    """
    send_rejection(vendor, decision)
    archive.finalise(vendor)


def send_rejection(vendor, decision) -> EmailLog:
    """Never says which check fired: no codes, notes or evidence (invariant 5). No link either:
    after a rejection the status page shows nothing more."""
    with translation.override(vendor.language):
        email = render_email("email/rejection", {"vendor": vendor})
    return get_gmail_service().send(
        to=vendor.invited_email, subject=email.subject, text=email.text, html=email.html,
        kind=EmailLog.Kind.REJECTION, vendor=vendor,
    )


@on_decision(Decision.Status.ACTION_NEEDED)
def action_needed(vendor, decision):
    """The pending email: every fix item with its reason, and a correction link (issue 3.1)."""
    send_pending(vendor, decision)


def fix_items(submission) -> list[str]:
    """The vendor messages of a run's fix items, in stage order.

    Only ``fix`` results: review and reject reasons stay internal (invariant 5), and
    their rows store no vendor message anyway.
    """
    if submission is None:
        return []
    results = submission.check_results.filter(outcome=Outcome.FIX).order_by("stage", "id")
    return [r.vendor_message for r in results if r.vendor_message]


def send_pending(vendor, decision) -> EmailLog:
    """Email the fix list with a fresh correction link (it supersedes the previous one)."""
    correction = access.issue(vendor, access.Purpose.CORRECTION, actor="system")
    status = access.issue(vendor, access.Purpose.STATUS, actor="system")
    items = fix_items(decision.submission)
    with translation.override(vendor.language):
        email = render_email("email/pending", {
            "vendor": vendor,
            "items": items,
            "status_url": status.url,
            "cta_url": correction.url,
            "cta_label": translation.gettext("Fix the flagged items"),
            "days": settings.VENDOR_LINK_TTL.days,
        })
    return get_gmail_service().send(
        to=vendor.invited_email, subject=email.subject, text=email.text, html=email.html,
        kind=EmailLog.Kind.PENDING, vendor=vendor,
    )
