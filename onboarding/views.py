"""Vendor-facing views. Every vendor page is reached through a signed link (onboarding.access)."""

from datetime import timedelta

from django import forms as django_forms
from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import translation
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext, gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from . import access, clock, expected, holds, intake, outcomes, pipeline, prefill, rail, renewals
from .audit import record, snapshot
from .emails import render_email
from .gmail import get_gmail_service
from .models import EmailLog, Outcome, Submission, Vendor
from .rules import engine
from .rules.packs import GENERIC, INDIA, pack_for
from .vendor_forms import (
    RenewalForm, ResubmissionRequestForm, VendorForm, correction_values, initial_from, unlocked_fields,
)

# At most one new-link email per vendor in this window, however often the button is pressed.
NEW_LINK_THROTTLE = timedelta(minutes=10)


def new_link_purpose(token):
    """Which link to send in place of ``token``.

    A spent form or correction link, a form link once the form is in, a correction
    link once nothing needs fixing, or a finished onboarding, gets a status link:
    there is nothing left to fill in. Otherwise the vendor gets the same kind again.
    A renewal link gets another while a renewal is open (5.4), else a status link.
    """
    if token.purpose == access.Purpose.RENEWAL:
        return access.Purpose.RENEWAL if expected.renewing(token.vendor) else access.Purpose.STATUS
    if token.vendor.status in access.FINAL_STATUSES:
        return access.Purpose.STATUS
    if token.purpose in access.SINGLE_USE and token.used_at is not None:
        return access.Purpose.STATUS
    if token.purpose == access.Purpose.FORM and token.vendor.submissions.exists():
        return access.Purpose.STATUS  # the form is in; a second one would be a correction (Flow 3)
    if token.purpose == access.Purpose.CORRECTION and token.vendor.status != Vendor.Status.ACTION_NEEDED:
        return access.Purpose.STATUS  # nothing is waiting to be fixed any more
    return access.Purpose(token.purpose)


def _recently_sent(vendor) -> bool:
    return EmailLog.objects.filter(
        vendor=vendor, kind=EmailLog.Kind.NEW_LINK, status=EmailLog.Status.SENT,
        created_at__gte=clock.now() - NEW_LINK_THROTTLE,
    ).exists()


def send_new_link(vendor, purpose, *, actor="vendor") -> EmailLog:
    """Issue a link and email it to the invited address (never any other). Call outside atomic().

    The vendor asks from the expired-link page; an admin can send one from the Team page (7.5).
    """
    link = access.issue(vendor, purpose, actor=actor)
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
        access.Purpose.RENEWAL: gettext("Enter the new expiry date"),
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
    def page():
        if log is not None and log.status == EmailLog.Status.FAILED:
            return render(request, "vendor/link_expired.html", {
                **context, "token": token, "used": found.used_at is not None, "send_failed": True,
            }, status=503)
        return render(request, "vendor/link_sent.html", context)

    response = access.in_vendor_language(vendor, page)
    response["Referrer-Policy"] = access.REFERRER_POLICY
    return response


# --- The language switcher (issue 6.1) ----------------------------------------------------


def _same_site_vendor_path(request, target) -> bool:
    return bool(target) and target.startswith("/v/") and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
    )


@never_cache
@require_POST
def vendor_language(request, token):
    """The header's language switcher: works from any live link, whatever its purpose.

    The choice is saved on the vendor, so later pages, emails and check messages follow
    it. Messages already written (earlier runs, sent emails) keep their language.
    """
    found = access.find(token)
    if found is None:
        return access.render_link_error(request, access.LinkInvalid(), token)
    try:
        link = access.resolve(token, found.purpose)
    except access.LinkError as error:
        return access.render_link_error(request, error, token)

    language = request.POST.get("language", "")
    if language in dict(settings.LANGUAGES):
        with transaction.atomic():
            vendor = Vendor.objects.select_for_update().get(pk=link.vendor_id)
            if vendor.language != language:
                before = snapshot(vendor, ["language"])
                vendor.language = language
                vendor.save(update_fields=["language"])
                record("vendor.language_changed", actor="vendor", target=vendor, before=before,
                       after=snapshot(vendor, ["language"]))

    target = request.POST.get("next", "")
    if not _same_site_vendor_path(request, target):
        target = access.link_path(link.purpose, token)
    response = redirect(target)
    response["Referrer-Policy"] = access.REFERRER_POLICY
    return response


