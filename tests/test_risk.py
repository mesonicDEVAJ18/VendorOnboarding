"""Issue 4.1: stage 5 risk checks: duplicates reject, more than 3 resubmissions go to review."""

import hashlib
from datetime import timedelta

import pytest
from django.utils import timezone

from onboarding import pipeline, samples
from onboarding.models import CheckResult, Decision, Document, Outcome, Submission, Vendor
from onboarding.rules import engine

S = Vendor.Status
_n = iter(range(100, 1000))


def make_vendor(status=None, *, invited_later=False, email=None, **values):
    """A vendor whose latest version holds ``values`` (a clean Indian company by default).

    ``invited_later``: invited a second after now. The clock here ticks in 1 ms steps, so a vendor
    created right after another one's rejection can share its timestamp. ``email``: the invited
    address (and so the contact email), else a fresh one.
    """
    n = next(_n)
    vendor = Vendor.objects.create(name=f"Vendor {n}", invited_email=email or f"v{n}@example.com")
    if invited_later:
        Vendor.objects.filter(pk=vendor.pk).update(created_at=timezone.now() + timedelta(seconds=1))
        vendor.refresh_from_db()
    for name in samples.INDIA_DOCUMENTS:
        Document.objects.create(vendor=vendor, doc_type=name.split("_")[0], filename=name,
                                gmail_message_id="m", gmail_attachment_id=name,
                                sha256=hashlib.sha256(f"{vendor.pk}:{name}".encode()).hexdigest())
    submission = pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, actor="vendor",
                                      values={**values, "contact_email": vendor.invited_email})
    engine.run(submission, trigger="test")
    vendor.refresh_from_db()
    if status and vendor.status != status:
        Vendor.objects.filter(pk=vendor.pk).update(status=status)
        vendor.refresh_from_db()
        if status in Decision.Status.values:
            Decision.objects.create(vendor=vendor, submission=submission, status=status)
    return vendor


def results(vendor):
    latest = vendor.submissions.order_by("-version").first()
    return {r.code: r for r in CheckResult.objects.filter(submission=latest)}


def india(n, **overrides):
    return samples.india_company(legal_name=f"Firm {n} Pvt Ltd", trade_name="",
                                 account_holder_name=f"Firm {n} Pvt Ltd", **{**samples.india_ids(n, initial="F"), **overrides})


@pytest.mark.django_db
def test_stage_5_runs_duplicates_first():
    codes = [c.code for c in engine.checks() if c.stage == 5]
    assert codes == ["RISK_DUPLICATE_BANK", "RISK_DUPLICATE_TAX_ID", "RISK_PREVIOUSLY_REJECTED", "RISK_DOCUMENT_REUSED", "RISK_DOCUMENT_IDS_REUSED", "RISK_SHARED_CONTACT", "RISK_SANCTIONS",
                     "RISK_DETAILS_CHANGED", "RISK_RESUBMISSIONS"]


@pytest.mark.parametrize("other_status", [S.APPROVED, S.SUBMITTED, S.ACTION_NEEDED, S.UNDER_REVIEW])
def test_duplicate_bank_account_rejects(db, other_status):
    first = make_vendor(other_status, **india(1))
    dup = india(2, account_number=samples.india_ids(1, initial="F")["account_number"],
                account_number_confirm=samples.india_ids(1, initial="F")["account_number"],
                bank_id_value=samples.india_ids(1, initial="F")["bank_id_value"])
    second = make_vendor(**dup)
    result = results(second)["RISK_DUPLICATE_BANK"]
    assert result.outcome == Outcome.REJECT
    assert result.vendor_message == ""
    assert first.reference in result.internal_note
    assert result.evidence["account_number"] == dup["account_number"]
    assert result.evidence["other_vendors"] == [f"{first.reference} ({first.get_status_display().lower()})"]
    assert second.status == S.REJECTED


def test_same_account_number_at_another_bank_is_not_a_duplicate(db):
    make_vendor(**india(1))  # an HDFC branch
    second = make_vendor(**india(2, account_number=samples.india_ids(1, initial="F")["account_number"],
                                 account_number_confirm=samples.india_ids(1, initial="F")["account_number"],
                                 bank_id_value="ICIC0001234"))
    assert results(second)["RISK_DUPLICATE_BANK"].outcome == Outcome.PASS


