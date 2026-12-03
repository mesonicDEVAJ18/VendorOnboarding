"""Issue 12.1: the end-to-end suite. The happy path and the four edge cases (design.pdf §9),
run as people run them, against a real Postgres with Gmail replaced by the fake inbox and outbox.

The admin invites over HTTP; the vendor uses only the links in the emails it receives; documents
are real PDFs with a text layer printing the vendor's details (``samples.document_files``), so
every document check reads them; Refresh or the team's Check inbox reads the inbox; a reviewer
decides on the review page. Each case ends with what the vendor was told and what was recorded,
and nothing internal ever reaches the vendor.
"""

from datetime import timedelta

import pytest
from django.core.cache import cache
from django.urls import reverse

from onboarding import samples
from onboarding.models import (
    ArchiveEntry, AuditEvent, CheckResult, Decision, Document, EmailLog, Outcome, SenderHold, Vendor,
)
from onboarding.rules import engine

from .test_flow3 import SITE, link
from .test_flow4 import assert_nothing_internal

S = Vendor.Status
EMAIL = "ops@acme.example"
STRANGER = "assistant@gmail.example"
NEW_ACCOUNT = "50100555555555"


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


def form(values: dict) -> dict:
    """Sample values (Submission fields) as the vendor form's POST data."""
    tax = {t["type"]: t["value"] for t in values["tax_ids"]}
    plain = ("legal_name", "trade_name", "entity_type", "registration_number", "country", "address",
             "postal_code", "contact_name", "phone", "bank_country", "account_holder_name", "currency",
             "account_number", "account_number_confirm", "bank_id_type", "bank_id_value")
    return {**{name: values[name] for name in plain}, "state_in": values["state_region"],
            "pan": tax.get("PAN", ""), "gstin": tax.get("GSTIN", "")}


def story(vendor, *actions):
    """The audit trail tells ``actions`` in this order (other events may come between)."""
    trail = list(AuditEvent.objects.filter(vendor=vendor).order_by("created_at", "pk").values_list("action", flat=True))
    remaining = iter(trail)
    assert all(action in remaining for action in actions), trail


def flagged(vendor, outcome=Outcome.REVIEW) -> set[str]:
    """The check codes of the vendor's latest run with ``outcome``."""
    latest = vendor.submissions.order_by("-version").first()
    return set(latest.check_results.filter(outcome=outcome).values_list("code", flat=True))


def side_by_side(html: str, heading: str, label: str) -> str:
    """The row ``label`` of the first comparison table headed ``heading`` on a team page."""
    table = html[html.index(heading):]
    row = table[table.index(f'<th scope="row" class="small">{label}</th>'):]
    return row[:row.index("</tr>")]


@pytest.fixture
def e2e(client, team_admin, reviewer, site, clock, django_capture_on_commit_callbacks):
    """The people in the story: the admin, the vendor (a browser holding only its emails) and the reviewer."""

    def call(method, url, data=None, *, user=None, **kwargs):
        if user:
            client.force_login(user)
        with django_capture_on_commit_callbacks(execute=True):
            response = getattr(client, method)(url, data, **kwargs) if data is not None \
                else getattr(client, method)(url, **kwargs)
        client.logout()
        return response

    class Journey:
        def __init__(self, values):
            call("post", reverse("invite_vendor"), {"name": "Acme Technologies", "email": EMAIL, "language": "en"},
                 user=team_admin)
            self.vendor = Vendor.objects.get(invited_email=EMAIL)
            self.values = values
            [invite] = self.mail()
            assert self.vendor.reference in invite.subject
            self.status = link(invite, "status")

        def mail(self):
            return site.outbox(to=EMAIL)

        def submit_form(self, **changes):
            clock.advance(timedelta(days=1))
            call("post", link(self.mail()[0], "form"), {**form(self.values), **changes})
            received = self.mail()[-1]
            assert "Details received" in received.subject
            self.status = link(received, "status")
            self.vendor.refresh_from_db()

        def send(self, *names, values=None, sender=EMAIL, refresh=True, tag=None):
            clock.advance(timedelta(hours=1))
            site.deliver(sender=sender, subject=f"Re: {self.vendor.reference} · documents",
                         attachments=samples.document_files(values or self.values, names,
                                                            tag=tag or self.vendor.reference))
            if refresh:
                self.refresh()

        def refresh(self):
            cache.delete(f"intake:poll:{self.vendor.reference}")  # the 30 s Refresh throttle has passed
            assert call("post", self.status).status_code == 302  # Refresh reads the inbox
            self.vendor.refresh_from_db()

        def page(self):
            return call("get", self.status).content.decode()

        def fix_link(self):
            return link([m for m in self.mail() if "to fix" in m.subject][-1], "fix")

        def answer_hold(self, action):
            hold = self.vendor.sender_holds.get(status=SenderHold.Status.PENDING)
            assert call("post", f"{self.status}holds/{hold.pk}/", {"action": action}).status_code == 302
            self.vendor.refresh_from_db()

    class E2E:
        run = staticmethod(call)

        def invite(self, values=None):
            return Journey(values or samples.india_company())

        def check_inbox(self):
            cache.delete("intake:poll")  # the team's 15 s throttle has passed
            response = call("post", reverse("check_inbox"), {}, user=reviewer, follow=True)
            return response.content.decode()

        def team_page(self, url):
            response = call("get", url, user=reviewer)
            assert response.status_code == 200
            return response.content.decode()

        def review_page(self, vendor):
            return self.team_page(reverse("review_detail", args=[vendor.reference]))

        def decide(self, vendor, status, notes):
            call("post", reverse("review_decide", args=[vendor.reference]), {"status": status, "notes": notes},
                 user=reviewer)
            vendor.refresh_from_db()
            return vendor.decisions.latest("created_at", "pk")

    return E2E()


