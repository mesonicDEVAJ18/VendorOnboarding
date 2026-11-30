"""Vendor-facing views. Every vendor page is reached through a signed link (onboarding.access)."""

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.shortcuts import render
from django.utils import translation
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from . import access, clock, pipeline
from .audit import record
from .emails import render_email
from .gmail import get_gmail_service
from .models import EmailLog
from .rules.packs import pack_for
from .vendor_forms import VendorForm

# At most one new-link email per vendor in this window, however often the button is pressed.
NEW_LINK_THROTTLE = timedelta(minutes=10)


def new_link_purpose(token):
    """Which link to send in place of ``token``.

    A spent form or correction link, a form link once the form is in, or a finished
    onboarding, gets a status link: there is nothing left to fill in. Otherwise the vendor gets the same kind again.
    """
    if token.vendor.status in access.FINAL_STATUSES:
        return access.Purpose.STATUS
    if token.purpose in access.SINGLE_USE and token.used_at is not None:
        return access.Purpose.STATUS
    if token.purpose == access.Purpose.FORM and token.vendor.submissions.exists():
        return access.Purpose.STATUS  # the form is in; a second one would be a correction (Flow 3)
    return access.Purpose(token.purpose)


def _recently_sent(vendor) -> bool:
    return EmailLog.objects.filter(
        vendor=vendor, kind=EmailLog.Kind.NEW_LINK, status=EmailLog.Status.SENT,
        created_at__gte=clock.now() - NEW_LINK_THROTTLE,
    ).exists()


def send_new_link(vendor, purpose) -> EmailLog:
    """Issue a link and email it to the invited address (never any other). Call outside atomic()."""
    link = access.issue(vendor, purpose, actor="vendor")
    with translation.override(vendor.language):
        email = render_email("email/new_link", {
            "vendor": vendor,
            "purpose": purpose,
            "cta_url": link.url,
            "cta_label": _cta_label(purpose),
            "days": settings.VENDOR_LINK_TTL.days,
        })
    return get_gmail_service().send(
        to=vendor.invited_email, subject=email.subject, text=email.text, html=email.html,
        kind=EmailLog.Kind.NEW_LINK, vendor=vendor,
    )


def _cta_label(purpose):
    return {
        access.Purpose.FORM: gettext("Open the form"),
        access.Purpose.CORRECTION: gettext("Fix the flagged fields"),
        access.Purpose.STATUS: gettext("See your status"),
    }[purpose]


@never_cache
@require_POST
def new_link(request, token):
    """The expired/used page's button (issue 1.4): email a fresh link to the invited address.

    Nothing in the request chooses the address. The answer is the same whether a new
    email went out or the 10-minute throttle held it back.
    """
    found = access.find(token)
    if found is None:
        return access.render_link_error(request, access.LinkInvalid(), token)
    vendor = found.vendor
    purpose = new_link_purpose(found)
    throttled = _recently_sent(vendor)

    log = None if throttled else send_new_link(vendor, purpose)
    with transaction.atomic():
        record("access_token.requested", actor="vendor", target=found, after={
            "purpose": purpose, "sent": log is not None and log.status == EmailLog.Status.SENT,
            "throttled": throttled,
        })

    context = {
        "vendor": vendor,
        "masked_email": access.mask_email(vendor.invited_email),
        "link_days": settings.VENDOR_LINK_TTL.days,
        "purpose": purpose,
    }
    if log is not None and log.status == EmailLog.Status.FAILED:
        response = render(request, "vendor/link_expired.html", {
            **context, "token": token, "used": found.used_at is not None, "send_failed": True,
        }, status=503)
    else:
        response = render(request, "vendor/link_sent.html", context)
    response["Referrer-Policy"] = "no-referrer"
    return response


# --- The onboarding form (issue 2.3) -----------------------------------------------------


@access.vendor_link(access.Purpose.FORM)
@require_http_methods(["GET", "POST"])
def vendor_form(request):
    """The form link from the invite. One submission per link; the pipeline judges the details."""
    vendor = request.vendor
    form = VendorForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        values = form.submission_fields(contact_email=vendor.invited_email)
        try:
            submission = pipeline.submit_form(vendor, values, token=request.access_token)
        except (pipeline.FormClosed, access.LinkError):
            raw = request.resolver_match.kwargs["token"]
            return access.render_link_error(request, access.LinkUsed(request.access_token), raw)
        log, status_link = send_form_received(vendor, submission)
        return render(request, "vendor/form_done.html", {
            "vendor": vendor,
            "pack": pack_for(submission.country),
            "status_url": status_link.path,
            "email_sent": log.status == EmailLog.Status.SENT,
            "masked_email": access.mask_email(vendor.invited_email),
        })
    return render(request, "vendor/form.html", {
        "vendor": vendor,
        "form": form,
        "invited_email": vendor.invited_email,
        "india_states": pack_for("IN").states,
    })


def send_form_received(vendor, submission):
    """Confirm the form, list the documents to email, and send a status link.

    Returns (EmailLog, IssuedLink). The new status link replaces the invite's.
    """
    link = access.issue(vendor, access.Purpose.STATUS, actor="system")
    with translation.override(vendor.language):
        email = render_email("email/form_received", {
            "vendor": vendor,
            "pack": pack_for(submission.country),
            "cta_url": link.url,
            "cta_label": gettext("See your status"),
            "days": settings.VENDOR_LINK_TTL.days,
        })
    log = get_gmail_service().send(
        to=vendor.invited_email, subject=email.subject, text=email.text, html=email.html,
        kind=EmailLog.Kind.FORM_RECEIVED, vendor=vendor,
    )
    return log, link
