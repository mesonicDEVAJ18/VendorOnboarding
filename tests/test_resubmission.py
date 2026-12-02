"""Issue 3.3: resubmission requests (auto-granted, logged, full form) and RISK_DETAILS_CHANGED."""

import re

import pytest

from onboarding import intake, pipeline, samples
from onboarding.models import (
    AuditEvent, CheckResult, Outcome, ResubmissionRequest, StagedCorrection, Submission, Vendor,
)
from onboarding.rules import engine

SITE = "https://onboarding.example"
PDF = b"%PDF-1.4 resubmission test "


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


@pytest.fixture
def capture(django_capture_on_commit_callbacks):
    return django_capture_on_commit_callbacks


def email_documents(vendor, fake_gmail, capture, names):
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}",
                       attachments={name: PDF + name.encode() for name in names})
    with capture(execute=True):
        intake.poll(throttle=False)
    vendor.refresh_from_db()


@pytest.fixture
def missing_gst(vendor, site, capture):
    """Edge 3, version 1: pending for a missing GST certificate."""
    values = {**samples.india_company(), "contact_email": vendor.invited_email}
    with capture(execute=True):
        submission = pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")
        engine.run(submission, trigger="form")
    email_documents(vendor, site, capture, ["PAN_acme.pdf", "BANK_acme.pdf"])
    assert vendor.status == Vendor.Status.ACTION_NEEDED
    return vendor


def fix_path(fake_gmail):
    mail = [m for m in fake_gmail.outbox() if "to fix" in m.subject][-1]
    return re.search(re.escape(SITE) + r"(/v/fix/[^\s]+/)", mail.text).group(1)


def full_form(submission, **changes):
    """The full form's POST: every field as sent, plus ``changes``."""
    from onboarding.vendor_forms import initial_from

    data = {k: v for k, v in initial_from(submission).items() if v not in (False, None)}
    data.update(changes)
    return data


# --- Requesting -----------------------------------------------------------------------


def test_request_is_auto_granted_and_logged(client, missing_gst, site):
    path = fix_path(site)
    html = client.get(path).content.decode()
    assert f'href="{path}resubmit/"' in html

    response = client.post(f"{path}resubmit/", {"sections": ["bank", "documents"],
                                                 "reason": "  We changed  banks. "})
    assert response.status_code == 302 and response.url == path

    request = ResubmissionRequest.objects.get()
    assert request.vendor == missing_gst and request.granted_at is not None and request.submission is None
    assert request.fields_requested == ["bank", "documents"] and request.reason == "We changed banks."
    requested = AuditEvent.objects.get(action="resubmission.requested")
    granted = AuditEvent.objects.get(action="resubmission.granted")
    assert requested.actor_type == "vendor" and requested.after["reason"] == "We changed banks."
    assert granted.actor_type == "system" and granted.after["automatic"] is True
    assert requested.vendor == granted.vendor == missing_gst


def test_request_needs_sections_and_a_reason(client, missing_gst, site):
    response = client.post(f"{fix_path(site)}resubmit/", {"sections": [], "reason": " "})
    assert response.status_code == 200
    html = response.content.decode()
    assert "Choose at least one section." in html and "Tell us why" in html
    assert not ResubmissionRequest.objects.exists()


def test_granted_request_opens_the_whole_form_prefilled(client, missing_gst, site):
    path = fix_path(site)
    client.post(f"{path}resubmit/", {"sections": ["company"], "reason": "New trade name."})
    html = client.get(path).content.decode()
    assert "Full resubmission" in html
    for name in ("legal_name", "pan", "gstin", "account_number", "bank_id_value", "phone"):
        assert f'name="{name}"' in html
    assert 'value="Acme Technologies Pvt Ltd"' in html and 'value="50100123456789"' in html


def test_full_resubmission_waits_for_the_list_then_closes_the_grant(client, missing_gst, site, capture):
    path = fix_path(site)
    client.post(f"{path}resubmit/", {"sections": ["company"], "reason": "New trade name."})
    latest = pipeline.latest_submission(missing_gst)
    with capture(execute=True):
        response = client.post(path, full_form(latest, trade_name="Acme Cloud"))
    assert response.status_code == 302 and response.url.startswith("/v/status/")

    # Kept, not run: the GST certificate on the fix list hasn't arrived. The grant's form is spent.
    assert pipeline.latest_submission(missing_gst) == latest
    staged = StagedCorrection.objects.get()
    assert (staged.kind, staged.changed_fields, staged.submission) == ("full_resubmission", ["trade_name"], None)
    assert AuditEvent.objects.get(action="correction.staged").actor_type == "vendor"
    assert pipeline.open_grant(missing_gst) is None
    assert client.get(path).status_code == 410  # the link is spent
    assert pipeline.current_values(missing_gst)["trade_name"] == "Acme Cloud"

    # The certificate completes the list: one full_resubmission run takes both.
    email_documents(missing_gst, site, capture, ["GST_acme.pdf"])
    resubmission = pipeline.latest_submission(missing_gst)
    assert resubmission.kind == Submission.Kind.FULL_RESUBMISSION
    assert resubmission.changed_fields == ["trade_name", "documents.GST"]
    assert sorted(resubmission.check_results.values_list("code", flat=True)) == sorted(
        c.code for c in engine.checks())
    request = ResubmissionRequest.objects.get()
    assert request.submission == resubmission
    staged.refresh_from_db()
    assert staged.submission == resubmission
    assert AuditEvent.objects.get(action="resubmission.used").after["version"] == resubmission.version
    assert missing_gst.status == Vendor.Status.APPROVED  # nothing sensitive changed


