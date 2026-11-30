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
from .models import EmailLog, Submission, Vendor
from .rules import engine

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


# --- Stage step-through (issue 2.10) -------------------------------------------------------


def _evidence_pairs(evidence: dict) -> list[tuple[str, str]]:
    pairs = []
    for key, value in (evidence or {}).items():
        if isinstance(value, list):
            value = ", ".join(str(v) for v in value) or "—"
        pairs.append((key.replace("_", " "), "—" if value in (None, "") else str(value)))
    return pairs


def version_changes(submission) -> list[dict]:
    """What changed from the previous version: field, before, after (documents as names)."""
    previous = submission.vendor.submissions.filter(version__lt=submission.version).order_by("-version").first()
    changes = []
    for name in submission.changed_fields:
        if name.startswith("documents."):
            changes.append({"field": f"{name.split('.', 1)[1]} document", "before": "", "after": "received"})
        elif previous is not None:
            changes.append({"field": name.replace("_", " "), "before": getattr(previous, name, ""),
                            "after": getattr(submission, name, "")})
    return changes


@team_required
def step_through(request, reference, version):
    """Every check of one run, stage by stage. ?stage=N reveals stages 0..N (Prev/Next), none = all."""
    vendor = get_object_or_404(Vendor, reference=reference)
    submission = get_object_or_404(Submission, vendor=vendor, version=version)
    views = engine.stage_views(submission)
    try:
        current = min(max(int(request.GET["stage"]), 0), len(views) - 1)
    except (KeyError, ValueError):
        current = None
    stages = []
    for view in views:
        checks = []
        for result in view.results:
            registered = engine.get_check(result.code)
            checks.append({
                "code": result.code, "title": registered.title if registered else result.code,
                "outcome": result.outcome, "note": result.internal_note, "vendor_message": result.vendor_message,
                "fields": result.fields, "evidence": _evidence_pairs(result.evidence), "duration_us": result.duration_us,
            })
        index = view.stage.value
        ran = {r.code for r in view.results}
        pending = sum(1 for c in engine.REGISTRY if c.stage == index and c.code not in ran)
        stages.append({
            "pending": pending,
            "index": index, "counter": view.counter, "name": view.stage.label, "outcome": view.outcome,
            "waiting": view.waiting and not view.results, "has_checks": view.has_checks, "checks": checks,
            "duration_us": sum(c["duration_us"] for c in checks),
            "revealed": current is None or index <= current, "open": current is None or index == current,
        })
    decision = submission.decisions.order_by("-created_at").first()
    return render(request, "team/step_through.html", {
        "vendor": vendor,
        "submission": submission,
        "versions": vendor.submissions.order_by("version").values_list("version", "kind"),
        "stages": stages,
        "current": current,
        "prev_stage": None if current in (None, 0) else current - 1,
        "next_stage": 0 if current is None else (current + 1 if current < len(stages) - 1 else None),
        "decision": decision,
        "check_count": sum(len(s["checks"]) for s in stages),
        "total_us": sum(s["duration_us"] for s in stages),
        "changes": version_changes(submission) if submission.version > 1 else [],
    })
