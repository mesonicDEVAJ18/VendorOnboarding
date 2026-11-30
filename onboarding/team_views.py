"""Team pages (always English). Every view is guarded by role (accounts.access)."""

from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from accounts.access import admin_required, team_required

from . import archive, intake, invites
from .forms import InviteForm
from .models import EmailLog, Vendor

RECENT_INVITES = 8


def _report_send(request, vendor, log, verb):
    if log.status == EmailLog.Status.SENT:
        messages.success(request, f"{verb} {vendor.invited_email} as {vendor.reference}. Links work for "
                                  f"{settings.VENDOR_LINK_TTL.days} days.")
    else:
        messages.error(request, f"{vendor.reference} is saved, but the email to {vendor.invited_email} failed. "
                                f"Resend it in a few minutes.")


@admin_required
@require_http_methods(["GET", "POST"])
def invite_vendor(request):
    """Issue 2.2: create the vendor and email the form and status links."""
    form = InviteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            vendor, log = invites.invite(
                name=form.cleaned_data["name"], email=form.cleaned_data["email"],
                language=form.cleaned_data["language"], actor=request.user,
            )
        except invites.InviteError as error:
            form.add_error("email", str(error))
        else:
            _report_send(request, vendor, log, "Invite emailed to")
            return redirect("invite_vendor")
    recent = Vendor.objects.order_by("-created_at")[:RECENT_INVITES]
    return render(request, "team/invite.html", {
        "form": form,
        "recent": recent,
        "invited_total": Vendor.objects.count(),
        "link_days": settings.VENDOR_LINK_TTL.days,
    })


@admin_required
@require_POST
def resend_invite(request, reference):
    vendor = get_object_or_404(Vendor, reference=reference)
    try:
        log = invites.resend_invite(vendor, actor=request.user)
    except invites.InviteError as error:
        messages.error(request, str(error))
    else:
        _report_send(request, vendor, log, "Invite emailed again to")
    return redirect(_safe_next(request) or "invite_vendor")


def _safe_next(request) -> str:
    url = request.POST.get("next", "")
    ok = url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}, require_https=request.is_secure())
    return url if ok else ""


@team_required
@require_POST
def check_inbox(request):
    """Issue 2.5: the team's "Check inbox" button. Throttled; Gmail failures are shown, not raised."""
    result = intake.poll()
    if result.throttled:
        messages.info(request, f"The inbox was checked under {intake.TEAM_THROTTLE} seconds ago. Try again shortly.")
    elif result.error:
        messages.error(request, "Gmail didn't answer. Nothing was lost; try again in a minute.")
    else:
        messages.success(request, f"Inbox checked: {len(result.processed)} new email(s), "
                                  f"{result.documents} document(s).")
    return redirect(_safe_next(request) or "home")


@team_required
def record_pack(request, reference):
    """Issue 2.7: the record pack zip, built now (files fetched from Gmail and hash-checked)."""
    vendor = get_object_or_404(Vendor, reference=reference)
    content = archive.record_pack(vendor, actor=request.user)
    response = HttpResponse(content, content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="{vendor.reference}-record-pack.zip"'
    response["Cache-Control"] = "no-store"
    return response
