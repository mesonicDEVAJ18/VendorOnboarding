"""Reminders and auto-close for silent pending vendors (issue 5.3, design.pdf §7 Flow 5).

A vendor is **pending** while we wait on them: invited (no form yet), submitted (form in,
documents not) or action needed (the pending email's fix list). Under review is the
team's turn, and a final status is never touched.

**Silence** runs from the vendor's last action (any audit event with actor ``vendor``),
the last status change (the system asked something new) or a resent invite, whichever is
latest; with none of those, from the invite. After ``REMINDER_AFTER`` (5 days, when the
vendor's links expire) one reminder goes out with fresh links, once per silence. On day 12
(``AUTO_CLOSE_AFTER - FINAL_WARNING_BEFORE``, issue 7.2) a final warning names the closing
date, again with fresh links and once per silence. After ``AUTO_CLOSE_AFTER`` (14 days) the
onboarding is auto-closed: a system decision with the reason "Silent for N days; auto-closed.",
the closing email and the archive.

The daily job runs ``close_silent()``, ``send_final_warnings()`` then ``send_reminders()``, so a
vendor already past 14 days is closed without a last email, and one first seen on day 12 or
later gets only the final warning. All three are idempotent.
"""

import logging
from datetime import datetime

from django.conf import settings
from django.db import transaction
from django.db.models import Max, Q
from django.utils import formats, translation

from . import access, clock, expected, prefill
from .audit import record
from .emails import render_email
from .gmail import get_gmail_service
from .models import AuditEvent, Decision, EmailLog, Vendor
from .rules import engine
from .rules.packs import pack_for

logger = logging.getLogger(__name__)

S = Vendor.Status
PENDING = (S.INVITED, S.SUBMITTED, S.ACTION_NEEDED)


def silent_since(vendor, *, before=None) -> datetime:
    """When the vendor last acted, or we last asked them something new (before ``before``, if given)."""
    events = vendor.audit_events.filter(
        Q(actor_type=AuditEvent.Actor.VENDOR) | Q(action__in=("vendor.status_changed", "vendor.invite_resent"))
    )
    if before is not None:
        events = events.filter(created_at__lt=before)
    activity = events.aggregate(last=Max("created_at"))["last"]
    return max(filter(None, (vendor.created_at, activity)))


def silent_days(vendor, now=None) -> int:
    return ((now or clock.now()) - silent_since(vendor)).days


def _sent_since(vendor, kind, since) -> bool:
    return vendor.emails.filter(
        direction=EmailLog.Direction.OUT, kind=kind, status=EmailLog.Status.SENT, created_at__gte=since,
    ).exists()


def reminded_since(vendor, since) -> bool:
    return _sent_since(vendor, EmailLog.Kind.REMINDER, since)


def warned_since(vendor, since) -> bool:
    return _sent_since(vendor, EmailLog.Kind.FINAL_WARNING, since)


def final_warning_after():
    """Silence after which the final warning goes out: day 12 of 14."""
    return settings.AUTO_CLOSE_AFTER - settings.FINAL_WARNING_BEFORE


def pending_vendors():
    return Vendor.objects.filter(status__in=PENDING).order_by("pk")


# --- Reminders -----------------------------------------------------------------------------


def due_for_reminder(vendor, now=None) -> bool:
    now = now or clock.now()
    since = silent_since(vendor)
    silence = now - since
    return (vendor.status in PENDING and settings.REMINDER_AFTER <= silence < final_warning_after()
            and not reminded_since(vendor, since))


def due_for_final_warning(vendor, now=None) -> bool:
    now = now or clock.now()
    since = silent_since(vendor)
    silence = now - since
    return (vendor.status in PENDING and final_warning_after() <= silence < settings.AUTO_CLOSE_AFTER
            and not warned_since(vendor, since))


