"""Invite a vendor (issue 2.2, design.pdf §7 Flow 2).

An admin enters the vendor's name, email and language. The vendor gets a
``VND-####`` reference and one email with two links:

- a form link (single use) to fill in their details, and
- a status link (reusable) to follow the pipeline from the moment of the invite.

    vendor, log = invites.invite(name="Acme", email="ops@acme.example", language="en", actor=user)
    if log.status == EmailLog.Status.FAILED: ...   # the vendor exists; resend later

The vendor row and its audit event commit first; the email goes out after the
commit (a send cannot be rolled back).
"""

from django.conf import settings
from django.db import transaction
from django.utils import translation

from . import access
from .audit import record, snapshot
from .emails import render_email
from .gmail import get_gmail_service
from .models import EmailLog, Vendor

INVITED_FIELDS = ["reference", "name", "invited_email", "language", "status"]

# A vendor still in one of these is "in progress": the same address can't be invited twice.
OPEN_STATUSES = frozenset(set(Vendor.Status.values) - set(access.FINAL_STATUSES))


class InviteError(Exception):
    """The invite can't go ahead; the message is shown to the admin."""


def open_vendor_for(email: str) -> Vendor | None:
    """The in-progress vendor already invited at ``email``, if any."""
    return (
        Vendor.objects.filter(invited_email__iexact=email.strip(), status__in=OPEN_STATUSES)
        .order_by("-created_at", "-pk").first()
    )


def invite(*, name: str, email: str, language: str, actor) -> tuple[Vendor, EmailLog]:
    """Create the vendor, then email the invite. Raises InviteError for a duplicate."""
    email = email.strip().lower()
    with transaction.atomic():
        existing = open_vendor_for(email)
        if existing is not None:
            raise InviteError(f"{email} is already onboarding as {existing.reference}.")
        vendor = Vendor.objects.create(
            name=name.strip(), invited_email=email, language=language, invited_by=actor
        )
        record("vendor.invited", actor=actor, target=vendor, after=snapshot(vendor, INVITED_FIELDS))
    return vendor, send_invite(vendor, actor=actor)


def send_invite(vendor: Vendor, *, actor=None) -> EmailLog:
    """Issue fresh form and status links and email them. Call outside ``atomic()``.

    Issuing expires the vendor's earlier links of the same purpose, so a resent
    invite replaces the old one.
    """
    form = access.issue(vendor, access.Purpose.FORM, actor=actor)
    status = access.issue(vendor, access.Purpose.STATUS, actor=actor)
    with translation.override(vendor.language):
        email = render_email("email/invite", {
            "vendor": vendor,
            "cta_url": form.url,
            "cta_label": translation.gettext("Open the form"),
            "status_url": status.url,
            "days": settings.VENDOR_LINK_TTL.days,
        })
    return get_gmail_service().send(
        to=vendor.invited_email, subject=email.subject, text=email.text, html=email.html,
        kind=EmailLog.Kind.INVITE, vendor=vendor,
    )


def resend_invite(vendor: Vendor, *, actor) -> EmailLog:
    """Send the invite again, with new links. Only before the form is in."""
    if vendor.status != Vendor.Status.INVITED:
        raise InviteError(f"{vendor.reference} has already submitted the form; there is no invite to resend.")
    with transaction.atomic():
        record("vendor.invite_resent", actor=actor, target=vendor)
    return send_invite(vendor, actor=actor)
