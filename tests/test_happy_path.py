"""Issue 2.9: Flow 2 end to end, over HTTP, with the fake Gmail and a controlled clock.

Invite → form → reply with documents → Refresh → every stage passes → Approved →
approval email → archive. Every email is logged and every step audited.
"""

import re
from datetime import timedelta

import pytest
from django.urls import reverse

from onboarding.models import (
    AuditEvent, CheckResult, Decision, Document, EmailLog, Outcome, Submission, Vendor,
)
from onboarding import samples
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


def test_happy_path(client, team_admin, site, clock, django_capture_on_commit_callbacks):
    def call(method, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return getattr(client, method)(*args, **kwargs)

    # 1. The admin logs in and invites the vendor.
    client.force_login(team_admin)
    call("post", reverse("invite_vendor"), {"name": "Acme Technologies", "email": "ops@acme.example", "language": "en"})
    vendor = Vendor.objects.get()
    [invite] = site.outbox()
    assert vendor.reference in invite.subject
    client.logout()

    # 2. Live from the invite: the status page shows every stage waiting.
    status = link(invite, "status")
    assert "Waiting for your form." in client.get(status).content.decode()

    # 3. The vendor fills in the form (next day) and is told which documents to send.
    clock.advance(timedelta(days=1))
    html = call("post", link(invite, "form"), FORM).content.decode()
    assert "Details received" in html
    received = site.outbox()[-1]
    assert received.subject == f"{vendor.reference} · Details received: now send your documents"
    status = link(received, "status")  # the newest status link replaces the invite's
    vendor.refresh_from_db()
    assert vendor.status == Vendor.Status.SUBMITTED and not Decision.objects.exists()

    # 4. The vendor replies with documents; Refresh reads the inbox and every stage runs.
    clock.advance(timedelta(hours=3))
    site.deliver(sender="Riya Mehta <ops@acme.example>", subject=f"Re: {received.subject}",
                 attachments=samples.document_files(samples.india_company(), ("PAN_acme.pdf", "GST_acme.pdf", "BANK_cheque.pdf")))
    assert call("post", status).status_code == 302
    html = client.get(status).content.decode()
    assert "Approved. Every check passed." in html and html.count("Passed.") == 6

    # 5. Approved: one verification run on version 1 (the form, with the documents), every check passed.
    vendor.refresh_from_db()
    assert vendor.status == Vendor.Status.APPROVED
    v1 = Submission.objects.get(vendor=vendor)
    assert v1.kind == Submission.Kind.INITIAL and v1.documents.count() == 3
    decision = Decision.objects.get()
    assert (decision.submission, decision.status, decision.decided_by) == (v1, "approved", None)
    results = CheckResult.objects.filter(submission=v1)
    assert results.count() == len(engine.REGISTRY) and set(results.values_list("outcome", flat=True)) == {Outcome.PASS, Outcome.NA}
    # Not applicable is recorded as such, never as a pass (#92): India uses PAN and GSTIN, no document
    # sent needs an expiry date, and a first run has nothing earlier to compare.
    assert set(results.filter(outcome=Outcome.NA).values_list("code", flat=True)) == {
        "FORMAT_TAX_ID", "DOC_EXPIRY", "DOC_EXPIRY_MATCH", "RISK_DETAILS_CHANGED"}

    # 6. The approval email went out, and the documents were archived (hash verified, no bytes kept).
    approval = site.outbox()[-1]
    assert approval.subject == f"{vendor.reference} · Approved" and approval.to == ["ops@acme.example"]
    assert Document.objects.filter(vendor=vendor, archived_at__isnull=False).count() == 3

    # 7. Every message in and out is logged, all to or from the invited address.
    logs = EmailLog.objects.filter(vendor=vendor).order_by("created_at", "pk")
    assert [(log.direction, log.kind) for log in logs] == [
        ("out", "invite"), ("out", "form_received"), ("in", "inbound"), ("out", "approval"),
    ]
    assert {tuple(m.to) for m in site.outbox()} == {("ops@acme.example",)}

    # 8. The audit trail tells the story in order.
    actions = list(AuditEvent.objects.filter(vendor=vendor).order_by("created_at", "pk").values_list("action", flat=True))
    story = ["vendor.invited", "submission.created", "pipeline.waiting", "email.matched",
             "decision.made", "pipeline.ran", "email.sent", "document.archived", "vendor.archived"]
    remaining = iter(actions)
    assert all(step in remaining for step in story), actions  # story is a subsequence of the trail


def test_documents_first_then_form_decides_at_once(client, vendor, site, django_capture_on_commit_callbacks):
    from onboarding import access

    site.deliver(sender=vendor.invited_email, subject=f"{vendor.reference} documents",
                 attachments={"PAN_a.pdf": b"%PDF-1.4 1", "GST_a.pdf": b"%PDF-1.4 2", "BANK_a.pdf": b"%PDF-1.4 3"})
    status = access.issue(vendor, access.Purpose.STATUS).path
    client.post(status)
    assert "3 documents received" in client.get(status).content.decode()
    vendor.refresh_from_db()
    assert vendor.status == Vendor.Status.INVITED

    form = access.issue(vendor, access.Purpose.FORM)
    with django_capture_on_commit_callbacks(execute=True):
        client.post(form.path, FORM)
    vendor.refresh_from_db()
    assert vendor.status == Vendor.Status.APPROVED
    assert Submission.objects.get().version == 1  # one version, one run, one decision


def test_fixable_submission_waits_for_the_vendor(client, vendor, site):
    from onboarding import access

    form = access.issue(vendor, access.Purpose.FORM)
    client.post(form.path, {**FORM, "phone": "98765 43210", "state_in": "Karnataka"})
    site.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}",
                 attachments={"PAN_a.pdf": b"%PDF-1.4 1", "BANK_a.pdf": b"%PDF-1.4 3"})
    status = access.issue(vendor, access.Purpose.STATUS).path
    client.post(status)
    vendor.refresh_from_db()
    assert vendor.status == Vendor.Status.ACTION_NEEDED
    fixes = set(CheckResult.objects.filter(submission__version=1, outcome=Outcome.FIX).values_list("code", flat=True))
    assert fixes == {"FORMAT_PHONE", "CROSS_GSTIN_STATE", "COMPLETE_DOCUMENTS"}
    html = client.get(status).content.decode()
    assert "3 items to fix." in html
