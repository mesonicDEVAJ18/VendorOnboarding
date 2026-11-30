"""Runs start only when the expected changes are in; the vendor sees the list on the status page."""

import pytest

from onboarding import access, expected, intake, pipeline, samples
from onboarding.models import AuditEvent, CheckResult, Outcome, StagedCorrection, Submission, Vendor

PDF = b"%PDF-1.4 expected changes test "


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = "https://onboarding.example"
    return fake_gmail


@pytest.fixture
def capture(django_capture_on_commit_callbacks):
    return django_capture_on_commit_callbacks


def form(vendor, capture, **overrides):
    values = {**samples.india_company(**overrides), "contact_email": vendor.invited_email}
    with capture(execute=True):
        pipeline.submit_form(vendor, values, token=access.issue(vendor, access.Purpose.FORM).token)
    vendor.refresh_from_db()


def email(vendor, site, capture, *names):
    site.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}",
                 attachments={name: PDF + name.encode() for name in names})
    with capture(execute=True):
        intake.poll(throttle=False)
    vendor.refresh_from_db()


def correct(vendor, capture, **changes):
    token = access.issue(vendor, access.Purpose.CORRECTION).token
    with capture(execute=True):
        ran = pipeline.submit_correction(vendor, {**pipeline.current_values(vendor), **changes}, token=token)
    vendor.refresh_from_db()
    return ran


def board(vendor):
    vendor.refresh_from_db()
    return {item.key: item.received for item in expected.expected_changes(vendor)}


def test_the_form_alone_waits_for_the_documents(vendor, site, capture):
    assert board(vendor) == {"form": False, "documents": False}
    form(vendor, capture)
    assert board(vendor) == {"form": True, "documents": False}
    assert not CheckResult.objects.exists() and vendor.status == Vendor.Status.SUBMITTED

    email(vendor, site, capture, *samples.INDIA_DOCUMENTS)
    v1 = Submission.objects.get()
    assert v1.check_results.exists() and v1.documents.count() == 3
    assert vendor.status == Vendor.Status.APPROVED and board(vendor) == {}


def test_missing_documents_sent_one_by_one_start_one_run(vendor, site, capture):
    form(vendor, capture)
    email(vendor, site, capture, "PAN_acme.pdf")
    assert vendor.status == Vendor.Status.ACTION_NEEDED
    assert board(vendor) == {"documents.GST": False, "documents.BANK": False}

    email(vendor, site, capture, "GST_acme.pdf")
    assert board(vendor) == {"documents.GST": True, "documents.BANK": False}
    assert vendor.submissions.count() == 1  # no run yet
    waiting = AuditEvent.objects.filter(action="pipeline.waiting").latest("created_at", "pk")
    assert waiting.after == {"trigger": "documents", "waiting": ["documents.BANK"]}

    email(vendor, site, capture, "BANK_acme.pdf")
    v2 = pipeline.latest_submission(vendor)
    assert (v2.version, v2.kind) == (2, Submission.Kind.DOCUMENTS)
    assert v2.changed_fields == ["documents.BANK", "documents.GST"]
    assert vendor.status == Vendor.Status.APPROVED


def test_document_first_then_correction_runs_at_the_correction(vendor, site, capture):
    form(vendor, capture, phone="98765")
    email(vendor, site, capture, "PAN_acme.pdf", "BANK_acme.pdf")
    assert board(vendor) == {"FORMAT_PHONE": False, "documents.GST": False}

    email(vendor, site, capture, "GST_acme.pdf")
    assert board(vendor) == {"FORMAT_PHONE": False, "documents.GST": True}
    assert vendor.submissions.count() == 1

    v2 = correct(vendor, capture, phone="+91 98765 43210")
    assert v2 is not None and v2.kind == Submission.Kind.CORRECTION
    assert v2.changed_fields == ["phone", "documents.GST"]
    assert vendor.status == Vendor.Status.APPROVED
    assert StagedCorrection.objects.get().submission == v2


def test_a_later_correction_replaces_the_staged_one(client, vendor, site, capture):
    form(vendor, capture, phone="98765")
    email(vendor, site, capture, "PAN_acme.pdf", "BANK_acme.pdf")
    assert correct(vendor, capture, phone="+91 98765 11111") is None  # waits for the certificate

    # A new correction link opens with what was sent, not the old run's values.
    link = access.issue(vendor, access.Purpose.CORRECTION)
    assert 'value="+91 98765 11111"' in client.get(link.path).content.decode()
    assert correct(vendor, capture, phone="+91 98765 22222") is None
    assert StagedCorrection.objects.count() == 2

    email(vendor, site, capture, "GST_acme.pdf")
    v2 = pipeline.latest_submission(vendor)
    assert v2.version == 2 and v2.phone == "+91 98765 22222"
    assert set(StagedCorrection.objects.values_list("submission", flat=True)) == {v2.pk}


def test_an_unrequested_document_starts_no_run(vendor, site, capture):
    form(vendor, capture, phone="98765")
    email(vendor, site, capture, *samples.INDIA_DOCUMENTS)
    assert board(vendor) == {"FORMAT_PHONE": False}
    email(vendor, site, capture, "MSME_acme.pdf")
    assert vendor.submissions.count() == 1 and vendor.status == Vendor.Status.ACTION_NEEDED

    v2 = correct(vendor, capture, phone="+91 98765 43210")
    assert v2.changed_fields == ["phone", "documents.MSME"]  # the extra file goes into the next run


def test_under_review_a_document_reruns_at_once(vendor, site, capture):
    form(vendor, capture, account_holder_name="Rahul Sharma")
    email(vendor, site, capture, *samples.INDIA_DOCUMENTS)
    assert vendor.status == Vendor.Status.UNDER_REVIEW and board(vendor) == {}
    email(vendor, site, capture, "MSME_acme.pdf")
    latest = pipeline.latest_submission(vendor)
    assert (latest.version, latest.kind) == (2, Submission.Kind.DOCUMENTS)
    assert latest.check_results.exists()


def test_status_page_shows_the_list(client, vendor, site, capture):
    form(vendor, capture, phone="98765")
    email(vendor, site, capture, "PAN_acme.pdf", "BANK_acme.pdf", "GST_acme.pdf")
    email(vendor, site, capture, "MSME_acme.pdf")
    status = access.issue(vendor, access.Purpose.STATUS).path
    html = client.get(status).content.decode()
    phone = CheckResult.objects.get(code="FORMAT_PHONE")
    assert "What we're waiting for" in html and "0 of 1 in" in html and "Waiting" in html
    assert phone.vendor_message in html and phone.internal_note not in html
    assert "We run every check once everything on this list is in." in html

    correct(vendor, capture, phone="+91 98765 43210")
    html = client.get(status).content.decode()
    assert "What we're waiting for" not in html  # approved: nothing is expected any more
    assert "Approved. Every check passed." in html


def test_team_vendor_page_shows_the_list(reviewer_client, vendor, site, capture):
    from django.urls import reverse

    form(vendor, capture, phone="98765")
    email(vendor, site, capture, "PAN_acme.pdf", "BANK_acme.pdf")
    html = reviewer_client.get(reverse("vendor_detail", args=[vendor.reference])).content.decode()
    assert "0 of 2 expected changes in" in html and "documents.GST" in html and "FORMAT_PHONE" in html
    assert CheckResult.objects.get(code="FORMAT_PHONE").outcome == Outcome.FIX