def remind(vendor, *, final=False) -> EmailLog:
    """A reminder (or, with ``final``, the day-12 final warning) with fresh links and what we're
    still waiting for. Call outside ``atomic()``."""
    since = silent_since(vendor)
    days = (clock.now() - since).days
    closes_on = (since + settings.AUTO_CLOSE_AFTER).date()
    status = access.issue(vendor, access.Purpose.STATUS, actor="system")
    context = {
        "vendor": vendor,
        "state": vendor.status,
        "silent_days": days,
        "status_url": status.url,
        "days": settings.VENDOR_LINK_TTL.days,
        "waiting": [str(item.label) for item in expected.outstanding(vendor)],
        "pack": None,
        "final": final,
    }
    with translation.override(vendor.language):
        context["closes_on"] = formats.date_format(closes_on)
        if vendor.status == S.INVITED:
            form = access.issue(vendor, access.Purpose.FORM, actor="system")
            context.update(cta_url=form.url, cta_label=translation.gettext("Open the form"),
                           prefilled=prefill.waiting(vendor))  # documents first (11.5)
        elif vendor.status == S.ACTION_NEEDED:
            correction = access.issue(vendor, access.Purpose.CORRECTION, actor="system")
            context.update(cta_url=correction.url, cta_label=translation.gettext("Fix the flagged items"))
        else:
            latest = vendor.submissions.order_by("-version").first()
            context.update(cta_url=status.url, cta_label=translation.gettext("See your status"),
                           pack=pack_for(latest.country) if latest else None)
        email = render_email("email/reminder", context)
    log = get_gmail_service().send(
        to=vendor.invited_email, subject=email.subject, text=email.text, html=email.html,
        kind=EmailLog.Kind.FINAL_WARNING if final else EmailLog.Kind.REMINDER, vendor=vendor,
    )
    with transaction.atomic():
        record("vendor.final_warning" if final else "vendor.reminded", target=vendor, after={
            "status": vendor.status, "silent_days": days, "silent_since": since,
            "closes_on": closes_on, "sent": log.status == EmailLog.Status.SENT,
        })
    return log


def send_reminders() -> dict:
    """Daily step: remind every pending vendor silent for 5+ days, once per silence."""
    sent = failed = 0
    now = clock.now()
    for vendor in pending_vendors():
        if not due_for_reminder(vendor, now):
            continue
        log = remind(vendor)
        if log.status == EmailLog.Status.SENT:
            sent += 1
        else:
            failed += 1  # no SENT reminder yet, so tomorrow's run tries again
    return {"sent": sent, "failed": failed}


def send_final_warnings() -> dict:
    """Daily step: warn every pending vendor silent for 12+ days that we close on day 14, once per silence."""
    sent = failed = 0
    now = clock.now()
    for vendor in pending_vendors():
        if not due_for_final_warning(vendor, now):
            continue
        log = remind(vendor, final=True)
        if log.status == EmailLog.Status.SENT:
            sent += 1
        else:
            failed += 1  # retried tomorrow, until the close
    return {"sent": sent, "failed": failed}


# --- Auto-close ----------------------------------------------------------------------------


def auto_close(vendor) -> Decision | None:
    """Close a vendor silent for 14+ days. Returns the decision, or None if it isn't due.

    The closing email and the archive run after the commit (``outcomes.auto_closed``).
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        if vendor.status not in PENDING:
            return None
        since = silent_since(vendor)
        silence = clock.now() - since
        if silence < settings.AUTO_CLOSE_AFTER:
            return None
        latest = vendor.submissions.order_by("-version").first()
        before = vendor.status
        decision = Decision.objects.create(
            vendor=vendor, submission=latest, status=Decision.Status.AUTO_CLOSED,
            notes=f"Silent for {silence.days} days; auto-closed.",
        )
        record("decision.made", target=decision, after={
            "status": decision.status, "version": latest.version if latest else None,
            "previous_status": before, "silent_days": silence.days, "silent_since": since,
        })
        from .pipeline import set_status  # pipeline imports the engine

        set_status(vendor, S.AUTO_CLOSED, actor="system")
        transaction.on_commit(lambda: engine.after_decision(vendor, decision))
    return decision


def close_silent() -> dict:
    """Daily step: auto-close every pending vendor silent for 14+ days."""
    closed = [decision.vendor.reference for vendor in pending_vendors() if (decision := auto_close(vendor))]
    return {"closed": len(closed), "vendors": closed}
