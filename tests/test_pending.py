"""Issue 3.1: the pending email lists every fix item with its reason and a correction link."""

import re

import pytest

from onboarding import access, intake, pipeline, samples
from onboarding.models import AccessToken, CheckResult, EmailLog, Outcome, Submission, Vendor
from onboarding.rules import engine

SITE = "https://onboarding.example"
PDF = b"%PDF-1.4 pending test "


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


def decide(vendor, fake_gmail, capture, *, documents=samples.INDIA_DOCUMENTS, **overrides):
    """Form + emailed documents, with on-commit handlers (the emails) run."""
    values = {**samples.india_company(**overrides), "contact_email": vendor.invited_email}
    with capture(execute=True):
        submission = pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")
        engine.run(submission, trigger="form")
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}",
                       attachments={name: PDF + name.encode() for name in documents})
    with capture(execute=True):
        intake.poll(throttle=False)
    vendor.refresh_from_db()
    return vendor


def pending_mails(fake_gmail):
    return [m for m in fake_gmail.outbox() if "to fix" in m.subject]


def test_pending_email_lists_every_fix_item(vendor, fake_gmail, django_capture_on_commit_callbacks):
    decide(vendor, fake_gmail, django_capture_on_commit_callbacks,
           documents=("PAN_acme.pdf", "BANK_acme.pdf"), bank_id_value="HDFC1234", phone="98765")
    assert vendor.status == Vendor.Status.ACTION_NEEDED

    [mail] = pending_mails(fake_gmail)
    fixes = CheckResult.objects.filter(submission=pipeline.latest_submission(vendor), outcome=Outcome.FIX)
    assert fixes.count() == 3  # bank identifier, phone, missing GST certificate
    assert mail.subject == f"{vendor.reference} · 3 things to fix"
    assert mail.to == [vendor.invited_email]
    for result in fixes:
        assert result.vendor_message in mail.text
        assert result.internal_note not in mail.text
    assert "Request a full resubmission" in mail.text
    assert re.search(re.escape(SITE) + r"/v/fix/[^\s]+/", mail.text)
    assert re.search(re.escape(SITE) + r"/v/status/[^\s]+/", mail.text)

    log = EmailLog.objects.get(kind=EmailLog.Kind.PENDING)
    assert log.status == EmailLog.Status.SENT and log.vendor == vendor
    assert AccessToken.objects.filter(vendor=vendor, purpose=AccessToken.Purpose.CORRECTION).count() == 1


def test_review_with_fixes_sends_no_pending_email(vendor, fake_gmail, django_capture_on_commit_callbacks):
    """Under review outranks fix: nothing is asked of the vendor, and no reason leaks."""
    decide(vendor, fake_gmail, django_capture_on_commit_callbacks,
           account_holder_name="Rahul Sharma", phone="98765")
    assert vendor.status == Vendor.Status.UNDER_REVIEW
    assert pending_mails(fake_gmail) == []
    assert not EmailLog.objects.filter(kind=EmailLog.Kind.PENDING).exists()
    assert not AccessToken.objects.filter(vendor=vendor, purpose=AccessToken.Purpose.CORRECTION).exists()


def test_each_pending_decision_sends_a_fresh_link(vendor, fake_gmail, django_capture_on_commit_callbacks):
    """A later run that still needs fixes emails the current list; the old correction link stops working."""
    decide(vendor, fake_gmail, django_capture_on_commit_callbacks,
           documents=("PAN_acme.pdf", "BANK_acme.pdf"), phone="98765")
    first = AccessToken.objects.get(vendor=vendor, purpose=AccessToken.Purpose.CORRECTION)

    # The vendor answers the whole list (the phone, still not international, and the certificate).
    with django_capture_on_commit_callbacks(execute=True):
        pipeline.submit_correction(vendor, {**pipeline.current_values(vendor), "phone": "98766"}, token=first)
    assert len(pending_mails(fake_gmail)) == 1  # waiting for the certificate: no run, no email
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}",
                       attachments={"GST_acme.pdf": PDF})
    with django_capture_on_commit_callbacks(execute=True):
        intake.poll(throttle=False)
    vendor.refresh_from_db()

    assert vendor.status == Vendor.Status.ACTION_NEEDED
    first.refresh_from_db()
    latest = AccessToken.objects.filter(vendor=vendor, purpose=AccessToken.Purpose.CORRECTION).latest("pk")
    assert latest.pk != first.pk and first.used_at is not None
    second = pending_mails(fake_gmail)[-1]
    assert second.subject == f"{vendor.reference} · 1 thing to fix"
    assert "Send by replying to our email" not in second.text  # the GST certificate arrived


def test_send_failure_is_logged_not_raised(vendor, fake_gmail, django_capture_on_commit_callbacks):
    fake_gmail.fail.add("send")
    decide(vendor, fake_gmail, django_capture_on_commit_callbacks, phone="98765")
    assert vendor.status == Vendor.Status.ACTION_NEEDED
    log = EmailLog.objects.get(kind=EmailLog.Kind.PENDING)
    assert log.status == EmailLog.Status.FAILED and log.error


def test_new_link_for_a_correction_link_once_nothing_needs_fixing(vendor):
    from onboarding.views import new_link_purpose

    token = access.issue(vendor, AccessToken.Purpose.CORRECTION).token
    vendor.status = Vendor.Status.ACTION_NEEDED
    assert new_link_purpose(token) == AccessToken.Purpose.CORRECTION
    vendor.status = Vendor.Status.UNDER_REVIEW
    assert new_link_purpose(token) == AccessToken.Purpose.STATUS