def test_without_a_grant_only_flagged_fields_show(client, missing_gst, site):
    html = client.get(fix_path(site)).content.decode()
    assert 'name="legal_name"' not in html and "Send documents by replying" in html


def test_request_closed_once_nothing_needs_fixing(client, missing_gst, site, capture):
    path = fix_path(site)
    email_documents(missing_gst, site, capture, ["GST_acme.pdf"])
    assert missing_gst.status == Vendor.Status.APPROVED
    response = client.post(f"{path}resubmit/", {"sections": ["bank"], "reason": "Late change."})
    assert response.status_code == 410 and not ResubmissionRequest.objects.exists()


# --- Edge case 3 ----------------------------------------------------------------------


def test_edge3_bank_swap_on_resubmission_goes_to_review(client, missing_gst, site, capture):
    path = fix_path(site)
    client.post(f"{path}resubmit/", {"sections": ["bank", "documents"], "reason": "New bank account."})
    latest = pipeline.latest_submission(missing_gst)
    with capture(execute=True):
        client.post(path, full_form(latest, account_number="50100999999999", account_number_confirm="50100999999999"))
    email_documents(missing_gst, site, capture, ["GST_acme.pdf"])

    assert missing_gst.status == Vendor.Status.UNDER_REVIEW
    result = CheckResult.objects.filter(submission__vendor=missing_gst, code="RISK_DETAILS_CHANGED").latest("id")
    assert result.submission.kind == Submission.Kind.FULL_RESUBMISSION  # one run took both inputs
    assert result.outcome == Outcome.REVIEW and result.vendor_message == ""
    assert result.evidence["bank_account_before"] == ["50100123456789"]
    assert result.evidence["bank_account_after"] == "50100999999999"
    assert result.fields == ["account_number"]
    # The vendor is told nothing about why.
    for mail in site.outbox():
        assert "50100123456789" not in mail.text and "RISK" not in mail.text


# --- RISK_DETAILS_CHANGED -------------------------------------------------------------


def run(vendor, version_kind=Submission.Kind.INITIAL, **overrides):
    values = {**samples.india_company(**overrides), "contact_email": vendor.invited_email}
    submission = pipeline.new_version(vendor, kind=version_kind, values=values, actor="vendor")
    engine.run(submission, trigger="test")
    return submission.check_results.get(code="RISK_DETAILS_CHANGED")


def test_first_version_has_nothing_to_compare(vendor):
    assert run(vendor).outcome == Outcome.NA


def test_unchanged_details_pass(vendor):
    run(vendor)
    assert run(vendor, Submission.Kind.CORRECTION, phone="+91 98765 00000").outcome == Outcome.PASS


@pytest.mark.parametrize("changes, field", [
    ({"account_number": "50100999999999", "account_number_confirm": "50100999999999"}, "account_number"),
    ({"bank_id_value": "ICIC0001234"}, "bank_id_value"),
    ({"tax_ids": [{"type": "PAN", "value": samples.OTHER_PAN}, {"type": "GSTIN", "value": samples.ACME_GSTIN}]},
     "tax_ids.PAN"),
    ({"tax_ids": [{"type": "PAN", "value": samples.ACME_PAN}]}, "tax_ids.GSTIN"),  # GSTIN removed
])
def test_any_bank_pan_or_gstin_change_goes_to_review(vendor, changes, field):
    run(vendor)
    result = run(vendor, Submission.Kind.FULL_RESUBMISSION, **changes)
    assert result.outcome == Outcome.REVIEW and result.fields == [field]


def test_correcting_a_flagged_value_still_goes_to_review(vendor):
    """Strict (decided for 3.3): even a fix to a malformed PAN goes to a person."""
    first = run(vendor, tax_ids=[{"type": "PAN", "value": "AAACA1234"}, {"type": "GSTIN", "value": samples.ACME_GSTIN}])
    assert first.submission.check_results.get(code="FORMAT_PAN").outcome == Outcome.FIX
    assert run(vendor, Submission.Kind.CORRECTION).outcome == Outcome.REVIEW


def test_filling_in_a_blank_value_is_not_a_change(vendor):
    run(vendor, bank_id_value="")
    assert run(vendor, Submission.Kind.CORRECTION).outcome == Outcome.PASS


def test_change_stays_flagged_on_later_runs(vendor):
    run(vendor)
    run(vendor, Submission.Kind.FULL_RESUBMISSION, bank_id_value="ICIC0001234")
    later = run(vendor, Submission.Kind.DOCUMENTS, bank_id_value="ICIC0001234")
    assert later.outcome == Outcome.REVIEW
    assert later.evidence["bank_identifier_before"] == ["IFSC HDFC0001234"]