# --- The onboarding form (issue 2.3) -----------------------------------------------------


@access.vendor_link(access.Purpose.FORM)
@require_http_methods(["GET", "POST"])
def vendor_form(request):
    """The form link from the invite. One submission per link; the pipeline judges the details."""
    vendor = request.vendor
    if vendor.status in access.FINAL_STATUSES:
        # Closed (e.g. auto-closed with the final warning's link still live, 7.2): nothing to fill in.
        raw = request.resolver_match.kwargs["token"]
        return access.render_link_error(request, access.LinkUsed(request.access_token), raw)
    if request.method == "POST":
        form = VendorForm(request.POST)
        shown = prefill.unsign(request.POST.get("prefill", ""))
    else:
        # Documents first (11.5): fill in what the documents say; every field stays editable.
        shown = prefill.suggestions(vendor)
        form = VendorForm(initial={name: value for name, (value, _doc) in shown.items()})
    for name, (_value, doc_type) in shown.items():
        if name in form.fields:
            form.fields[name].prefill_source = prefill.SOURCE_LABELS.get(doc_type, "")
    if request.method == "POST" and form.is_valid():
        values = form.submission_fields(contact_email=vendor.invited_email)
        sources = prefill.sources(form.cleaned_data, shown, values)
        try:
            submission = pipeline.submit_form(vendor, values, token=request.access_token, sources=sources)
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
        "prefill_token": prefill.sign(shown),
        "prefilled": len(shown),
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


# --- The correction form (issue 3.2) ------------------------------------------------------


@access.vendor_link(access.Purpose.CORRECTION)
@require_http_methods(["GET", "POST"])
def vendor_correction(request):
    """The correction link from the pending email: only the flagged fields can change.

    The new version is the latest one with just those fields replaced, and every
    stage runs again on it (invariants 3 and 4) once every expected change is in
    (onboarding.expected). Documents are fixed by email.
    """
    vendor = request.vendor
    raw = request.resolver_match.kwargs["token"]
    latest = pipeline.latest_submission(vendor)
    if vendor.status != Vendor.Status.ACTION_NEEDED or latest is None:
        return access.render_link_error(request, access.LinkUsed(request.access_token), raw)

    if pipeline.open_grant(vendor) is not None:
        return _full_resubmission(request, vendor, latest)

    flags = pipeline.flagged_fields(latest)
    unlocked = unlocked_fields(flags, latest.country)
    current = Submission(**pipeline.current_values(vendor))  # a correction sent earlier stays in
    nothing_changed = False
    if request.method == "POST" and unlocked:
        form, values = correction_values(current, request.POST, unlocked, contact_email=vendor.invited_email)
        if values is not None and not pipeline.changed_fields(current, values):
            nothing_changed = True
        elif values is not None:
            try:
                ran = pipeline.submit_correction(vendor, values, token=request.access_token)
            except (pipeline.CorrectionClosed, access.LinkError):
                return access.render_link_error(request, access.LinkUsed(request.access_token), raw)
            return _to_status(request, vendor, _received_message(gettext("Correction received."), ran))
    else:
        form = VendorForm(initial=initial_from(current))

    return render(request, "vendor/correction.html", {
        "vendor": vendor,
        "form": form,
        "fields": [{"field": form[name], "check": isinstance(form.fields[name], django_forms.BooleanField)}
                   for name in unlocked],
        "items": outcomes.fix_items(latest),
        "documents_flagged": any(flag.startswith("documents") for flag in flags),
        "nothing_changed": nothing_changed,
        "resubmit_url": f"{request.path}resubmit/",
    })


