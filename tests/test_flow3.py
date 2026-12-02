"""Issue 3.4: Flow 3 end to end, over HTTP, with the fake Gmail and a controlled clock.

Pending email → correction form (only the flagged fields) → waits for the rest of the fix
list → one new version → full re-run; a resubmission request (auto-granted, logged) → full
form → bank change → review.
Nothing internal reaches the vendor.
"""

import re
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.urls import reverse

from onboarding import expected, pipeline
from onboarding.models import AuditEvent, CheckResult, EmailLog, Outcome, Submission, Vendor
from onboarding.rules import engine

SITE = "https://onboarding.example"

FORM = {
    "legal_name": "Acme Technologies Pvt Ltd", "trade_name": "", "entity_type": "company",
    "registration_number": "U72900MH2015PTC123456", "country": "IN", "state_in": "Maharashtra",
    "address": "12 Lake Road, Powai, Mumbai", "postal_code": "400076", "contact_name": "Riya Mehta",
    "phone": "+91 98765 43210", "pan": "AAACA1234F", "gstin": "27AAACA1234F1ZA", "bank_country": "IN",
    "account_holder_name": "ACME TECHNOLOGIES PRIVATE LIMITED", "currency": "INR",
    "account_number": "50100123456789", "account_number_confirm": "50100123456789",
    "bank_id_type": "ifsc", "bank_id_value": "HDFC0001234",
}


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


def link(message, kind):
    match = re.search(re.escape(SITE) + rf"(/v/{kind}/[^\s\"<]+/)", message.text)
    assert match, message.text
    return match.group(1)


@pytest.fixture
def journey(client, team_admin, site, clock, django_capture_on_commit_callbacks):
    """Invite over HTTP and return helpers that drive the vendor's side like a browser would."""

    class Journey:
        def call(self, method, *args, **kwargs):
            with django_capture_on_commit_callbacks(execute=True):
                return getattr(client, method)(*args, **kwargs)

        def submit_form(self, **changes):
            invite = site.outbox()[0]
            self.call("post", link(invite, "form"), {**FORM, **changes})
            self.status = link(site.outbox()[-1], "status")

        def send_documents(self, *names):
            clock.advance(timedelta(hours=1))
            site.deliver(sender=self.vendor.invited_email, subject=f"Re: {self.vendor.reference} · documents",
                         attachments={name: f"%PDF-1.4 file {name}".encode() for name in names})
            cache.delete(f"intake:poll:{self.vendor.reference}")  # the 30 s Refresh throttle has passed
            self.call("post", self.status)  # Refresh reads the inbox
            self.vendor.refresh_from_db()

        def pending(self):
            return [m for m in site.outbox() if "to fix" in m.subject][-1]

    client.force_login(team_admin)
    with django_capture_on_commit_callbacks(execute=True):
        client.post(reverse("invite_vendor"), {"name": "Acme Technologies", "email": "ops@acme.example",
                                               "language": "en"})
    client.logout()
    j = Journey()
    j.vendor = Vendor.objects.get()
    return j


def test_fix_items_are_emailed_and_corrected(client, journey, site):
    # 1. Form with two fixable problems, and the GST certificate missing.
    journey.submit_form(phone="98765 43210", state_in="Karnataka")
    journey.send_documents("PAN_acme.pdf", "BANK_acme.pdf")
    vendor = journey.vendor
    assert vendor.status == Vendor.Status.ACTION_NEEDED

    # 2. The pending email lists every fix item with its reason, and nothing internal.
    mail = journey.pending()
    v1 = Submission.objects.get(vendor=vendor)  # the form waited for the documents: one run
    fixes = CheckResult.objects.filter(submission=v1, outcome=Outcome.FIX)
    assert {r.code for r in fixes} == {"FORMAT_PHONE", "CROSS_GSTIN_STATE", "COMPLETE_DOCUMENTS"}
    assert mail.subject == f"{vendor.reference} · 3 things to fix"
    for result in CheckResult.objects.filter(submission=v1):
        assert result.internal_note not in mail.text and result.code not in mail.text
    for result in fixes:
        assert result.vendor_message in mail.text

    # 3. The correction form shows only what was flagged: phone, state, and the GSTIN choice.
    correction = link(mail, "fix")
    html = client.get(correction).content.decode()
    shown = set(re.findall(r'<(?:input|select|textarea)[^>]*\sname="([a-z_]+)"', html)) - {"csrfmiddlewaretoken", "language", "next"}  # minus the header's language switcher
    assert shown == {"phone", "state_in", "gstin", "not_gst_registered", "gst_declaration"}

    # 4. Phone and state corrected (the GSTIN left as it was). The correction is kept, but no
    #    run starts: the GST certificate on the same list hasn't arrived.
    response = journey.call("post", correction, {"phone": "+91 98765 43210", "state_in": "Maharashtra",
                                                 "gstin": FORM["gstin"]})
    assert response.status_code == 302
    assert pipeline.latest_submission(vendor) == v1
    vendor.refresh_from_db()
    assert vendor.status == Vendor.Status.ACTION_NEEDED
    waiting = {item.key: item.received for item in expected.expected_changes(vendor)}
    assert waiting == {"FORMAT_PHONE": True, "CROSS_GSTIN_STATE": True, "documents.GST": False}
    html = client.get(response.url).content.decode()
    assert "Correction received. Every check runs again once everything on your list is in." in html
    assert "What we're waiting for" in html and "2 of 3 in" in html
    assert AuditEvent.objects.get(vendor=vendor, action="pipeline.waiting",
                                  after__trigger="correction").after["waiting"] == ["documents.GST"]

    # 5. The certificate arrives by email: one run takes the correction and the file. Approved.
    journey.send_documents("GST_acme.pdf")
    assert vendor.status == Vendor.Status.APPROVED
    v2 = pipeline.latest_submission(vendor)
    assert [s.kind for s in vendor.submissions.order_by("version")] == ["initial", "correction"]
    assert v2.changed_fields == ["state_region", "phone", "documents.GST"]
    assert v2.check_results.count() == len(engine.REGISTRY)
    assert v2.state_region == "Maharashtra"
    assert client.get(correction).status_code == 410  # spent
    kinds = list(EmailLog.objects.filter(vendor=vendor, direction="out").order_by("created_at", "pk")
                 .values_list("kind", flat=True))
    assert kinds == ["invite", "form_received", "pending", "approval"]  # one pending email, not one per input