def alerts(site):
    return [m for m in site.outbox() if "Needs review" in m.subject]


# --- The happy path ---------------------------------------------------------------------------


def test_happy_path(e2e, site):
    acme = e2e.invite()
    assert "Waiting for your form." in acme.page()

    acme.submit_form()
    assert acme.vendor.status == S.SUBMITTED and not Decision.objects.exists()

    # The vendor replies with the documents; the team's Check inbox reads them and every stage runs.
    acme.send(*samples.INDIA_DOCUMENTS, refresh=False)
    notice = e2e.check_inbox()
    assert f"{acme.vendor.reference}: Submitted → Approved" in notice
    acme.vendor.refresh_from_db()
    assert acme.vendor.status == S.APPROVED

    # One run on version 1, every check passed or didn't apply; the documents were read and match.
    v1 = acme.vendor.submissions.get()
    results = CheckResult.objects.filter(submission=v1)
    assert results.count() == len(engine.REGISTRY)
    assert set(results.values_list("outcome", flat=True)) == {Outcome.PASS, Outcome.NA}
    for code in ("DOC_TYPE_MATCH", "DOC_IDS_MATCH", "DOC_DETAILS_MATCH", "DOC_CROSS_MATCH", "CROSS_HOLDER_NAME"):
        assert results.get(code=code).outcome == Outcome.PASS, code
    assert v1.run.status == S.APPROVED and v1.run.trigger == "documents"

    page = acme.page()
    assert "Approved. Every check passed." in page and page.count("Passed.") == 6

    # Approval email, archive (hashes verified, a summary per document), every email logged.
    approval = acme.mail()[-1]
    assert approval.subject == f"{acme.vendor.reference} · Approved" and approval.to == [EMAIL]
    documents = Document.objects.filter(vendor=acme.vendor)
    assert documents.count() == 3 and all(d.archived_at for d in documents)
    assert ArchiveEntry.objects.filter(submission=v1).count() == 3
    logs = EmailLog.objects.filter(vendor=acme.vendor).order_by("created_at", "pk")
    assert [(log.direction, log.kind) for log in logs] == [
        ("out", "invite"), ("out", "form_received"), ("in", "inbound"), ("out", "approval")]
    assert {tuple(m.to) for m in site.outbox()} == {(EMAIL,)}  # no team alert on the happy path
    story(acme.vendor, "vendor.invited", "submission.created", "pipeline.waiting", "email.matched",
          "decision.made", "pipeline.ran", "email.sent", "document.archived", "vendor.archived")

    # The team sees it: the tracker row and the run stepped through.
    tracker = e2e.team_page(reverse("tracker"))
    assert acme.vendor.reference in tracker and "6/6 RISK" in tracker
    step = e2e.team_page(reverse("step_through", args=[acme.vendor.reference, 1]))
    assert "CROSS_HOLDER_NAME" in step and "How the run was decided" in step