def _full_resubmission(request, vendor, latest):
    """A granted resubmission request opens the whole form, filled in with the latest version."""
    raw = request.resolver_match.kwargs["token"]
    current = Submission(**pipeline.current_values(vendor))
    form = VendorForm(request.POST or None, initial=initial_from(current))
    if request.method == "POST" and form.is_valid():
        values = form.submission_fields(contact_email=vendor.invited_email)
        try:
            ran = pipeline.submit_resubmission(vendor, values, token=request.access_token)
        except (pipeline.CorrectionClosed, access.LinkError):
            return access.render_link_error(request, access.LinkUsed(request.access_token), raw)
        return _to_status(request, vendor, _received_message(gettext("Resubmission received."), ran))
    return render(request, "vendor/form.html", {
        "vendor": vendor,
        "form": form,
        "invited_email": vendor.invited_email,
        "india_states": pack_for("IN").states,
        "resubmission": True,
    })


@access.vendor_link(access.Purpose.CORRECTION)
@require_http_methods(["GET", "POST"])
def vendor_resubmit(request):
    """Ask to change fields outside the fix list (issue 3.3). Auto-granted and logged; opens the full form."""
    vendor = request.vendor
    raw = request.resolver_match.kwargs["token"]
    if vendor.status != Vendor.Status.ACTION_NEEDED or pipeline.latest_submission(vendor) is None:
        return access.render_link_error(request, access.LinkUsed(request.access_token), raw)
    correction_path = access.link_path(access.Purpose.CORRECTION, raw)
    if pipeline.open_grant(vendor) is not None:
        return redirect(correction_path)
    form = ResubmissionRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            pipeline.request_resubmission(vendor, sections=form.cleaned_data["sections"],
                                          reason=form.cleaned_data["reason"])
        except pipeline.CorrectionClosed:
            return access.render_link_error(request, access.LinkUsed(request.access_token), raw)
        messages.success(request, gettext("Granted. The whole form is open: change what you need, then submit."))
        return redirect(correction_path)
    return render(request, "vendor/resubmit.html", {
        "vendor": vendor, "form": form, "correction_url": correction_path,
    })


# --- Renewal (issue 5.4) ---------------------------------------------------------------------


@access.vendor_link(access.Purpose.RENEWAL)
@require_http_methods(["GET", "POST"])
def vendor_renewal(request):
    """The renewal email's link: the new expiry date of each document up for renewal.

    The file comes by email. Every check runs on a ``renewal`` version once both are in.
    """
    vendor = request.vendor
    raw = request.resolver_match.kwargs["token"]
    open_now = expected.open_renewals(vendor)
    if not expected.renewing(vendor):
        return access.render_link_error(request, access.LinkUsed(request.access_token), raw)
    pack = pack_for(pipeline.latest_submission(vendor).country)
    rows = []
    for renewal in open_now:
        rule = pack.document_rule(renewal.doc_type)
        rows.append((renewal, rule.label if rule else renewal.doc_type))
    form = RenewalForm(request.POST or None, rows=rows, today=clock.now().date(),
                       initial={f"expiry_{r.doc_type}": r.new_expiry for r, _ in rows})
    if request.method == "POST" and form.is_valid():
        try:
            ran = renewals.enter_dates(vendor, form.dates(), token=request.access_token)
        except (renewals.RenewalClosed, access.LinkError):
            return access.render_link_error(request, access.LinkUsed(request.access_token), raw)
        return _to_status(request, vendor, _received_message(gettext("New expiry date saved."), ran))
    return render(request, "vendor/renewal.html", {
        "vendor": vendor,
        "form": form,
        "rows": [{"renewal": renewal, "label": label, "field": form[f"expiry_{renewal.doc_type}"]}
                 for renewal, label in rows],
    })


def _received_message(received, ran):
    """``received`` plus whether every check ran again or still waits for the rest of the list."""
    if ran is not None:
        return f"{received} {gettext('Every stage ran again.')}"
    return f"{received} {gettext('Every check runs again once everything on your list is in.')}"


def _to_status(request, vendor, message):
    """After a correction: show the vendor every stage of the new run on a fresh status link."""
    status = access.issue(vendor, access.Purpose.STATUS, actor="vendor")
    messages.success(request, message)
    return redirect(status.path)


# --- The status page (issue 2.8) ----------------------------------------------------------