@pytest.mark.parametrize("other_status, outcome", [
    (S.REJECTED, Outcome.REVIEW),  # no duplicate, but RISK_PREVIOUSLY_REJECTED (4.11)
    (S.AUTO_CLOSED, Outcome.PASS),
])
def test_finished_unsuccessful_vendors_are_not_duplicates(db, other_status, outcome):
    make_vendor(other_status, **india(1))
    second = make_vendor(invited_later=True, **india(2, **{k: samples.india_ids(1, initial="F")[k] for k in (
        "tax_ids", "account_number", "account_number_confirm", "bank_id_value")}))  # the same IDs
    outcomes = {code: r.outcome for code, r in results(second).items()}
    assert outcomes["RISK_DUPLICATE_BANK"] == Outcome.PASS
    assert outcomes["RISK_DUPLICATE_TAX_ID"] == Outcome.PASS
    assert outcomes["RISK_PREVIOUSLY_REJECTED"] == outcome
    assert second.status == (S.UNDER_REVIEW if outcome == Outcome.REVIEW else S.APPROVED)


@pytest.mark.parametrize("tax_type", ["PAN", "GSTIN"])
def test_duplicate_pan_or_gstin_rejects(db, tax_type):
    first = make_vendor(**india(1))
    theirs = {t["type"]: t["value"] for t in samples.india_ids(1, initial="F")["tax_ids"]}
    mine = {t["type"]: t["value"] for t in samples.india_ids(2, initial="F")["tax_ids"]}
    mine[tax_type] = theirs[tax_type]
    second = make_vendor(**india(2, tax_ids=[{"type": t, "value": v} for t, v in mine.items()]))
    result = results(second)["RISK_DUPLICATE_TAX_ID"]
    assert result.outcome == Outcome.REJECT
    assert result.fields == [f"tax_ids.{tax_type}"]
    assert result.evidence[tax_type.lower()] == theirs[tax_type]
    assert first.reference in result.internal_note
    assert second.status == S.REJECTED


def test_national_tax_id_is_compared_within_the_country(db):
    make_vendor(**samples.german_gmbh())
    elsewhere = samples.german_gmbh(country="AT", account_number="AT611904300234573201",
                                    account_number_confirm="AT611904300234573201")
    assert results(make_vendor(**elsewhere))["RISK_DUPLICATE_TAX_ID"].outcome == Outcome.PASS
    same = samples.german_gmbh(account_number="DE75512108001245126199", account_number_confirm="DE75512108001245126199")
    assert results(make_vendor(**same))["RISK_DUPLICATE_TAX_ID"].outcome == Outcome.REJECT


def test_own_earlier_versions_are_never_duplicates(db):
    vendor = make_vendor(**india(1))
    latest = vendor.submissions.get()
    values = {name: getattr(latest, name) for name in pipeline.SUBMISSION_FIELDS}
    again = pipeline.new_version(vendor, kind=Submission.Kind.DOCUMENTS, values=values, actor="vendor")
    engine.run(again, trigger="test")
    found = results(vendor)
    assert found["RISK_DUPLICATE_BANK"].outcome == Outcome.PASS
    assert found["RISK_DUPLICATE_TAX_ID"].outcome == Outcome.PASS


def test_only_the_other_vendors_latest_version_counts(db):
    first = make_vendor(S.ACTION_NEEDED, **india(1))
    moved = {name: getattr(first.submissions.get(), name) for name in pipeline.SUBMISSION_FIELDS}
    moved.update(samples.india_ids(3, initial="F"))
    pipeline.new_version(first, kind=Submission.Kind.CORRECTION, values=moved, actor="vendor")
    second = make_vendor(**india(1))  # first's old details
    assert results(second)["RISK_DUPLICATE_BANK"].outcome == Outcome.PASS


def test_blank_details_pass_as_not_applicable(db):
    vendor = make_vendor(**india(1, account_number="", account_number_confirm="", tax_ids=[]))
    found = results(vendor)
    assert found["RISK_DUPLICATE_BANK"].outcome == Outcome.NA
    assert found["RISK_DUPLICATE_TAX_ID"].outcome == Outcome.NA
    assert found["RISK_DUPLICATE_TAX_ID"].internal_note.startswith("Not applicable")


K = Submission.Kind


