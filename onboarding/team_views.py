"""Team pages (always English). Every view is guarded by role (accounts.access)."""

import json
from datetime import datetime

from django import forms
from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from accounts.access import admin_required, team_required

from . import archive, clock, intake, invites, tracker
from .audit import record
from .forms import InviteForm
from .models import AuditEvent, EmailLog, Submission, Vendor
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
    """The team's "Check inbox" button (2.5). The notice always says when the check ran and
    what it changed. A repeat click within the throttle reports that same check, with its
    time, instead of a stale "checked recently" (#60)."""
    result = intake.poll()
    if not result.throttled:
        summary = result.summary()
    elif result.last and result.last.get("finished"):
        summary = result.last
    elif result.last:
        messages.info(request, f"A check started at {_clock_time(result.last['started'])} is still running. "
                               "Reload in a moment for its result.")
        return redirect(_safe_next(request) or "home")
    else:
        messages.info(request, "The inbox was just checked. Reload in a moment.")
        return redirect(_safe_next(request) or "home")
    text = inbox_notice(summary)
    (messages.error if summary.get("error") else messages.success)(request, text)
    return redirect(_safe_next(request) or "home")


def _clock_time(iso: str) -> str:
    return timezone.localtime(datetime.fromisoformat(iso)).strftime("%H:%M:%S")


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def inbox_notice(summary: dict) -> str:
    """'Inbox checked at 20:51:03: 1 new email, 3 documents. VND-0003: Submitted → Approved.'"""
    when = _clock_time(summary["started"])
    if summary.get("error"):
        return f"Gmail didn't answer at {when}. Nothing was lost; try again in a minute."
    processed, documents = summary.get("processed", 0), summary.get("documents", 0)
    text = f"Inbox checked at {when}: " + (
        f"{_plural(processed, 'new email')}, {_plural(documents, 'document')}." if processed else "no new email."
    )
    labels = dict(Vendor.Status.choices)
    for reference, before, after in summary.get("changes", []):
        text += f" {reference}: {labels.get(before, before)} → {labels.get(after, after)}."
    return text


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


# --- Onboarding tracker (issue 2.11) ---------------------------------------------------------


class TrackerFilter(forms.Form):
    status = forms.ChoiceField(required=False, choices=[("", "All statuses"), *Vendor.Status.choices])
    since = forms.DateField(required=False, label="From", widget=forms.DateInput(attrs={"type": "date"}))
    until = forms.DateField(required=False, label="To", widget=forms.DateInput(attrs={"type": "date"}))

    def apply(self, vendors):
        if not self.is_valid():
            return vendors
        data = self.cleaned_data
        if data["status"]:
            vendors = vendors.filter(status=data["status"])
        if data["since"]:
            vendors = vendors.filter(created_at__date__gte=data["since"])
        if data["until"]:
            vendors = vendors.filter(created_at__date__lte=data["until"])
        return vendors


TRACKER_LIMIT = 300


@team_required
def tracker_view(request):
    """Every vendor with its stage, status, reason and last action; filter by status and invite date."""
    filters = TrackerFilter(request.GET or None)
    vendors = filters.apply(Vendor.objects.order_by("-created_at"))
    shown = tracker.rows(vendors[:TRACKER_LIMIT])
    return render(request, "team/tracker.html", {
        "filters": filters,
        "rows": shown,
        "matching": vendors.count(),
        "kpis": tracker.kpis(),
        "filtered": bool(request.GET),
    })


@team_required
def vendor_detail(request, reference):
    """One vendor: summary, version history (each run), documents, emails and the audit trail."""
    vendor = get_object_or_404(Vendor, reference=reference)
    events = AuditEvent.objects.filter(vendor=vendor).select_related("actor_user").order_by("-created_at", "-pk")
    return render(request, "team/vendor_detail.html", {
        "vendor": vendor,
        "row": tracker.rows(Vendor.objects.filter(pk=vendor.pk))[0],
        "versions": tracker.versions(vendor),
        "documents": vendor.documents.order_by("-created_at"),
        "emails": vendor.emails.order_by("-created_at", "-pk"),
        "events": events[:100],
        "event_count": events.count(),
        "can_resend": request.user.is_admin_role and vendor.status == Vendor.Status.INVITED,
    })


class AuditFilter(forms.Form):
    vendor = forms.CharField(required=False, label="Vendor", widget=forms.TextInput(attrs={"placeholder": "VND-0042"}))
    action = forms.CharField(required=False, label="Action", widget=forms.TextInput(attrs={"placeholder": "decision."}))
    actor = forms.ChoiceField(required=False, choices=[("", "Anyone"), *AuditEvent.Actor.choices])
    since = forms.DateField(required=False, label="From", widget=forms.DateInput(attrs={"type": "date"}))


AUDIT_PAGE_SIZE = 20


def _filtered_events(request):
    """The audit events matching the page's filters (shared by the page and the .log download)."""
    filters = AuditFilter(request.GET or None)
    events = AuditEvent.objects.select_related("actor_user", "vendor")
    applied = {}
    if filters.is_valid():
        data = filters.cleaned_data
        if data["vendor"]:
            events = events.filter(vendor__reference__iexact=data["vendor"].strip())
        if data["action"]:
            events = events.filter(action__startswith=data["action"].strip().lower())
        if data["actor"]:
            events = events.filter(actor_type=data["actor"])
        if data["since"]:
            events = events.filter(created_at__date__gte=data["since"])
        applied = {key: str(value) for key, value in data.items() if value}
    return filters, events, applied


@team_required
def audit_trail(request):
    """Every audit event, newest first, filterable and paginated (20 a page)."""
    filters, events, _ = _filtered_events(request)
    page = Paginator(events.order_by("-created_at", "-pk"), AUDIT_PAGE_SIZE).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "team/audit_trail.html", {
        "filters": filters, "page": page, "query": query.urlencode(),
    })


def log_line(event) -> str:
    """One event as one line: time, vendor, actor, action, before, after."""
    when = timezone.localtime(event.created_at).isoformat(timespec="seconds")
    vendor = event.vendor.reference if event.vendor else "-"
    actor = event.actor_user.email if event.actor_user else event.actor_type

    def compact(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)

    return f"{when}  {vendor}  {actor}  {event.action}  before={compact(event.before)}  after={compact(event.after)}\n"


@team_required
def audit_trail_log(request):
    """Every event matching the filters (not just one page), oldest first, as a plain-text .log."""
    _, events, applied = _filtered_events(request)
    events = events.order_by("created_at", "pk")
    count = events.count()
    with transaction.atomic():
        record("audit.exported", actor=request.user, after={"filters": applied, "events": count, "format": "log"})
    now = timezone.localtime(clock.now())
    header = (f"# Vendor Onboarding audit trail · exported {now.isoformat(timespec='seconds')} by {request.user.email}"
              f" · {count} event{'s' if count != 1 else ''}"
              f" · filters: {', '.join(f'{k}={v}' for k, v in applied.items()) or 'none'}\n")

    def lines():
        yield header
        for event in events.iterator(chunk_size=500):
            yield log_line(event)

    response = StreamingHttpResponse(lines(), content_type="text/plain; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="audit-trail-{now:%Y%m%d-%H%M}.log"'
    response["Cache-Control"] = "no-store"
    return response
