"""Issue 4.2: a duplicate rejects without review; the email gives a generic reason; the record is archived."""

from onboarding import intake, pipeline, samples
from onboarding.models import AuditEvent, CheckResult, Document, EmailLog, Outcome, Submission, Vendor

PDF = b"%PDF-1.4 rejection test "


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
    # Invariant 5: nothing says which check fired.
    for leak in ("RISK_", "duplicate", "Duplicate", "bank account", "PAN", "GSTIN", first.reference,
                 samples.ACME_PAN, "50100123456789", "/v/"):
        assert leak not in mail.text and leak not in mail.html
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
