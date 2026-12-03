"""Issue 2.6: stage 1–4 checks on whole submissions (validators are unit-tested in test_validators.py)."""

import hashlib

from datetime import timedelta

import pytest

from onboarding import pipeline, samples
from onboarding.models import CheckResult, Document, Outcome, Submission, Vendor
from onboarding.rules import engine

S = Vendor.Status


def run(vendor, values, documents=samples.INDIA_DOCUMENTS):
    for name in documents:
        Document.objects.create(vendor=vendor, doc_type=name.split("_")[0], filename=name,
                                gmail_message_id="m", gmail_attachment_id=name,
                                sha256=hashlib.sha256(f"{vendor.pk}:{name}".encode()).hexdigest())
    values = {**values, "contact_email": vendor.invited_email}
    submission = pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")
    engine.run(submission, trigger="test")
    vendor.refresh_from_db()
    return {r.code: r for r in CheckResult.objects.filter(submission=submission)}


def outcomes(results):
    """Every outcome that isn't a pass or not applicable (#92)."""
    return {code: r.outcome for code, r in results.items() if r.outcome not in (Outcome.PASS, Outcome.NA)}


def not_applicable(results):
    return {code for code, r in results.items() if r.outcome == Outcome.NA}


def test_clean_indian_company_is_approved(vendor):
    results = run(vendor, samples.india_company())
    assert outcomes(results) == {}
    assert vendor.status == S.APPROVED
    expected = {"INTAKE_SENDER", "INTAKE_FILE_TYPES", "INTAKE_FILE_CONTENT", "COMPLETE_FIELDS", "COMPLETE_DOCUMENTS", "FORMAT_PAN",
                "FORMAT_GSTIN", "FORMAT_TAX_ID", "FORMAT_BANK_ID", "FORMAT_ACCOUNT_NUMBER", "FORMAT_ACCOUNT_MATCH",
                "FORMAT_EMAIL", "FORMAT_PHONE", "CROSS_PAN_GSTIN", "CROSS_GSTIN_STATE", "CROSS_GSTIN_REGISTRY", "CROSS_PAN_ENTITY",
                "CROSS_HOLDER_NAME", "CROSS_PAN_NAME", "CROSS_BANK_COUNTRY", "CROSS_BANK_ABROAD", "DOC_EXPIRY", "DOC_REUSED", "DOC_IDS_MATCH", "DOC_TYPE_MATCH", "DOC_DETAILS_MATCH", "DOC_EXPIRY_MATCH", "DOC_CROSS_MATCH", "DOC_METADATA", "RISK_DUPLICATE_BANK", "RISK_DUPLICATE_TAX_ID", "RISK_PREVIOUSLY_REJECTED", "RISK_DOCUMENT_REUSED", "RISK_DOCUMENT_IDS_REUSED", "RISK_SHARED_CONTACT", "RISK_SANCTIONS",
                "RISK_DETAILS_CHANGED", "RISK_RESUBMISSIONS"}
    assert set(results) == expected


def test_clean_german_company_is_approved(vendor):
    assert outcomes(run(vendor, samples.german_gmbh(), samples.GENERIC_DOCUMENTS)) == {}
    assert vendor.status == S.APPROVED


def test_edge_1_pan_inside_gstin_differs_goes_to_review(vendor):
    values = samples.india_company(tax_ids=[{"type": "PAN", "value": samples.OTHER_PAN},
                                            {"type": "GSTIN", "value": samples.ACME_GSTIN}])
    results = run(vendor, values)
    assert outcomes(results) == {"CROSS_PAN_GSTIN": Outcome.REVIEW}
    evidence = results["CROSS_PAN_GSTIN"].evidence
    assert evidence == {"pan": samples.OTHER_PAN, "pan_in_gstin": samples.ACME_PAN, "gstin": samples.ACME_GSTIN}
    assert results["CROSS_PAN_GSTIN"].vendor_message == ""
    assert vendor.status == S.UNDER_REVIEW


@pytest.mark.parametrize("legal, holder, outcome", [
    ("Acme Technologies Pvt Ltd", "ACME TECHNOLOGIES PRIVATE LIMITED", Outcome.PASS),  # edge 2a
    ("Acme Technologies Pvt. Ltd.", "M/s Acme Technologies Limited", Outcome.PASS),
    ("Acme Technologies Pvt Ltd", "Rahul Sharma", Outcome.REVIEW),  # edge 2b
    ("Acme Technologies Pvt Ltd", "Acme Tech Pvt Ltd", Outcome.PASS),  # a fixed abbreviation (#89)
    ("Acme Technologies Pvt Ltd", "Acme Techno Pvt Ltd", Outcome.REVIEW),  # not on the list: never fuzzy
])
def test_edge_2_holder_name(vendor, legal, holder, outcome):
    results = run(vendor, samples.india_company(legal_name=legal, trade_name="", account_holder_name=holder))
    assert results["CROSS_HOLDER_NAME"].outcome == outcome