# --- Edge 1: valid alone, contradictory together -----------------------------------------------


def test_edge1_pan_inside_gstin_goes_to_review(e2e, site, reviewer):
    values = samples.india_company(tax_ids=[{"type": "PAN", "value": samples.OTHER_PAN},
                                            {"type": "GSTIN", "value": samples.ACME_GSTIN}])
    acme = e2e.invite(values)
    acme.submit_form()
    acme.send(*samples.INDIA_DOCUMENTS)

    # Both pass their format checks; only the cross-check (and the documents against each other) catch it.
    assert acme.vendor.status == S.UNDER_REVIEW
    assert flagged(acme.vendor) == {"CROSS_PAN_GSTIN", "DOC_CROSS_MATCH"}
    assert flagged(acme.vendor, Outcome.FIX) == set()
    v1 = acme.vendor.submissions.get()
    assert {"FORMAT_PAN", "FORMAT_GSTIN"} <= set(v1.check_results.filter(outcome=Outcome.PASS).values_list("code", flat=True))
    assert "CROSS_PAN_GSTIN" in v1.run.deciding
    assert v1.check_results.get(code="CROSS_PAN_GSTIN").vendor_message == ""

    # The team is alerted; the vendor gets no fix list and only a neutral page.
    [alert] = alerts(site)
    assert alert.to == [reviewer.email] and "CROSS_PAN_GSTIN" in alert.text
    assert not [m for m in acme.mail() if "to fix" in m.subject]
    page = acme.page()
    assert "Our team is checking a few details." in page and "Checked." in page
    for internal in (samples.OTHER_PAN, samples.ACME_GSTIN, "CROSS_PAN_GSTIN", "Inside the GSTIN"):
        assert internal not in page, internal

    # The reviewer sees the declared PAN and the one inside the GSTIN side by side.
    row = side_by_side(e2e.review_page(acme.vendor), "Inside the GSTIN", "PAN")
    assert row.index(samples.OTHER_PAN) < row.index(samples.ACME_PAN)

    # The reviewer rejects: one fixed generic reason, nothing internal, the record archived.
    decision = e2e.decide(acme.vendor, "rejected", "PAN belongs to another entity than the GSTIN.")
    assert acme.vendor.status == S.REJECTED and decision.decided_by == reviewer and not decision.is_override
    [rejection] = [m for m in acme.mail() if "Onboarding closed" in m.subject]
    assert "doesn't meet our vendor onboarding requirements" in rejection.text
    assert_nothing_internal(acme.mail(), samples.OTHER_PAN, samples.ACME_PAN, "another entity")
    assert all(d.archived_at for d in Document.objects.filter(vendor=acme.vendor))
    story(acme.vendor, "decision.made", "email.sent", "review.decided", "vendor.archived")


# --- Edge 2: bank holder name vs company name --------------------------------------------------


def test_edge2a_holder_name_with_suffixes_passes(e2e):
    values = samples.india_company(legal_name="Acme Technologies Pvt Ltd",
                                   account_holder_name="ACME TECHNOLOGIES PRIVATE LIMITED")
    acme = e2e.invite(values)
    acme.submit_form()
    acme.send(*samples.INDIA_DOCUMENTS)

    assert acme.vendor.status == S.APPROVED
    result = CheckResult.objects.get(submission__vendor=acme.vendor, code="CROSS_HOLDER_NAME")
    assert result.outcome == Outcome.PASS
    assert result.evidence == {"holder": "ACME TECHNOLOGIES PRIVATE LIMITED", "normalised": "acme technologies"}
    # The bank proof prints the same holder, so the document agrees with the form too.
    assert CheckResult.objects.get(submission__vendor=acme.vendor, code="DOC_DETAILS_MATCH").outcome == Outcome.PASS


