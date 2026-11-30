"""Issue 3.2: the correction form unlocks only the flagged fields; the whole pipeline re-runs."""

import re

import pytest
from django.utils.html import escape

from onboarding import access, intake, pipeline, samples
from onboarding.models import AccessToken, CheckResult, Outcome, Submission, Vendor
from onboarding.rules import engine
from onboarding.vendor_forms import initial_from, unlocked_fields

SITE = "https://onboarding.example"
PDF = b"%PDF-1.4 correction test "


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


@pytest.fixture
def capture(django_capture_on_commit_callbacks):
    return django_capture_on_commit_callbacks


def decide(vendor, fake_gmail, capture, *, documents=samples.INDIA_DOCUMENTS, **overrides):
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


def fix_path(fake_gmail):
    mail = [m for m in fake_gmail.outbox() if "to fix" in m.subject][-1]
    return re.search(re.escape(SITE) + r"(/v/fix/[^\s]+/)", mail.text).group(1)


@pytest.fixture
def bad_ifsc(vendor, site, capture):
    """Action needed: the bank identifier fails the IFSC format."""
    decide(vendor, site, capture, bank_id_value="HDFC1234")
    assert vendor.status == Vendor.Status.ACTION_NEEDED
    return vendor


@pytest.fixture
def bad_phone(vendor, site, capture):
    """Action needed: the phone number isn't in international format."""
    decide(vendor, site, capture, phone="98765 43210")
    assert vendor.status == Vendor.Status.ACTION_NEEDED
    return vendor


def test_only_flagged_fields_are_shown(client, bad_ifsc, site):
    response = client.get(fix_path(site))
    assert response.status_code == 200
    html = response.content.decode()
    assert 'name="bank_id_value"' in html and 'value="HDFC1234"' in html
    for locked in ("legal_name", "pan", "gstin", "account_number", "phone", "bank_id_type"):
        assert f'name="{locked}"' not in html
    message = CheckResult.objects.filter(code="FORMAT_BANK_ID", outcome=Outcome.FIX).last().vendor_message
    assert escape(message) in html


def test_correction_stores_a_new_version_and_reruns_everything(client, bad_phone, site, capture):
    path = fix_path(site)
    with capture(execute=True):
        response = client.post(path, {"phone": "+91 98765 43210", "legal_name": "Forged Ltd",
                                      "pan": "ZZZZZ9999Z", "account_number": "1"})
    assert response.status_code == 302 and response.url.startswith("/v/status/")

    latest = pipeline.latest_submission(bad_phone)
    previous = bad_phone.submissions.get(version=latest.version - 1)
    assert latest.kind == Submission.Kind.CORRECTION
    assert latest.changed_fields == ["phone"]
    assert latest.phone == "+91 98765 43210"
    # Locked fields posted anyway are ignored.
    assert latest.legal_name == previous.legal_name and latest.tax_ids == previous.tax_ids
    assert latest.account_number == previous.account_number
    # Every registered check ran again on the merged submission.
    assert sorted(latest.check_results.values_list("code", flat=True)) == sorted(c.code for c in engine.checks())

    bad_phone.refresh_from_db()
    assert bad_phone.status == Vendor.Status.APPROVED
    assert any("Approved" in m.subject for m in site.outbox())

    status = client.get(response.url)
    assert "Correction received. Every stage ran again." in status.content.decode()


def test_correction_link_is_single_use(client, bad_ifsc, site, capture):
    path = fix_path(site)
    with capture(execute=True):
        client.post(path, {"bank_id_value": "HDFC0001234"})
    response = client.get(path)
    assert response.status_code == 410
    assert AccessToken.objects.get(purpose=AccessToken.Purpose.CORRECTION).used_at is not None


def test_unchanged_post_stores_nothing(client, bad_ifsc, site):
    path = fix_path(site)
    versions = bad_ifsc.submissions.count()
    response = client.post(path, {"bank_id_value": "HDFC1234"})
    assert response.status_code == 200
    assert "Nothing changed yet" in response.content.decode()
    assert bad_ifsc.submissions.count() == versions
    assert client.get(path).status_code == 200  # the link is not spent


def test_correcting_the_bank_identifier_goes_to_review(client, bad_ifsc, site, capture):
    """Any change to bank details goes to a person, even the fix we asked for (RISK_DETAILS_CHANGED)."""
    with capture(execute=True):
        client.post(fix_path(site), {"bank_id_value": "hdfc0001234"})
    latest = pipeline.latest_submission(bad_ifsc)
    assert latest.bank_id_value == "HDFC0001234" and latest.changed_fields == ["bank_id_value"]
    assert latest.check_results.get(code="FORMAT_BANK_ID").outcome == Outcome.PASS
    assert latest.check_results.get(code="RISK_DETAILS_CHANGED").outcome == Outcome.REVIEW
    bad_ifsc.refresh_from_db()
    assert bad_ifsc.status == Vendor.Status.UNDER_REVIEW


def test_still_wrong_correction_sends_a_new_fix_list(client, bad_phone, site, capture):
    with capture(execute=True):
        client.post(fix_path(site), {"phone": "98765"})
    bad_phone.refresh_from_db()
    assert bad_phone.status == Vendor.Status.ACTION_NEEDED
    assert len([m for m in site.outbox() if "to fix" in m.subject]) == 2


def test_link_stops_once_nothing_needs_fixing(client, vendor, site):
    Vendor.objects.filter(pk=vendor.pk).update(status=Vendor.Status.UNDER_REVIEW)
    link = access.issue(vendor, AccessToken.Purpose.CORRECTION)
    response = client.get(link.url.removeprefix(SITE))
    assert response.status_code == 410


def test_documents_only_fix_has_no_form(client, vendor, site, capture):
    decide(vendor, site, capture, documents=("PAN_acme.pdf", "BANK_acme.pdf"))
    html = client.get(fix_path(site)).content.decode()
    assert "<form" not in html.split("</header>")[-1].split("<footer")[0]
    assert "Send documents by replying to our email" in html


def test_gstin_flag_unlocks_the_not_registered_choice(vendor):
    assert unlocked_fields(["tax_ids.GSTIN", "state_region"], "IN") == [
        "state_in", "gstin", "not_gst_registered", "gst_declaration"]
    assert unlocked_fields(["state_region", "documents.TRC", "contact_email"], "DE") == ["state_region"]


def test_initial_from_round_trips_a_submission(vendor):
    from onboarding.vendor_forms import VendorForm

    values = {**samples.india_company(), "contact_email": vendor.invited_email}
    submission = pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")
    form = VendorForm(initial_from(submission))
    assert form.is_valid(), form.errors
    assert form.submission_fields(contact_email=vendor.invited_email) == {
        name: getattr(submission, name) for name in pipeline.SUBMISSION_FIELDS}