HEADLINES = {
    Vendor.Status.INVITED: gettext_lazy("Waiting for your details and documents."),
    Vendor.Status.SUBMITTED: gettext_lazy("Details in. Waiting for your documents."),
    Vendor.Status.ACTION_NEEDED: gettext_lazy("A few things need fixing. They're listed below, and we've emailed you a link to fix them."),
    Vendor.Status.UNDER_REVIEW: gettext_lazy("Our team is checking a few details. Nothing is needed from you."),
    Vendor.Status.APPROVED: gettext_lazy("Approved. Every check passed."),
    Vendor.Status.REJECTED: gettext_lazy("We can't onboard this vendor. We've emailed you."),
    Vendor.Status.AUTO_CLOSED: gettext_lazy("Closed: we didn't hear back in time."),
}

RENEWING_HEADLINE = gettext_lazy("Approved. A document is due for renewal: enter its new expiry date "
                                 "and reply to our email with the new file.")

STAGE_NAMES = {
    0: gettext_lazy("Intake"), 1: gettext_lazy("Completeness"), 2: gettext_lazy("Format"),
    3: gettext_lazy("Cross-field"), 4: gettext_lazy("Documents"), 5: gettext_lazy("Risk"),
}


def vendor_stages(vendor, submission):
    """The rail's steps as the vendor may see them (AGENTS.md invariant 5, #62).

    Fix and warn items show their message. Review and reject never say which check
    fired: the node is a neutral "Checked". After a rejection no detail is shown.
    The last step is the decision.
    """
    rejected = vendor.status in (Vendor.Status.REJECTED, Vendor.Status.AUTO_CLOSED)
    has_documents = vendor.documents.filter(held=False).exists()
    labels = {"pass": gettext("Passed"), "na": gettext("Not applicable"), "warn": gettext("Passed"), "fix": gettext("Fix"),
              "checked": gettext("Checked"), "waiting": gettext("Waiting"), "none": "—"}
    steps = []
    for view in engine.stage_views(submission):
        outcome = view.outcome
        if not view.has_checks:
            node, note = "none", gettext("No checks at this stage yet.")
        elif view.waiting and outcome is None:
            node = "waiting"
            note = gettext("Waiting for your form.") if submission is None else (
                gettext("Runs when your documents arrive.") if not has_documents else gettext("Waiting."))
        elif rejected or outcome in (Outcome.REVIEW, Outcome.REJECT):
            node, note = "checked", gettext("Checked.")
        elif outcome == Outcome.FIX:
            node, note = "fix", ""
        elif outcome == Outcome.NA:
            node, note = "na", ""  # nothing at this stage applied (#92); a pass beside an n/a shows Passed
        else:
            node, note = outcome, gettext("Passed.")
        fix_messages = [] if rejected or node == "checked" else [
            r.vendor_message for r in view.results if r.outcome in (Outcome.FIX, Outcome.WARN) and r.vendor_message
        ]
        steps.append({
            "index": view.stage.value, "counter": view.counter, "name": STAGE_NAMES[view.stage.value],
            "node": node, "label": labels[node], "note": note if not fix_messages else "", "messages": fix_messages,
        })
    decided = submission is not None and submission.decisions.exists()
    steps.append({
        "index": rail.DECISION, "counter": "", "name": gettext("Decision"),
        "node": "decided" if decided else "waiting",
        "status": vendor.status if decided else None, "label": gettext("Waiting"),
        "note": "" if decided else gettext("Decided once your details and documents are in."),
    })
    return rail.finish(steps)