def test_edge2b_individual_holder_goes_to_review(e2e, site, reviewer):
    acme = e2e.invite(samples.india_company(account_holder_name="Rahul Sharma"))
    acme.submit_form()
    acme.send(*samples.INDIA_DOCUMENTS)

    assert acme.vendor.status == S.UNDER_REVIEW
    assert flagged(acme.vendor) == {"CROSS_HOLDER_NAME"}  # the documents agree with the form; only the name doesn't
    [alert] = alerts(site)
    assert alert.to == [reviewer.email]
    assert "Rahul Sharma" not in acme.page()

    row = side_by_side(e2e.review_page(acme.vendor), "Bank account holder", "Name")
    assert row.index("Rahul Sharma") < row.index("Acme Technologies Pvt Ltd")

    # The reviewer approves past the flag with a note: an override, then the approval email and archive.
    decision = e2e.decide(acme.vendor, "approved", "Proprietor's account; confirmed on a call with the CFO.")
    assert acme.vendor.status == S.APPROVED and decision.is_override and decision.decided_by == reviewer
    assert acme.mail()[-1].subject == f"{acme.vendor.reference} · Approved"
    assert_nothing_internal(acme.mail(), "Rahul", "CFO")
    assert all(d.archived_at for d in Document.objects.filter(vendor=acme.vendor))
    assert AuditEvent.objects.filter(action="review.decided", actor_user=reviewer, vendor=acme.vendor).exists()


# --- Edge 3: a resubmission quietly swaps the bank account -------------------------------------


def test_edge3_resubmission_swapping_the_bank_goes_to_review(e2e, site):
    acme = e2e.invite()
    acme.submit_form()
    acme.send("PAN_acme.pdf", "BANK_acme_cheque.pdf")

    # Run 1 is pending for the missing GST certificate.
    assert acme.vendor.status == S.ACTION_NEEDED
    assert flagged(acme.vendor, Outcome.FIX) == {"COMPLETE_DOCUMENTS"}
    fix = acme.fix_link()

    # The vendor asks for a full resubmission: granted at once and logged.
    response = e2e.run("post", f"{fix}resubmit/", {"sections": ["bank", "documents"],
                                                     "reason": "We moved our payments to a new account."})
    assert response.status_code == 302
    story(acme.vendor, "resubmission.requested", "resubmission.granted")

    # The same link opens the whole form; the new account waits for the certificate.
    assert 'name="legal_name"' in e2e.run("get", fix).content.decode()
    e2e.run("post", fix, {**form(acme.values), "account_number": NEW_ACCOUNT, "account_number_confirm": NEW_ACCOUNT})
    acme.vendor.refresh_from_db()
    assert acme.vendor.status == S.ACTION_NEEDED and acme.vendor.submissions.count() == 1
    story(acme.vendor, "resubmission.granted", "correction.staged", "pipeline.waiting")

    # The certificate and the new account's bank letter arrive: one run checks everything.
    new_values = {**acme.values, "account_number": NEW_ACCOUNT, "account_number_confirm": NEW_ACCOUNT}
    acme.send("GST_acme.pdf", "BANK_acme_new_account.pdf", values=new_values)
    assert acme.vendor.status == S.UNDER_REVIEW
    runs = list(acme.vendor.submissions.order_by("version"))
    assert [s.kind for s in runs] == ["initial", "full_resubmission"]
    assert flagged(acme.vendor) == {"RISK_DETAILS_CHANGED"}  # the documents match the new details
    result = runs[1].check_results.get(code="RISK_DETAILS_CHANGED")
    assert (result.evidence["bank_account_before"], result.evidence["bank_account_after"]) == (
        ["50100123456789"], NEW_ACCOUNT)
    assert acme.vendor.resubmission_requests.get().submission == runs[1]

    # The reviewer sees old and new side by side; the vendor sees neither account.
    review = e2e.review_page(acme.vendor)
    assert "Changed since run 1" in review
    row = side_by_side(review, "Earlier runs", "Bank account")
    assert row.index("50100123456789") < row.index(NEW_ACCOUNT)
    page = acme.page()
    assert "Our team is checking a few details." in page
    assert "50100123456789" not in page and NEW_ACCOUNT not in page
    assert_nothing_internal(acme.mail(), NEW_ACCOUNT)
    assert len(alerts(site)) == 1


# --- Edge 4: documents from a different email address ------------------------------------------