def test_holder_may_match_the_trade_name(vendor):
    results = run(vendor, samples.india_company(account_holder_name="ACME"))
    assert results["CROSS_HOLDER_NAME"].outcome == Outcome.PASS


def test_missing_fields_and_documents_are_one_fix_each(vendor):
    values = samples.india_company(legal_name="", phone="", tax_ids=[{"type": "PAN", "value": samples.ACME_PAN}])
    results = run(vendor, values, documents=("PAN_a.pdf", "BANK_a.pdf"))
    fields = results["COMPLETE_FIELDS"]
    assert fields.outcome == Outcome.FIX
    assert fields.fields == ["legal_name", "phone", "tax_ids.GSTIN"]
    assert fields.vendor_message == "Fill in: Legal name, Phone, GSTIN."
    docs = results["COMPLETE_DOCUMENTS"]
    assert docs.outcome == Outcome.FIX and docs.fields == ["documents.GST"] and "GST_" in docs.vendor_message
    # Blank values aren't flagged twice by the format stage: nothing to check there (#92).
    assert results["FORMAT_PHONE"].outcome == Outcome.NA and results["FORMAT_GSTIN"].outcome == Outcome.NA
    assert vendor.status == S.ACTION_NEEDED


def test_not_gst_registered_needs_the_declaration_not_a_gstin(vendor):
    values = samples.india_company(gst_registered=False, gst_declaration=False,
                                   tax_ids=[{"type": "PAN", "value": samples.ACME_PAN}])
    results = run(vendor, values)
    assert results["COMPLETE_FIELDS"].fields == ["gst_declaration"]
    assert results["CROSS_GSTIN_STATE"].outcome == Outcome.NA


def test_registration_number_required_for_companies_only(vendor):
    values = samples.india_company(entity_type="individual", registration_number="",
                                   tax_ids=[{"type": "PAN", "value": "ABCPS1234K"},
                                            {"type": "GSTIN", "value": "27ABCPS1234K1ZM"}],
                                   account_holder_name="Acme")
    assert outcomes(run(vendor, values)) == {}


@pytest.mark.parametrize("change, code", [
    ({"tax_ids": [{"type": "PAN", "value": "AAACA1234"}, {"type": "GSTIN", "value": samples.ACME_GSTIN}]}, "FORMAT_PAN"),
    ({"tax_ids": [{"type": "PAN", "value": samples.ACME_PAN}, {"type": "GSTIN", "value": "27AAACA1234F1ZB"}]}, "FORMAT_GSTIN"),
    ({"bank_id_value": "HDFC1001234"}, "FORMAT_BANK_ID"),
    ({"bank_id_type": "swift", "bank_id_value": "HDFCINBB"}, "FORMAT_BANK_ID"),
    ({"account_number": "12345", "account_number_confirm": "12345"}, "FORMAT_ACCOUNT_NUMBER"),
    ({"account_number_confirm": "50100123456780"}, "FORMAT_ACCOUNT_MATCH"),
    ({"phone": "98765 43210"}, "FORMAT_PHONE"),
    ({"state_region": "Karnataka"}, "CROSS_GSTIN_STATE"),
    ({"entity_type": "llp_partnership"}, "CROSS_PAN_ENTITY"),
])
def test_each_fix(vendor, change, code):
    results = run(vendor, samples.india_company(**change))
    assert outcomes(results) == {code: Outcome.FIX}
    assert results[code].vendor_message and results[code].fields
    assert vendor.status == S.ACTION_NEEDED


def test_gstin_state_message_names_both_states(vendor):
    results = run(vendor, samples.india_company(state_region="Karnataka"))
    message = results["CROSS_GSTIN_STATE"].vendor_message
    assert "Maharashtra (code 27)" in message and "Karnataka" in message and "(code 29)" in message


def test_iban_country_needs_a_valid_iban(vendor):
    values = samples.german_gmbh(account_number="DE89370400440532013001", account_number_confirm="DE89370400440532013001")
    results = run(vendor, values, samples.GENERIC_DOCUMENTS)
    assert outcomes(results) == {"FORMAT_ACCOUNT_NUMBER": Outcome.FIX}


@pytest.mark.parametrize("days, outcome, status", [
    (-1, Outcome.FIX, S.ACTION_NEEDED), (0, Outcome.FIX, S.ACTION_NEEDED),
    (10, Outcome.WARN, S.APPROVED), (30, Outcome.WARN, S.APPROVED), (31, Outcome.PASS, S.APPROVED),
])
def test_document_expiry(vendor, clock, days, outcome, status):
    expiry = clock.now().date() + timedelta(days=days)
    results = run(vendor, samples.german_gmbh(trc_expiry=expiry), samples.GENERIC_DOCUMENTS)
    assert results["DOC_EXPIRY"].outcome == outcome
    assert vendor.status == status
    if outcome == Outcome.WARN:
        assert "remind you to renew" in results["DOC_EXPIRY"].vendor_message


def test_missing_required_expiry_is_a_fix(vendor):
    results = run(vendor, samples.german_gmbh(trc_expiry=None), samples.GENERIC_DOCUMENTS)
    assert results["DOC_EXPIRY"].outcome == Outcome.FIX and results["DOC_EXPIRY"].fields == ["trc_expiry"]


