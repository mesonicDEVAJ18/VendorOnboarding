"""Documents from an unknown sender (issue 4.4, design.pdf §7 Flow 4, edge case 4).

Email intake can be spoofed, and it can also be an honest colleague forwarding the
documents. So an email with the vendor's reference from any address other than the
invited one is **held**: its documents are stored but never processed, and a
confirmation email goes to the invited address only. The vendor answers on the
status page (the email carries a status link):

- **Confirmed** → the documents are released into the pipeline like any other email.
- **Declined**, or **no answer** within ``SENDER_CONFIRM_TTL`` (expired) → every check
  runs again now, and INTAKE_SENDER sends the onboarding to review.

Expiry runs at every inbox poll (``intake.poll``), and in the daily job (Flow 5).
Every step is audited: ``sender.held``, ``sender.confirmed`` / ``sender.declined`` /
``sender.expired``, ``document.released``.
"""

from django.conf import settings
from django.db import transaction
from django.utils import translation

from . import access, clock, pipeline
from .audit import record, snapshot
from .emails import render_email
from .gmail import get_gmail_service
from .models import EmailLog, SenderHold, Vendor

H = SenderHold.Status


class HoldClosed(Exception):
    """The hold was already answered or has expired."""


def hold(vendor, log: EmailLog, documents, sender: str) -> SenderHold:
    """Hold an unknown sender's documents and ask the invited address. Call inside the intake's transaction."""
    held = SenderHold.objects.create(vendor=vendor, email=log, sender=sender)
    record("sender.held", target=held, after={
        "sender": sender, "invited": vendor.invited_email, "documents": [d.filename for d in documents],
        "expires_at": held.expires_at,
    })
    transaction.on_commit(lambda: send_confirmation(held))
    return held


def send_confirmation(held: SenderHold) -> EmailLog:
    """To the invited address only, never the sender: the file names, who sent them and a status link."""
    vendor = held.vendor
    link = access.issue(vendor, access.Purpose.STATUS, actor="system")
    with translation.override(vendor.language):
        email = render_email("email/sender_confirm", {
            "vendor": vendor,
            "sender": held.sender,
            "files": [d.filename for d in held.documents()],
            "cta_url": link.url,
            "cta_label": translation.gettext("Confirm or decline"),
            "days": settings.SENDER_CONFIRM_TTL.days,
        })
    return get_gmail_service().send(
        to=vendor.invited_email, subject=email.subject, text=email.text, html=email.html,
        kind=EmailLog.Kind.SENDER_CONFIRM, vendor=vendor,
    )


def pending(vendor) -> list[SenderHold]:
    """Holds still waiting for the invited address, oldest first."""
    return list(vendor.sender_holds.filter(status=H.PENDING, created_at__gt=clock.now() - settings.SENDER_CONFIRM_TTL)
                .select_related("email").order_by("created_at", "pk"))


def confirm(vendor, hold_id: int):
    """The invited address vouches for the sender: release the documents into the pipeline.

    Returns (hold, the verification run it started or None). Raises HoldClosed.
    """
    expire_overdue(vendor=vendor)
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        held = _open(vendor, hold_id)
        _close(held, H.CONFIRMED, actor="vendor")
        documents = list(held.documents().filter(held=True))
        for document in documents:
            document.held = False
            document.save(update_fields=["held"])
            record("document.released", actor="vendor", target=document, before={"held": True},
                   after={"held": False, "doc_type": document.doc_type, "filename": document.filename})
        run = pipeline.documents_received(vendor, documents) if documents else None
    return held, run


def decline(vendor, hold_id: int):
    """The invited address doesn't know the sender: the documents stay held and a person reviews.

    Returns (hold, the verification run it started or None). Raises HoldClosed.
    """
    expire_overdue(vendor=vendor)
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        held = _open(vendor, hold_id)
        _close(held, H.DECLINED, actor="vendor")
        run = pipeline.sender_flagged(vendor, trigger="sender_declined", actor="vendor", hold=held)
    return held, run


def expire_overdue(*, vendor=None) -> list[SenderHold]:
    """Every pending hold older than SENDER_CONFIRM_TTL: no reply, so it goes to review."""
    overdue = SenderHold.objects.filter(status=H.PENDING, created_at__lte=clock.now() - settings.SENDER_CONFIRM_TTL)
    if vendor is not None:
        overdue = overdue.filter(vendor=vendor)
    expired = []
    for pk, vendor_id in overdue.order_by("created_at", "pk").values_list("pk", "vendor_id"):
        with transaction.atomic():
            locked = Vendor.objects.select_for_update().get(pk=vendor_id)
            held = SenderHold.objects.select_for_update().get(pk=pk)
            if held.status != H.PENDING:
                continue
            _close(held, H.EXPIRED, actor="system")
            pipeline.sender_flagged(locked, trigger="sender_expired", actor="system", hold=held)
        expired.append(held)
    return expired


def _open(vendor, hold_id) -> SenderHold:
    held = vendor.sender_holds.select_for_update().filter(pk=hold_id).first()
    if held is None or held.status != H.PENDING:
        raise HoldClosed(f"Hold {hold_id} on {vendor.reference} is not waiting for an answer.")
    return held


def _close(held: SenderHold, status: str, *, actor):
    before = snapshot(held, ["status"])
    held.status = status
    held.decided_at = clock.now()
    held.save(update_fields=["status", "decided_at"])
    record(f"sender.{status}", actor=actor, target=held, before=before, after={
        "status": status, "sender": held.sender, "documents": [d.filename for d in held.documents()],
    })