def test_review_reasons_never_reach_the_vendor(client, journey, site):
    """Review + fix: under review, no fix list, and the status page shows a neutral "Checked"."""
    journey.submit_form(account_holder_name="Rahul Sharma", phone="98765")
    journey.send_documents("PAN_acme.pdf", "GST_acme.pdf", "BANK_acme.pdf")
    vendor = journey.vendor
    assert vendor.status == Vendor.Status.UNDER_REVIEW

    html = client.get(journey.status).content.decode()
    internal = CheckResult.objects.filter(submission__vendor=vendor).exclude(outcome=Outcome.PASS)
    for result in internal:
        assert result.internal_note not in html and result.code not in html
    assert "Rahul Sharma" not in html and "Checked." in html
    assert not [m for m in site.outbox() if "to fix" in m.subject]
    for mail in site.outbox(to=vendor.invited_email):  # the team alert (4.3) is internal and carries both
        assert "Rahul Sharma" not in mail.text and "CROSS_HOLDER_NAME" not in mail.text


def test_edge3_resubmission_with_a_bank_swap_goes_to_review(client, journey, site):
    # Version 1 (run once the documents arrived) is pending for the missing GST certificate.
    journey.submit_form()
    journey.send_documents("PAN_acme.pdf", "BANK_acme.pdf")
    vendor = journey.vendor
    assert vendor.status == Vendor.Status.ACTION_NEEDED
    correction = link(journey.pending(), "fix")

    # The vendor requests a full resubmission: granted at once and logged.
    response = client.post(f"{correction}resubmit/", {"sections": ["bank", "documents"],
                                                      "reason": "We moved to a new bank account."})
    assert response.status_code == 302
    assert AuditEvent.objects.filter(vendor=vendor, action="resubmission.requested").exists()
    assert AuditEvent.objects.filter(vendor=vendor, action="resubmission.granted").exists()

    # The whole form opens; the vendor swaps the bank account, then emails the certificate.
    assert 'name="legal_name"' in client.get(correction).content.decode()
    journey.call("post", correction, {**FORM, "account_number": "50100999999999",
                                      "account_number_confirm": "50100999999999"})
    assert vendor.submissions.count() == 1  # kept: the certificate on the list is still missing
    assert client.get(correction).status_code == 410  # the grant's full form is spent
    journey.send_documents("GST_acme.pdf")

    # One full run took the resubmission and the certificate; stage 5 caught the bank change → review.
    assert vendor.status == Vendor.Status.UNDER_REVIEW
    runs = list(vendor.submissions.order_by("version"))
    assert [s.kind for s in runs] == ["initial", "full_resubmission"]
    assert runs[1].changed_fields == ["account_number", "account_number_confirm", "documents.GST"]
    result = runs[1].check_results.get(code="RISK_DETAILS_CHANGED")
    assert result.outcome == Outcome.REVIEW
    assert (result.evidence["bank_account_before"], result.evidence["bank_account_after"]) == (
        ["50100123456789"], "50100999999999")
    assert runs[1].check_results.get(code="COMPLETE_DOCUMENTS").outcome == Outcome.PASS
    assert vendor.resubmission_requests.get().submission == runs[1]

    # The vendor sees only that the team is checking; no account number, no reason.
    html = client.get(journey.status).content.decode()
    assert "Our team is checking a few details." in html
    assert "50100123456789" not in html and "Bank account changed" not in html


def test_spent_correction_link_offers_a_status_link(client, journey, site):
    journey.submit_form(phone="98765 43210")
    journey.send_documents("PAN_acme.pdf", "GST_acme.pdf", "BANK_acme.pdf")
    correction = link(journey.pending(), "fix")
    journey.call("post", correction, {"phone": "+91 98765 43210"})
    assert journey.vendor.submissions.count() == 2  # nothing else was asked for: it ran at once

    html = client.get(correction).content.decode()
    assert "Email me a new link" in html
    client.post(reverse("vendor_new_link", args=[correction.split("/")[3]]))
    assert link(site.outbox()[-1], "status")
