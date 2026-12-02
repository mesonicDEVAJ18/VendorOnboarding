"""What happens after a status is decided (registered with ``engine.on_decision``).

Handlers run after the decision commits, outside any transaction, so they may email.
Flow 2 wires approval (issue 2.7), Flow 3 action needed (3.1), Flow 4 rejection (4.2)
and review alerts (4.3), Flow 5 auto-close (5.3).
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.urls import reverse
from django.utils import translation

from . import access, archive
from .audit import record
from .emails import render_email
from .gmail import get_gmail_service
from .models import Decision, EmailLog, Outcome, Submission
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
            "renewal": decision.submission is not None and decision.submission.kind == Submission.Kind.RENEWAL,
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
    """Rejection email with the fixed generic reason and a status link, then archive (issues 4.2, 7.1).

    Serves a system rejection (a duplicate) and a reviewer's reject alike.
    """
    send_rejection(vendor, decision)
    archive.finalise(vendor)


def send_rejection(vendor, decision) -> EmailLog:
    """One fixed generic reason, the same for every rejection, and a status link (issue 7.1).

    Never says which check fired: the context holds no code, note or evidence, and nothing
    from ``decision`` (invariant 5). After a rejection the status page shows no detail either.
    """
    link = access.issue(vendor, access.Purpose.STATUS, actor="system")
    with translation.override(vendor.language):
        email = render_email("email/rejection", {
            "vendor": vendor,
            "cta_url": link.url,
            "cta_label": translation.gettext("See your status"),
            "days": settings.VENDOR_LINK_TTL.days,
        })
    return get_gmail_service().send(
        to=vendor.invited_email, subject=email.subject, text=email.text, html=email.html,
        kind=EmailLog.Kind.REJECTION, vendor=vendor,
    )


@on_decision(Decision.Status.UNDER_REVIEW)
def under_review(vendor, decision):
    """Alert the reviewers by email when a vendor enters review (issue 4.3).

    Later runs while it stays under review (new documents) don't alert again.
    """
    earlier = vendor.decisions.exclude(pk=decision.pk).filter(created_at__lte=decision.created_at) \
        .order_by("-created_at", "-pk").first()
    if earlier is not None and earlier.status == Decision.Status.UNDER_REVIEW:
        return None
    return send_team_alert(vendor, decision)


def alert_recipients() -> tuple[list[str], str]:
    """Active reviewers; if there are none, active admins, so the alert isn't lost."""
    User = get_user_model()
    active = User.objects.filter(is_active=True).order_by("email")
    reviewers = list(active.filter(role=User.Role.REVIEWER).values_list("email", flat=True))
    if reviewers:
        return reviewers, User.Role.REVIEWER
    return list(active.filter(role=User.Role.ADMIN).values_list("email", flat=True)), User.Role.ADMIN


def send_team_alert(vendor, decision) -> EmailLog | None:
    """One email to the reviewers with every flag's internal note and a link to the review.

    Team-facing, so always English. Returns None (and audits it) when nobody is active.
    """
    from .review import flags  # review imports the pipeline, which imports the engine

    recipients, role = alert_recipients()
    if role != get_user_model().Role.REVIEWER or not recipients:
        with transaction.atomic():
            record("review.alert_fallback" if recipients else "review.alert_skipped", target=vendor, after={
                "reason": "no active reviewer", "sent_to": recipients,
            })
    if not recipients:
        return None
    with translation.override("en"):
        email = render_email("email/team_alert", {
            "vendor": vendor,
            "decision": decision,
            "flags": flags(decision),
            "cta_url": settings.SITE_URL + reverse("review_detail", args=[vendor.reference]),
            "cta_label": "Open the review",
        })
    return get_gmail_service().send(
        to=recipients, subject=email.subject, text=email.text, html=email.html,
        kind=EmailLog.Kind.TEAM_ALERT, vendor=vendor,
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


@on_decision(Decision.Status.AUTO_CLOSED)
def auto_closed(vendor, decision):
    """Silent for 14 days (issue 5.3): a closing email with no link, then archive."""
    send_auto_closed(vendor, decision)
    archive.finalise(vendor)


def send_auto_closed(vendor, decision) -> EmailLog:
    from .followup import silent_since  # followup imports the engine

    days = (decision.created_at - silent_since(vendor, before=decision.created_at)).days
    with translation.override(vendor.language):
        email = render_email("email/auto_closed", {"vendor": vendor, "silent_days": days})
    return get_gmail_service().send(
        to=vendor.invited_email, subject=email.subject, text=email.text, html=email.html,
        kind=EmailLog.Kind.AUTO_CLOSED, vendor=vendor,
    )
