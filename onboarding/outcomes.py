"""What happens after a status is decided (registered with ``engine.on_decision``).

Handlers run after the decision commits, outside any transaction, so they may email.
Flow 2 wires approval (issue 2.7). Flow 3 adds action needed (3.1), Flow 4 adds
rejection (4.2) and review alerts (4.3).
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
