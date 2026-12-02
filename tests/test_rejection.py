"""Issue 4.2: a duplicate rejects without review; the email gives a generic reason; the record is archived.

Issue 7.1: the reason is one fixed sentence, the same for every rejection, and the email carries a status link.
"""

import re

from django.utils import translation

from onboarding import intake, pipeline, samples
from onboarding.models import AuditEvent, CheckResult, Document, EmailLog, Outcome, Submission, Vendor

PDF = b"%PDF-1.4 rejection test "
REASON = "Reason: your application doesn't meet our vendor onboarding requirements."
STATUS_LINK = re.compile(r"https?://\S+/v/status/[^/\s]+/")


def onboard(vendor, values, fake_gmail, capture):
    """Form, then the documents by email from the invited address, with on-commit handlers run."""
    values = {**values, "contact_email": vendor.invited_email}
    with capture(execute=True):
        pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference} documents",
                       attachments={f"{name[:-4]}_{vendor.pk}.pdf": PDF + name.encode() + str(vendor.pk).encode()
                                    for name in samples.INDIA_DOCUMENTS})
    with capture(execute=True):
        intake.poll(throttle=False)
    vendor.refresh_from_db()
    return vendor


def test_duplicate_is_rejected_with_a_generic_email_and_archived(vendor, fake_gmail, django_capture_on_commit_callbacks):
    first = onboard(vendor, samples.india_company(), fake_gmail, django_capture_on_commit_callbacks)
    assert first.status == Vendor.Status.APPROVED
    copycat = Vendor.objects.create(name="Copycat Traders", invited_email="pay@copycat.example")
    copycat = onboard(copycat, samples.india_company(legal_name="Copycat Traders Pvt Ltd", trade_name=""),
                      fake_gmail, django_capture_on_commit_callbacks)

    assert copycat.status == Vendor.Status.REJECTED
    rejects = CheckResult.objects.filter(submission__vendor=copycat, outcome=Outcome.REJECT)
    assert {r.code for r in rejects} == {"RISK_DUPLICATE_BANK", "RISK_DUPLICATE_TAX_ID"}
    decision = copycat.decisions.get()
    assert decision.decided_by is None and not decision.is_override

    [mail] = fake_gmail.outbox(to=copycat.invited_email)[-1:]
    assert mail.subject == f"{copycat.reference} · Onboarding closed"
    assert "can't approve this onboarding" in mail.text
    assert REASON in mail.text and REASON in mail.html
    # Invariant 5: nothing says which check fired.
    for leak in ("RISK_", "duplicate", "Duplicate", "bank account", "PAN", "GSTIN", first.reference,
                 samples.ACME_PAN, "50100123456789", "/v/form/", "/v/fix/"):
        assert leak not in mail.text and leak not in mail.html
    assert len(STATUS_LINK.findall(mail.text)) == 1
    assert EmailLog.objects.get(vendor=copycat, kind=EmailLog.Kind.REJECTION).status == EmailLog.Status.SENT
    # Never a pending email for a rejection.
    assert not EmailLog.objects.filter(vendor=copycat, kind=EmailLog.Kind.PENDING).exists()

    documents = Document.objects.filter(vendor=copycat)
    assert documents.count() == 3 and all(d.archived_at for d in documents)
    assert AuditEvent.objects.filter(vendor=copycat, action="vendor.archived").exists()


def test_rejection_goes_only_to_the_invited_address(vendor, fake_gmail):
    from onboarding import outcomes

    log = outcomes.send_rejection(vendor, None)
    assert log.kind == EmailLog.Kind.REJECTION
    assert log.recipients == [vendor.invited_email]


def test_every_rejection_says_the_same_thing_whatever_the_decision(vendor, fake_gmail, reviewer):
    """A system duplicate and a reviewer's reject with a detailed note get the same email (invariant 5)."""
    from onboarding import outcomes
    from onboarding.models import Decision

    system = Decision.objects.create(vendor=vendor, status=Decision.Status.REJECTED, notes="Duplicate bank account.")
    by_reviewer = Decision.objects.create(vendor=vendor, status=Decision.Status.REJECTED, decided_by=reviewer,
                                          notes="Sanctions hit on the account holder; GSTIN belongs to VND-0001.")
    outcomes.send_rejection(vendor, system)
    outcomes.send_rejection(vendor, by_reviewer)
    first, second = fake_gmail.outbox(to=vendor.invited_email)[-2:]
    assert first.subject == second.subject
    assert STATUS_LINK.sub("LINK", first.text) == STATUS_LINK.sub("LINK", second.text)
    assert STATUS_LINK.sub("LINK", first.html) == STATUS_LINK.sub("LINK", second.html)
    for leak in ("Sanctions", "GSTIN", "VND-0001", "Duplicate"):
        assert leak not in second.text and leak not in second.html


def test_the_rejection_link_opens_the_status_page_with_no_detail(vendor, fake_gmail, client):
    from onboarding import outcomes
    from onboarding.models import Decision

    pipeline.set_status(vendor, Vendor.Status.REJECTED)
    outcomes.send_rejection(vendor, Decision.objects.create(vendor=vendor, status=Decision.Status.REJECTED))
    [mail] = fake_gmail.outbox(to=vendor.invited_email)[-1:]
    url = STATUS_LINK.search(mail.text).group(0)
    response = client.get(url[url.index("/v/"):])
    assert response.status_code == 200
    assert "We can&#x27;t onboard this vendor" in response.content.decode()


def test_rejection_reason_is_translated(vendor, fake_gmail):
    from onboarding import outcomes

    vendor.language = "de"
    vendor.save(update_fields=["language"])
    outcomes.send_rejection(vendor, None)
    [mail] = fake_gmail.outbox(to=vendor.invited_email)[-1:]
    assert "Grund:" in mail.text and REASON not in mail.text
    assert translation.get_language() != "de"  # the override didn't leak