@pytest.mark.parametrize("answer", ["confirm", "decline", "no_reply"])
def test_edge4_unknown_sender(e2e, site, clock, answer):
    acme = e2e.invite()
    acme.submit_form()
    acme.send("PAN_acme.pdf", "BANK_acme_cheque.pdf")
    assert acme.vendor.status == S.ACTION_NEEDED  # waiting for the GST certificate

    # The certificate comes from an address that wasn't invited: held, not processed.
    acme.send("GST_acme.pdf", sender=STRANGER)
    assert acme.vendor.status == S.ACTION_NEEDED and acme.vendor.submissions.count() == 1
    [held] = Document.objects.filter(vendor=acme.vendor, held=True)
    assert held.doc_type == "GST"
    [ask] = [m for m in acme.mail() if "Did you send these documents?" in m.subject]
    assert ask.to == [EMAIL] and not site.outbox(to=STRANGER)
    assert f"Did {STRANGER} send these for you?" in acme.page()
    story(acme.vendor, "sender.held", "email.sent")

    if answer == "confirm":
        acme.answer_hold("confirm")
        assert acme.vendor.status == S.APPROVED
        assert acme.vendor.submissions.count() == 2
        held.refresh_from_db()
        assert not held.held
        story(acme.vendor, "sender.confirmed", "document.released", "decision.made")
    else:
        if answer == "decline":
            acme.answer_hold("decline")
            status = SenderHold.Status.DECLINED
        else:  # no answer within 5 days: the next inbox check expires the hold
            clock.advance(timedelta(days=5, minutes=1))
            e2e.check_inbox()
            acme.vendor.refresh_from_db()
            status = SenderHold.Status.EXPIRED
        assert acme.vendor.sender_holds.get().status == status
        assert acme.vendor.status == S.UNDER_REVIEW
        assert "INTAKE_SENDER" in flagged(acme.vendor)
        assert Decision.objects.filter(vendor=acme.vendor, status=S.UNDER_REVIEW).count() == 1
        assert len(alerts(site)) == 1
        story(acme.vendor, f"sender.{status}", "decision.made")
        row = side_by_side(e2e.review_page(acme.vendor), "Invited address", "Email")
        assert row.index(STRANGER) < row.index(EMAIL)
        assert STRANGER not in acme.page()

    assert_nothing_internal(acme.mail())
    assert not site.outbox(to=STRANGER)


# --- Edge 5: a file nobody asked for -----------------------------------------------------------


def test_edge5_file_nobody_asked_for_joins_the_next_run(e2e):
    acme = e2e.invite()
    acme.submit_form()
    acme.send("PAN_acme.pdf", "BANK_acme_cheque.pdf")
    assert acme.vendor.status == S.ACTION_NEEDED  # the fix list asks only for the GST certificate
    cheque = Document.objects.get(vendor=acme.vendor, doc_type="BANK")

    # Unasked: a newer bank letter and the optional MSME certificate. Stored, logged, no run.
    acme.send("BANK_acme_letter.pdf", "MSME_acme.pdf", tag=f"{acme.vendor.reference} letter")
    assert acme.vendor.status == S.ACTION_NEEDED and acme.vendor.submissions.count() == 1
    letter = Document.objects.get(vendor=acme.vendor, filename="BANK_acme_letter.pdf")
    msme = Document.objects.get(vendor=acme.vendor, doc_type="MSME")
    assert letter.sha256 != cheque.sha256 and letter.submission is None and msme.submission is None
    waiting = AuditEvent.objects.filter(vendor=acme.vendor, action="pipeline.waiting").latest("created_at", "pk")
    assert waiting.after["waiting"] == ["documents.GST"]
    page = acme.page()
    assert "BANK_acme_letter.pdf" in page and "MSME_acme.pdf" in page

    # The certificate completes the list: one run takes all three, the newest bank file in place of the cheque.
    acme.send("GST_acme.pdf")
    assert acme.vendor.status == S.APPROVED
    v2 = acme.vendor.submissions.get(version=2)
    assert {"documents.GST", "documents.MSME", "documents.BANK"} <= set(v2.changed_fields)
    for document in (letter, msme):
        document.refresh_from_db()
        assert document.submission == v2
    in_use = set(ArchiveEntry.objects.filter(submission=v2).values_list("document__filename", flat=True))
    assert in_use == {"PAN_acme.pdf", "GST_acme.pdf", "BANK_acme_letter.pdf", "MSME_acme.pdf"}
    # The unasked files were checked like any other: the Udyam certificate read and matched the form.
    details = v2.check_results.get(code="DOC_DETAILS_MATCH")
    assert details.outcome == Outcome.PASS
    assert "MSME" in {d["type"] for d in details.inputs["documents"]}