def test_optional_insurance_is_dated_only_when_sent(vendor, clock):
    assert run(vendor, samples.india_company())["DOC_EXPIRY"].outcome == Outcome.NA  # nothing to date
    other = Vendor.objects.create(name="B", invited_email="b@b.example")
    results = run(other, samples.india_company(), (*samples.INDIA_DOCUMENTS, "INSURANCE_policy.pdf"))
    assert results["DOC_EXPIRY"].outcome == Outcome.FIX


def test_clock_drives_expiry(vendor, clock):
    expiry = clock.now().date() + timedelta(days=60)
    clock.advance(timedelta(days=45))
    results = run(vendor, samples.german_gmbh(trc_expiry=expiry), samples.GENERIC_DOCUMENTS)
    assert results["DOC_EXPIRY"].outcome == Outcome.WARN  # 15 days left on the moved clock


@pytest.mark.parametrize("legal_name, entity, outcome", [
    ("Acme Technologies Pvt Ltd", "company", Outcome.PASS),  # ACME_PAN AAACA1234F: 5th letter A
    ("M/s. The Acme Co", "company", Outcome.PASS),  # prefixes ignored
    ("Zenith Technologies Pvt Ltd", "company", Outcome.REVIEW),  # someone else's PAN
    ("Zenith Partners LLP", "llp_partnership", Outcome.REVIEW),
    ("3M India Ltd", "company", Outcome.NA),  # not a letter: nothing to compare
])
def test_pan_5th_letter_is_the_names_initial(vendor, legal_name, entity, outcome):
    pan = samples.ACME_PAN if entity == "company" else "AAAFA1234F"
    values = samples.india_company(legal_name=legal_name, trade_name="", account_holder_name=legal_name,
                                   entity_type=entity, tax_ids=[{"type": "PAN", "value": pan}],
                                   gst_registered=False, gst_declaration=True)
    result = run(vendor, values)["CROSS_PAN_NAME"]
    assert result.outcome == outcome
    if outcome == Outcome.REVIEW:
        assert result.vendor_message == "" and result.evidence["pan_letter"] == "A"
        assert result.evidence["name_letter"] == "Z" and "may belong to another entity" in result.internal_note


def test_pan_name_skips_individuals_and_other_countries(vendor):
    values = samples.india_company(entity_type="individual", legal_name="Zoya Khan",
                                   tax_ids=[{"type": "PAN", "value": "AAAPA1234F"}])
    result = run(vendor, values)["CROSS_PAN_NAME"]
    assert result.outcome == Outcome.NA and result.internal_note.startswith("Not applicable")
    other = Vendor.objects.create(name="Beispiel", invited_email="b@example.com")
    assert run(other, samples.german_gmbh(), samples.GENERIC_DOCUMENTS)["CROSS_PAN_NAME"].outcome == Outcome.NA


@pytest.mark.parametrize("changes, points_to", [
    ({"bank_id_type": "ifsc", "bank_id_value": "HDFC0001234"}, "IN"),  # IFSC for a German bank
    ({"bank_id_value": "BNPAFRPP"}, "FR"),  # SWIFT of a French bank
    ({"account_number": "FR1420041010050500013M02606", "account_number_confirm": "FR1420041010050500013M02606"}, "FR"),
])
def test_bank_details_must_point_to_the_bank_country(vendor, changes, points_to):
    result = run(vendor, samples.german_gmbh(**changes), samples.GENERIC_DOCUMENTS)["CROSS_BANK_COUNTRY"]
    assert result.outcome == Outcome.FIX
    assert result.evidence["points_to"] == [points_to] and "bank_country" in result.fields
    assert "but you chose Germany as the bank's country" in result.vendor_message


def test_clean_bank_details_match_their_country(vendor):
    results = run(vendor, samples.german_gmbh(), samples.GENERIC_DOCUMENTS)
    assert results["CROSS_BANK_COUNTRY"].outcome == Outcome.PASS
    assert results["CROSS_BANK_ABROAD"].outcome == Outcome.PASS


def test_an_account_abroad_goes_to_review(vendor):
    values = samples.german_gmbh(country="AT", state_region="Wien")  # Austrian company, German account
    result = run(vendor, values, samples.GENERIC_DOCUMENTS)["CROSS_BANK_ABROAD"]
    assert result.outcome == Outcome.REVIEW and result.vendor_message == ""
    assert result.evidence == {"bank_country": "DE", "registered_in": "AT"}
    assert vendor.status == S.UNDER_REVIEW


def test_internal_notes_name_countries_in_english_whatever_the_vendor_language(vendor):
    vendor.language = "hi"
    vendor.save(update_fields=["language"])
    values = samples.german_gmbh(country="AT", state_region="Wien")
    result = run(vendor, values, samples.GENERIC_DOCUMENTS)["CROSS_BANK_ABROAD"]
    assert "(Germany)" in result.internal_note and "(Austria)" in result.internal_note
