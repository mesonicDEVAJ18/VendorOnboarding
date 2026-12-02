"""Team pages (always English). Every view is guarded by role (accounts.access)."""

import json
from datetime import datetime

from django import forms
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from accounts import passwords
from accounts import team as team_members
from accounts.access import admin_required, team_required
from accounts.forms import AddMemberForm, ChangeMemberForm

from . import access, analytics, archive, clock, expected, intake, invites, pipeline, rail, review, tracker
from . import views as vendor_views
from .audit import record
from .forms import InviteForm, ReviewForm
from .models import AccessToken, ArchiveEntry, AuditEvent, Decision, EmailLog, Outcome, Submission, Vendor
from .rules import engine
from .rules.packs import tax_value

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
    recent = Vendor.objects.order_by("-created_at", "-pk")[:RECENT_INVITES]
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
        if key == "matches" and isinstance(value, list):
            # Document checks (epic #84): one line per comparison.
            for row in value:
                read = _shown(row.get("read")) or "nothing read"
                pairs.append((row.get("label", ""), f"declared {_shown(row.get('declared'))} · read {read} · "
                              f"{MATCH_STATES.get(row.get('result'), row.get('result', ''))}"))
            continue
        if isinstance(value, dict):
            value = "; ".join(f"{k}: {_shown(v)}" for k, v in value.items()) or "—"
        elif isinstance(value, list):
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
    """One verification run on a vertical rail (#62): six stages then the decision.

    ``?stage=N`` (0–5, 6 = decision) selects a step and moves the progress cursor there,
    so Prev/Next and stage links step through without JS. With no ``?stage`` the whole run
    shows and the first stage that didn't pass is selected. static/js/step_through.js does
    the same in the page (Play, arrow keys) and keeps the URL in step.
    """
    vendor = get_object_or_404(Vendor, reference=reference)
    submission = get_object_or_404(Submission, vendor=vendor, version=version)
    decision = submission.decisions.order_by("-created_at", "-pk").first()
    base = reverse("step_through", args=[reference, version])

    steps, panels = [], []
    for view in engine.stage_views(submission):
        index = view.stage.value
        checks = []
        for result in view.results:
            registered = engine.get_check(result.code)
            checks.append({
                "code": result.code, "title": registered.title if registered else result.code,
                "rule": registered.rule if registered else "", "outcome": result.outcome, "note": result.internal_note, "vendor_message": result.vendor_message,
                "fields": result.fields, "evidence": _evidence_pairs(result.evidence), "duration_us": result.duration_us,
            })
        ran = {r.code for r in view.results}
        pending = sum(1 for c in engine.REGISTRY if c.stage == index and c.code not in ran)
        duration = sum(c["duration_us"] for c in checks)
        node = rail.stage_node(view)
        if node == "none":
            note = "No checks at this stage yet"
        elif node == "waiting":
            note = "Waiting for documents"
        else:
            note = f"{len(checks)} check{'s' if len(checks) != 1 else ''} · {duration} µs"
            if pending:
                note += f" · {pending} waiting for documents"
        label = {"none": "—", "waiting": "Waiting", "na": "N/A"}.get(node, node.capitalize())
        steps.append({"index": index, "counter": view.counter, "name": view.stage.label, "node": node,
                      "label": label, "note": note, "href": f"{base}?stage={index}"})
        panels.append({"index": index, "counter": f"{view.counter} {view.stage.label.upper()}", "name": view.stage.label,
                       "node": node, "label": label, "note": note, "checks": checks, "pending": pending})
    steps.append({
        "index": rail.DECISION, "counter": "", "name": "Decision", "node": "decided" if decision else "waiting",
        "status": decision.status if decision else None, "label": "Waiting",
        "note": (f"{'Reviewer' if decision.decided_by else 'System'} · {timezone.localtime(decision.created_at):%d %b, %H:%M}"
                 if decision else "No decision until documents arrive"),
        "href": f"{base}?stage={rail.DECISION}",
    })

    try:
        requested = min(max(int(request.GET["stage"]), 0), rail.DECISION)
    except (KeyError, ValueError):
        requested = None
    first_open = next((p["index"] for p in panels if p["node"] in ("fix", "review", "reject")), rail.DECISION)
    selected = first_open if requested is None else requested
    cursor = rail.DECISION if requested is None else requested
    rail.finish(steps, cursor=cursor, selected=selected)

    results = [c for p in panels for c in p["checks"]]
    return render(request, "team/step_through.html", {
        "vendor": vendor,
        "submission": submission,
        "runs": vendor.submissions.order_by("version").values_list("version", "kind"),
        "steps": steps,
        "panels": panels,
        "selected": selected,
        "prev_href": f"{base}?stage={selected - 1}" if selected > 0 else "",
        "next_href": f"{base}?stage={selected + 1}" if selected < rail.DECISION else "",
        "decision": decision,
        "check_count": len(results),
        "outcome_counts": {o: sum(c["outcome"] == o for c in results) for o in Outcome.values},
        "total_us": sum(c["duration_us"] for c in results),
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
    vendors = filters.apply(Vendor.objects.order_by("-created_at", "-pk"))
    shown = tracker.rows(vendors[:TRACKER_LIMIT])
    return render(request, "team/tracker.html", {
        "filters": filters,
        "rows": shown,
        "matching": vendors.count(),
        "kpis": tracker.kpis(),
        "filtered": bool(request.GET),
    })


@team_required
def analytics_view(request):
    """Pipeline, speed, problems and telemetry metrics (issue 4.6, design.pdf §10)."""
    return render(request, "team/analytics.html", {"report": analytics.report()})


PACK_NAMES = {"IN": "India", "GENERIC": "Other countries"}


@team_required
def check_catalogue(request):
    """Every check (#93): its stage, rule, authority, kind, possible outcomes and rule packs."""
    registered = engine.checks()
    stages = [{
        "counter": f"{stage.value + 1}/{len(engine.STAGE_ORDER)} {stage.label.upper()}",
        "name": stage.label,
        "checks": [{"check": c, "packs": [PACK_NAMES[p] for p in c.packs]} for c in registered if c.stage == stage],
    } for stage in engine.STAGE_ORDER]
    return render(request, "team/check_catalogue.html", {
        "stages": stages, "total": len(registered), "kinds": engine.KINDS,
    })


@team_required
def vendor_detail(request, reference):
    """One vendor: summary, version history (each run), documents, emails and the audit trail."""
    vendor = get_object_or_404(Vendor, reference=reference)
    events = AuditEvent.objects.filter(vendor=vendor).select_related("actor_user").order_by("-created_at", "-pk")
    items = expected.expected_changes(vendor)
    return render(request, "team/vendor_detail.html", {
        "vendor": vendor,
        "expected": items,
        "expected_in": sum(item.received for item in items),
        "row": tracker.rows(Vendor.objects.filter(pk=vendor.pk))[0],
        "versions": tracker.versions(vendor),
        "documents": vendor.documents.order_by("-created_at", "-pk"),
        "archive": archive_cards(vendor),
        "emails": vendor.emails.order_by("-created_at", "-pk"),
        "requests": vendor.resubmission_requests.select_related("submission").order_by("-created_at", "-pk"),
        "events": events[:100],
        "event_count": events.count(),
        "can_resend": request.user.is_admin_role and vendor.status == Vendor.Status.INVITED,
    })


def archive_cards(vendor) -> list:
    """The archive summary (11.6): each document's latest entry, newest document first."""
    from datetime import datetime  # noqa: PLC0415

    latest = {}
    for entry in ArchiveEntry.objects.filter(document__vendor=vendor).select_related("document", "submission") \
            .order_by("-submission__version", "-pk"):
        latest.setdefault(entry.document_id, entry)
    cards = sorted(latest.values(), key=lambda e: (e.document.created_at, e.document_id), reverse=True)
    for entry in cards:
        for key, attr in (("received_at", "received"), ("read_at", "read_at")):
            source = entry.file if key == "received_at" else entry.reading
            try:
                setattr(entry, attr, datetime.fromisoformat(source.get(key) or ""))
            except ValueError:
                setattr(entry, attr, None)
    return cards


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


# --- Review queue and manual review (issue 4.3) ----------------------------------------------

# Evidence shown side by side: code -> (left heading, right heading, [(row label, left key, right key)]).
# Any other check pairs its ``<key>_before`` / ``<key>_after`` evidence (RISK_DETAILS_CHANGED).
SIDE_BY_SIDE = {
    "CROSS_PAN_GSTIN": ("Declared", "Inside the GSTIN", [("PAN", "pan", "pan_in_gstin")]),
    "CROSS_HOLDER_NAME": ("Bank account holder", "Company", [
        ("Name", "holder", "legal_name"), ("Normalised", "holder_normalised", "legal_normalised")]),
    "INTAKE_SENDER": ("Sent from", "Invited address", [("Email", "senders", "invited")]),
    "RISK_SANCTIONS": ("Vendor", "Sanctions list", [
        ("Legal name", "legal_name", "legal_name_matched"), ("Trade name", "trade_name", "trade_name_matched"),
        ("Account holder", "account_holder_name", "account_holder_name_matched")]),
    "CROSS_BANK_ABROAD": ("Bank account", "Company", [("Country", "bank_country", "registered_in")]),
    "CROSS_PAN_NAME": ("PAN", "Legal name", [("Letter", "pan_letter", "name_letter"), ("Value", "pan", "legal_name")]),
}
MATCH_STATES = {"match": "match", "mismatch": "mismatch", "not_found": "not found"}
REVIEW_HISTORY = 10


def _shown(value) -> str:
    if isinstance(value, list):
        return " / ".join(str(v) for v in value)
    return "" if value is None else str(value)


def flag_view(result) -> dict:
    """One review/reject result for the review page, with its evidence paired up where it compares."""
    registered = engine.get_check(result.code)
    evidence = dict(result.evidence or {})
    comparisons = []
    if isinstance(evidence.get("matches"), list):
        # Document checks (epic #84): what was declared next to what the document says.
        left, right = "Declared", "Read from the document"
        for row in evidence.pop("matches"):
            state = MATCH_STATES.get(row.get("result"), row.get("result", ""))
            comparisons.append({"label": f"{row.get('label', '')} ({state})", "left": _shown(row.get("declared")),
                                "right": _shown(row.get("read")) or "nothing read"})
    elif result.code in SIDE_BY_SIDE:
        left, right, rows = SIDE_BY_SIDE[result.code]
        for label, left_key, right_key in rows:
            if left_key in evidence or right_key in evidence:
                comparisons.append({"label": label, "left": _shown(evidence.pop(left_key, "")),
                                    "right": _shown(evidence.pop(right_key, ""))})
    else:
        left, right = "Earlier runs", "This run"
        for key in [k for k in evidence if k.endswith("_before")]:
            name = key.removesuffix("_before")
            comparisons.append({"label": name.replace("_", " ").capitalize(), "left": _shown(evidence.pop(key)),
                                "right": _shown(evidence.pop(f"{name}_after", ""))})
    return {
        "code": result.code, "title": registered.title if registered else result.code, "outcome": result.outcome,
        "rule": registered.rule if registered else "", "counter": tracker.stage_label(result.stage), "note": result.internal_note,
        "comparisons": comparisons, "left_heading": left, "right_heading": right,
        "other": _evidence_pairs(evidence),
    }


@team_required
def review_queue(request):
    """Every vendor under review, longest waiting first, and the latest reviewer decisions."""
    decided = Decision.objects.filter(decided_by__isnull=False).select_related("vendor", "decided_by") \
        .order_by("-created_at", "-pk")[:REVIEW_HISTORY]
    return render(request, "team/review_queue.html", {"items": review.queue(), "decided": decided})


def bank_branch(submission) -> dict | None:
    """The run's IFSC as FORMAT_BANK_ID found it on the RBI list (#88): stored evidence, not a new lookup."""
    if submission is None or submission.bank_id_type != "ifsc" or not submission.bank_id_value:
        return None
    result = submission.check_results.filter(code="FORMAT_BANK_ID").first()
    evidence = result.evidence if result else {}
    found = {"ifsc": submission.bank_id_value, "list": evidence.get("ifsc_list")}
    if evidence.get("bank"):
        found["place"] = ", ".join(p for p in (evidence.get("bank"), evidence.get("branch"), evidence.get("city"),
                                               evidence.get("state")) if p)
        found["micr"] = evidence.get("micr") or ""
    elif result is None:
        found["missing"] = "Not checked in this run."
    elif found["list"] is None:
        found["missing"] = "Not checked: no RBI IFSC list was imported."
    else:
        found["missing"] = "Not on the RBI IFSC list."
    return found


def _render_review(request, vendor, form=None, status=200):
    flagged = review.flagged_decision(vendor)
    submission = flagged.submission if flagged else pipeline.latest_submission(vendor)
    previous = vendor.submissions.filter(version__lt=submission.version).order_by("-version").first() \
        if submission else None
    under_review = vendor.status == Vendor.Status.UNDER_REVIEW
    return render(request, "team/review_detail.html", {
        "vendor": vendor,
        "submission": submission,
        "since": review.in_review_since(vendor) if under_review else None,
        "flags": [flag_view(r) for r in review.flags(flagged)],
        "changes": version_changes(submission) if previous else [],
        "previous_version": previous.version if previous else None,
        "edited": edited_prefills(submission),
        "history": vendor.decisions.select_related("decided_by", "submission").order_by("-created_at", "-pk"),
        "holds": _holds(vendor),
        "bank": bank_branch(submission),
        "form": form or ReviewForm(),
        "can_decide": under_review and request.user.has_perm("onboarding.add_decision"),
    }, status=status)


def edited_prefills(submission) -> list[dict]:
    """Values pre-filled from a document that the vendor changed before submitting (11.5): worth a look."""
    if submission is None:
        return []
    rows = []
    for field, source in sorted((submission.field_sources or {}).items()):
        if isinstance(source, dict) and source.get("source") == "edited":
            if field.startswith("tax_ids."):
                declared = tax_value(submission, field.split(".", 1)[1])
            else:
                declared = getattr(submission, field, "")
            rows.append({"field": field.replace("tax_ids.", "").replace("_", " "), "document": source.get("document", ""),
                         "read": source.get("read", ""), "declared": declared})
    return rows


def _holds(vendor):
    found = list(vendor.sender_holds.order_by("-created_at", "-pk"))
    for hold in found:
        hold.files = list(hold.documents())
    return found


@team_required
def review_detail(request, reference):
    """One vendor's flags with the evidence side by side, the diff between runs, and the decision form."""
    return _render_review(request, get_object_or_404(Vendor, reference=reference))


@team_required
@require_POST
def review_decide(request, reference):
    """Approve or reject a vendor under review, with a note. The result email and archive follow the commit."""
    if not request.user.has_perm("onboarding.add_decision"):
        raise PermissionDenied
    vendor = get_object_or_404(Vendor, reference=reference)
    form = ReviewForm(request.POST)
    if not form.is_valid():
        return _render_review(request, vendor, form, status=400)
    before = vendor.get_status_display()
    try:
        decision = review.decide(vendor, status=form.cleaned_data["status"], notes=form.cleaned_data["notes"],
                                 actor=request.user)
    except review.ReviewClosed as error:
        messages.error(request, str(error))
        return redirect("review_detail", reference)
    email = "approval" if decision.status == Decision.Status.APPROVED else "rejection"
    messages.success(request, f"{vendor.reference} {vendor.name}: {before} → {decision.get_status_display()}. "
                              f"The {email} email goes to {vendor.invited_email}, then the record is archived.")
    return redirect("review_queue")


# --- Team page (issue 7.5): team members and vendor links, admins only -----------------------

LINK_PAGE_SIZE = 20
LINK_STATES = [("", "Any state"), ("live", "Live"), ("used", "Used"), ("expired", "Expired")]


class LinkFilter(forms.Form):
    vendor = forms.CharField(required=False, label="Vendor",
                             widget=forms.TextInput(attrs={"placeholder": "VND-0042 or email"}))
    state = forms.ChoiceField(required=False, choices=LINK_STATES, label="State")
    purpose = forms.ChoiceField(required=False, label="Purpose",
                                choices=[("", "Any purpose"), *AccessToken.Purpose.choices])


def _used_links():
    return Q(purpose__in=access.SINGLE_USE, used_at__isnull=False)


def _filtered_links(request):
    filters = LinkFilter(request.GET or None)
    links = AccessToken.objects.select_related("vendor")
    if filters.is_valid():
        data = filters.cleaned_data
        if term := data["vendor"].strip():
            links = links.filter(Q(vendor__reference__iexact=term) | Q(vendor__invited_email__icontains=term)
                                 | Q(vendor__name__icontains=term))
        if data["purpose"]:
            links = links.filter(purpose=data["purpose"])
        now = clock.now()
        if data["state"] == "live":
            links = links.filter(expires_at__gt=now).exclude(_used_links())
        elif data["state"] == "used":
            links = links.filter(_used_links())
        elif data["state"] == "expired":
            links = links.filter(expires_at__lte=now).exclude(_used_links())
    return filters, links.order_by("-created_at", "-pk")


@admin_required
@require_http_methods(["GET", "POST"])
def team_page(request):
    """Team members (add, edit, set-password links) and every vendor link (expire, email a new one)."""
    form = AddMemberForm(request.POST or None, request_user=request.user)
    if request.method == "POST" and form.is_valid():
        member = team_members.add_member(form, actor=request.user)
        messages.success(request, f"Added {member.email} as {member.get_role_display().lower()}. Set-password link "
                                  f"emailed; it works for {passwords.link_lifetime_days()} days.")
        return redirect("team")
    members = list(get_user_model().objects.order_by("-is_active", "email"))
    for member in members:
        member.manageable = team_members.can_manage(request.user, member)
    filters, links = _filtered_links(request)
    page = Paginator(links, LINK_PAGE_SIZE).get_page(request.GET.get("page"))
    for token in page.object_list:
        token.state = access.state(token)
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "team/team.html", {
        "form": form,
        "members": members,
        "active_count": sum(m.is_active for m in members),
        "filters": filters,
        "page": page,
        "query": query.urlencode(),
        "live_count": AccessToken.objects.filter(expires_at__gt=clock.now()).exclude(_used_links()).count(),
        "password_days": passwords.link_lifetime_days(),
    })


def _manageable_member(request, pk):
    member = get_object_or_404(get_user_model(), pk=pk)
    if not team_members.can_manage(request.user, member):
        raise PermissionDenied("Break-glass superusers are managed from the command line.")
    return member


@admin_required
@require_http_methods(["GET", "POST"])
def team_member(request, pk):
    member = _manageable_member(request, pk)
    form = ChangeMemberForm(request.POST or None, instance=member, request_user=request.user)
    if request.method == "POST" and form.is_valid():
        if form.has_changed():
            team_members.change_member(form, actor=request.user)
            messages.success(request, f"Saved {member.email}.")
        return redirect("team")
    return render(request, "team/member.html", {"member": member, "form": form})


@admin_required
@require_POST
def team_member_link(request, pk):
    member = _manageable_member(request, pk)
    log = team_members.send_link(member, actor=request.user)
    if log is None:
        messages.warning(request, f"{member.email} is switched off. Switch them on first.")
    elif log.status == EmailLog.Status.SENT:
        messages.success(request, f"Set-password link emailed to {member.email}. It works for "
                                  f"{passwords.link_lifetime_days()} days.")
    else:
        messages.error(request, f"Couldn't email {member.email}. Try again shortly.")
    return redirect("team")


@admin_required
@require_POST
def team_link_expire(request, pk):
    token = get_object_or_404(AccessToken.objects.select_related("vendor"), pk=pk)
    if access.expire(token, actor=request.user):
        messages.success(request, f"{token.get_purpose_display()} link for {token.vendor.reference} expired. "
                                  "It no longer opens.")
    else:
        messages.info(request, f"That {token.get_purpose_display().lower()} link for {token.vendor.reference} "
                               "was already used or expired.")
    return redirect(_safe_next(request) or "team")


@admin_required
@require_POST
def team_link_send(request, pk):
    """Email a fresh link in place of this one, to the invited address only (as the vendor's own
    "Email me a new link", without its throttle). The purpose follows the vendor's state."""
    token = get_object_or_404(AccessToken.objects.select_related("vendor"), pk=pk)
    vendor = token.vendor
    purpose = vendor_views.new_link_purpose(token)
    log = vendor_views.send_new_link(vendor, purpose, actor=request.user)
    sent = log.status == EmailLog.Status.SENT
    with transaction.atomic():
        record("access_token.resent", actor=request.user, target=token, after={
            "purpose": purpose, "sent": sent, "email_log": log.pk,
        })
    label = access.Purpose(purpose).label.lower()
    if sent:
        messages.success(request, f"New {label} link emailed to {vendor.invited_email} ({vendor.reference}). "
                                  f"It works for {settings.VENDOR_LINK_TTL.days} days.")
    else:
        messages.error(request, f"Couldn't email {vendor.invited_email}. Try again shortly.")
    return redirect(_safe_next(request) or "team")