@access.vendor_link(access.Purpose.STATUS)
@require_http_methods(["GET", "POST"])
def vendor_status(request):
    """Each stage's result for the vendor. No polling: Refresh (POST) reads the inbox, then reloads."""
    vendor = request.vendor
    if request.method == "POST":
        before = last_run(vendor)
        result = intake.poll(reference=vendor.reference)
        if result.error:
            messages.error(request, gettext("We couldn't check for new email just now. Try again in a minute."))
        elif result.processed:
            vendor.refresh_from_db()
            after = last_run(vendor)
            messages.success(request, _received_message(
                gettext("New email received."), after if after != before else None))
        return redirect(request.path)

    vendor.refresh_from_db()
    submission = pipeline.latest_submission(vendor)
    items = expected.expected_changes(vendor)
    documents = list(vendor.documents.filter(held=False).order_by("doc_type", "-created_at"))
    choices = document_type_choices(submission)
    for document in documents:
        known = [value for value, _ in choices]
        document.type_choices = choices if document.doc_type in known or document.doc_type == "UNKNOWN" else [
            (document.doc_type, document.get_doc_type_display()), *choices]
    stages = vendor_stages(vendor, submission)
    fixes = sum(len(stage.get("messages", [])) for stage in stages if stage["node"] == "fix")
    return render(request, "vendor/status.html", {
        "vendor": vendor,
        "submission": submission,
        "headline": (RENEWING_HEADLINE if expected.renewing(vendor) else HEADLINES.get(vendor.status, "")),
        "ran": submission is not None and submission.check_results.exists(),
        "expected": items,
        "expected_in": sum(item.received for item in items),
        # Documents first (11.5): how many form fields the documents in so far would fill.
        "prefilled": prefill.waiting(vendor) if vendor.status == Vendor.Status.INVITED else 0,
        "stages": stages,
        "fix_count": fixes,
        "documents": documents,
        "can_assign": bool(documents) and (vendor.status not in access.FINAL_STATUSES or expected.renewing(vendor)),
        "unrecognised": sum(d.doc_type == "UNKNOWN" for d in documents),
        "holds": _pending_holds(vendor),
        "checked_at": clock.now(),
    })


def _pending_holds(vendor):
    """Sender holds waiting for the vendor's answer (4.4), each with its held files."""
    if vendor.status in access.FINAL_STATUSES and not expected.renewing(vendor):
        return []
    found = holds.pending(vendor)
    for hold in found:
        hold.files = list(hold.documents())
    return found


@access.vendor_link(access.Purpose.STATUS)
@require_POST
def vendor_sender_hold(request, hold_id):
    """The invited address answers a sender hold: confirm releases the files, decline sends it to review."""
    vendor = request.vendor
    status_path = request.path.removesuffix(f"holds/{hold_id}/")
    action = request.POST.get("action")
    if action not in ("confirm", "decline"):
        return redirect(status_path)
    try:
        if action == "confirm":
            hold, submission = holds.confirm(vendor, hold_id)
        else:
            hold, submission = holds.decline(vendor, hold_id)
    except holds.HoldClosed:
        messages.info(request, gettext("That question is already answered or has expired."))
        return redirect(status_path)
    if action == "confirm":
        messages.success(request, _received_message(
            gettext("Thanks. The files from %(sender)s are now with your documents.") % {"sender": hold.sender},
            submission))
    else:
        messages.success(request, gettext("Thanks for telling us. We won't use the files from %(sender)s, "
                                          "and our team will check your onboarding.") % {"sender": hold.sender})
    return redirect(status_path)


def last_run(vendor) -> int | None:
    """The version number of the vendor's latest verification run (a version whose checks ran)."""
    return vendor.submissions.filter(check_results__isnull=False).order_by("-version") \
        .values_list("version", flat=True).first()


def document_type_choices(submission):
    """(type, label) the vendor may give a document: the rule pack's, or every type before the form."""
    labels = {rule.type: rule.label for pack in (GENERIC, INDIA) for rule in pack.documents}
    types = pack_for(submission.country).document_types if submission else list(labels)
    return [(t, labels[t]) for t in types]


@access.vendor_link(access.Purpose.STATUS)
@require_POST
def vendor_document_types(request):
    """The status page's "Save document types": the vendor says what each file is.

    Only this vendor's received documents, and only types from the list, are taken.
    A changed type counts as that document received, as a new file would.
    """
    vendor = request.vendor
    status_path = request.path.removesuffix("documents/")
    allowed = {value for value, _ in document_type_choices(pipeline.latest_submission(vendor))}
    types = {}
    for key, value in request.POST.items():
        if key.startswith("type-") and key[5:].isdigit() and value in allowed:
            types[int(key[5:])] = value
    try:
        changed, submission = pipeline.assign_document_types(vendor, types)
    except pipeline.DocumentsClosed:
        messages.error(request, gettext("Your onboarding is finished, so documents can't change now."))
        return redirect(status_path)
    if not changed:
        messages.info(request, gettext("No document type changed."))
    else:
        messages.success(request, _received_message(gettext("Document types saved."), submission))
    return redirect(status_path)