@pytest.mark.parametrize("kinds, outcome", [
    # A documents re-run is not a resubmission: 3 counted.
    ([K.CORRECTION, K.FULL_RESUBMISSION, K.DOCUMENTS, K.CORRECTION], Outcome.PASS),
    ([K.CORRECTION, K.FULL_RESUBMISSION, K.DOCUMENTS, K.CORRECTION, K.CORRECTION], Outcome.REVIEW),
])
def test_more_than_three_resubmissions_go_to_review(db, kinds, outcome):
    vendor = make_vendor(**india(1))
    values = {name: getattr(vendor.submissions.get(), name) for name in pipeline.SUBMISSION_FIELDS}
    for kind in kinds:
        latest = pipeline.new_version(vendor, kind=kind, values=values, actor="vendor")
    engine.run(latest, trigger="test")
    result = results(vendor)["RISK_RESUBMISSIONS"]
    assert result.outcome == outcome
    if outcome == Outcome.REVIEW:
        assert result.evidence["count"] == 4
        assert "4 times" in result.internal_note


# --- Shared contact details (issue 4.10) -------------------------------------------------


@pytest.mark.parametrize("field, mine", [
    ("phone", "+91-98765 4000 1"),  # same digits, written differently
    ("address", "1, LAKE ROAD - Powai, Mumbai"),  # same words and PIN
])
def test_contact_details_shared_with_another_vendor_go_to_review(db, field, mine):
    first = make_vendor(**india(1))
    theirs = samples.india_ids(1, initial="F")[field]
    second = make_vendor(**india(2, **{field: mine}))
    result = results(second)["RISK_SHARED_CONTACT"]
    assert result.outcome == Outcome.REVIEW and result.fields == [field]
    assert result.evidence[f"{field}_other_vendors"] == [f"{first.reference} (approved)"]
    assert theirs != mine and first.reference in result.internal_note
    assert second.status == S.UNDER_REVIEW


def test_a_contact_email_used_by_another_vendor_goes_to_review(db):
    first = make_vendor(**india(1))
    again = Vendor.objects.create(name="Same Inbox", invited_email=first.invited_email)  # re-invited after approval
    submission = pipeline.new_version(again, kind=Submission.Kind.INITIAL, actor="vendor",
                                      values={**india(2), "contact_email": again.invited_email})
    engine.run(submission, trigger="test")
    result = results(again)["RISK_SHARED_CONTACT"]
    assert result.fields == ["contact_email"] and result.outcome == Outcome.REVIEW


def test_own_contacts_and_rejected_vendors_are_not_shared(db):
    make_vendor(S.REJECTED, **india(1))
    second = make_vendor(**india(2, phone=samples.india_ids(1)["phone"], address=samples.india_ids(1)["address"]))
    assert results(second)["RISK_SHARED_CONTACT"].outcome == Outcome.PASS
    lone = make_vendor(**india(3))
    assert results(lone)["RISK_SHARED_CONTACT"].outcome == Outcome.PASS


# --- Details from a rejected vendor (issue 4.11) -----------------------------------------


def test_details_from_a_rejected_vendor_go_to_review(db):
    fraud = make_vendor(S.REJECTED, **india(1))
    ids = samples.india_ids(1, initial="F")
    again = make_vendor(invited_later=True, **india(2, account_number=ids["account_number"],
                                                   account_number_confirm=ids["account_number"],
                                                   bank_id_value=ids["bank_id_value"]))
    result = results(again)["RISK_PREVIOUSLY_REJECTED"]
    assert result.outcome == Outcome.REVIEW and result.fields == ["account_number"]
    assert result.evidence["bank_rejected_vendors"] == [f"{fraud.reference} (rejected)"]
    assert "Details from a rejected vendor" in result.internal_note and result.vendor_message == ""


def test_the_original_is_not_flagged_by_the_copycat_it_got_rejected(db):
    original = make_vendor(S.ACTION_NEEDED, **india(1))
    copycat = make_vendor(**india(1))
    assert copycat.status == S.REJECTED  # a duplicate of the original
    values = {name: getattr(original.submissions.get(), name) for name in pipeline.SUBMISSION_FIELDS}
    rerun = pipeline.new_version(original, kind=Submission.Kind.CORRECTION, values=values, actor="vendor")
    engine.run(rerun, trigger="test")
    assert results(original)["RISK_PREVIOUSLY_REJECTED"].outcome == Outcome.PASS
