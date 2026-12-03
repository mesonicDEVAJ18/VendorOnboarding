"""Issue 11.4: per-document checks: what each document says against what was declared."""

from datetime import date, timedelta

import pytest

from onboarding import intake, pipeline, samples
from onboarding.models import AuditEvent, CheckResult, Document, Outcome, Submission, Vendor
from onboarding.reader.extract import dates, labelled, type_read

IN_DOCS = ("PAN_a.pdf", "GST_a.pdf", "BANK_a.pdf")
DE_DOCS = ("TRC_a.pdf", "BANK_a.pdf")


@pytest.fixture
def no_ocr(monkeypatch):
    monkeypatch.setattr("onboarding.reader.ocr.command", lambda: None)


def run(vendor, fake_gmail, declared, files):
    """Store the form (``declared``) and email ``files``; the run starts once both are in."""
    values = {**declared, "contact_email": vendor.invited_email}
    pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}", attachments=files)
    intake.poll(throttle=False)
    vendor.refresh_from_db()
    latest = vendor.submissions.order_by("-version").first()
    return {r.code: r for r in CheckResult.objects.filter(submission=latest)}


def rows(result, doc_type=None):
    return {r["label"]: r["result"] for r in result.evidence.get("matches", [])
            if doc_type is None or r["doc_type"] == doc_type}


def india(**overrides):
    return samples.india_company(**{"insurance_expiry": date.today() + timedelta(days=200), **overrides})


def german(**overrides):
    return samples.german_gmbh(**{"trc_expiry": date.today() + timedelta(days=300), **overrides})


# --- Reading helpers ------------------------------------------------------------------------


def test_labels_take_the_value_after_the_label_or_on_the_next_line():
    text = "1. Legal Name: Acme Technologies Pvt Ltd\nNAME\nACME TECHNOLOGIES PVT LTD\nNames of partners: -\n" \
           "Account Holder - Rahul Sharma\nPeriod of Insurance: From 1 April 2026 To 31st March 2027"
    found = labelled(text)
    assert found["legal_name"] == "Acme Technologies Pvt Ltd" and found["name"] == "ACME TECHNOLOGIES PVT LTD"
    assert found["holder"] == "Rahul Sharma" and "31st March 2027" in found["period"]
    assert dates(found["period"]) == [date(2026, 4, 1), date(2027, 3, 31)]
    assert dates("valid 2027-09-28 or 28.09.2027") == [date(2027, 9, 28), date(2027, 9, 28)]


def test_the_pan_card_date_of_incorporation_is_read(vendor, fake_gmail):
    run(vendor, fake_gmail, india(), samples.document_files(india(), IN_DOCS))
    reading = Document.objects.get(filename="PAN_a.pdf").reading
    assert reading.fields["labels"]["incorporated"] == "15/06/2015"
    assert reading.label("incorporated_on") == "2015-06-15"


@pytest.mark.parametrize("doc_type", ["PAN", "GST", "BANK", "MSME", "INSURANCE"])
def test_each_india_document_reads_as_its_type(doc_type):
    assert type_read("\n".join(samples.document_lines(doc_type, india())))[0] == doc_type


@pytest.mark.parametrize("doc_type", ["TRC", "BANK"])
def test_each_generic_document_reads_as_its_type(doc_type):
    assert type_read("\n".join(samples.document_lines(doc_type, german())))[0] == doc_type


def test_micro_is_not_micr_and_ties_read_as_nothing():
    assert type_read("Ministry of Micro, Small and Medium Enterprises")[0] == "MSME"
    assert type_read("IFSC and Policy No")[0] == ""


# --- Clean documents ------------------------------------------------------------------------


def test_clean_india_documents_pass_every_document_check(vendor, fake_gmail):
    docs = (*IN_DOCS, "MSME_a.pdf", "INSURANCE_a.pdf")
    results = run(vendor, fake_gmail, india(), samples.document_files(india(), docs))
    for code in ("DOC_TYPE_MATCH", "DOC_IDS_MATCH", "DOC_DETAILS_MATCH", "DOC_EXPIRY_MATCH", "DOC_CROSS_MATCH",
                 "DOC_METADATA", "RISK_DOCUMENT_IDS_REUSED"):
        assert results[code].outcome == Outcome.PASS, (code, results[code].internal_note)
    assert set(rows(results["DOC_DETAILS_MATCH"]).values()) == {"match"}
    assert rows(results["DOC_EXPIRY_MATCH"]) == {"Insurance certificate · End of cover": "match"}
    assert vendor.status == Vendor.Status.APPROVED


def test_clean_generic_documents_pass(vendor, fake_gmail):
    results = run(vendor, fake_gmail, german(), samples.document_files(german(), DE_DOCS))
    assert rows(results["DOC_DETAILS_MATCH"], "TRC") == {
        "Tax residency certificate · Name": "match", "Tax residency certificate · Country": "match",
        "Tax residency certificate · Tax ID": "match"}
    assert rows(results["DOC_IDS_MATCH"]) == {"Bank proof · Account number": "match", "Bank proof · SWIFT": "match"}
    assert vendor.status == Vendor.Status.APPROVED


# --- Mismatches: review, showing read next to declared ----------------------------------------


@pytest.mark.parametrize("doc_type, printed, label", [
    ("PAN", {"legal_name": "Zenith Traders Pvt Ltd"}, "PAN card · Name"),
    ("GST", {"legal_name": "Zenith Traders Pvt Ltd"}, "GST certificate · Legal name"),
    ("GST", {"entity_type": "llp_partnership"}, "GST certificate · Constitution of business"),
    ("GST", {"state_region": "Karnataka", "address": "1 MG Road, Bengaluru"}, "GST certificate · Address state"),
    ("BANK", {"account_holder_name": "Rahul Sharma"}, "Bank proof · Account holder"),
    ("MSME", {"legal_name": "Zenith Traders Pvt Ltd"}, "MSME certificate · Enterprise name"),
    ("INSURANCE", {"legal_name": "Zenith Traders Pvt Ltd"}, "Insurance certificate · Insured"),
])
def test_india_detail_mismatch_goes_to_review(vendor, fake_gmail, doc_type, printed, label):
    docs = (*IN_DOCS, "MSME_a.pdf", "INSURANCE_a.pdf")
    files = samples.document_files(india(), [d for d in docs if not d.startswith(doc_type)])
    files |= samples.document_files(india(**printed), [d for d in docs if d.startswith(doc_type)])
    result = run(vendor, fake_gmail, india(), files)["DOC_DETAILS_MATCH"]
    assert result.outcome == Outcome.REVIEW and result.vendor_message == ""
    assert rows(result)[label] == "mismatch"
    assert vendor.status == Vendor.Status.UNDER_REVIEW


def test_udyam_state_must_be_the_address_state(vendor, fake_gmail):
    declared = india(state_region="Karnataka", tax_ids=[{"type": "PAN", "value": samples.ACME_PAN},
                                                        {"type": "GSTIN", "value": "29AAACA1234F1Z" + "X"}])
    files = samples.document_files(declared, ("PAN_a.pdf", "BANK_a.pdf", "MSME_a.pdf"))
    result = run(vendor, fake_gmail, declared, files)["DOC_DETAILS_MATCH"]
    assert rows(result)["MSME certificate · Udyam state"] == "mismatch"  # UDYAM-MH-… for a Karnataka address


def test_generic_detail_mismatch_goes_to_review(vendor, fake_gmail):
    files = samples.document_files(german(country="AT", tax_ids=[{"type": "TAX_ID", "value": "ATU99999999"}]),
                                   ["TRC_a.pdf"]) | samples.document_files(german(), ["BANK_a.pdf"])
    result = run(vendor, fake_gmail, german(), files)["DOC_DETAILS_MATCH"]
    assert result.outcome == Outcome.REVIEW
    assert rows(result, "TRC")["Tax residency certificate · Country"] == "mismatch"
    assert rows(result, "TRC")["Tax residency certificate · Tax ID"] == "mismatch"


def test_expiry_read_differs_from_the_form(vendor, fake_gmail):
    printed = india(insurance_expiry=date.today() + timedelta(days=90))
    files = samples.document_files(india(), IN_DOCS) | samples.document_files(printed, ["INSURANCE_a.pdf"])
    result = run(vendor, fake_gmail, india(), files)["DOC_EXPIRY_MATCH"]
    assert result.outcome == Outcome.REVIEW and result.fields == ["insurance_expiry"]


def test_trc_validity_read_differs(vendor, fake_gmail):
    files = samples.document_files(german(trc_expiry=date.today() + timedelta(days=30)), ["TRC_a.pdf"])
    files |= samples.document_files(german(), ["BANK_a.pdf"])
    assert run(vendor, fake_gmail, german(), files)["DOC_EXPIRY_MATCH"].outcome == Outcome.REVIEW


def test_pan_card_and_gstin_disagree_across_documents(vendor, fake_gmail):
    other = india(tax_ids=[{"type": "PAN", "value": samples.OTHER_PAN}, {"type": "GSTIN", "value": samples.ACME_GSTIN}])
    files = samples.document_files(other, ["PAN_a.pdf"]) | samples.document_files(india(), ["GST_a.pdf", "BANK_a.pdf"])
    result = run(vendor, fake_gmail, other, files)["DOC_CROSS_MATCH"]
    assert result.outcome == Outcome.REVIEW
    assert samples.OTHER_PAN in result.internal_note and samples.ACME_PAN in result.internal_note


def test_wrong_micr_for_the_ifsc_goes_to_review(vendor, fake_gmail):
    files = samples.document_files(india(), ["PAN_a.pdf", "GST_a.pdf"])
    files["BANK_a.pdf"] = samples.pdf_document(["HDFC Bank", "IFSC: HDFC0001234", "MICR: 400240003",
                                                "A/C No: 50100123456789"])
    result = run(vendor, fake_gmail, india(), files)["DOC_IDS_MATCH"]
    assert result.outcome == Outcome.REVIEW and "302240007" in result.internal_note


@pytest.mark.parametrize("producer, outcome", [("Adobe Photoshop 25.0", Outcome.REVIEW),
                                               ("iLovePDF", Outcome.REVIEW),
                                               ("GSTN portal / iText 7", Outcome.PASS)])
def test_certificate_saved_by_an_editor_goes_to_review(vendor, fake_gmail, producer, outcome):
    files = samples.document_files(india(), ["PAN_a.pdf", "BANK_a.pdf"])
    files["GST_a.pdf"] = samples.pdf_document(samples.document_lines("GST", india()), producer=producer)
    result = run(vendor, fake_gmail, india(), files)["DOC_METADATA"]
    assert result.outcome == outcome
    assert result.evidence["GST_a.pdf"]["producer"] == producer


# --- Document type -----------------------------------------------------------------------------


def test_a_file_named_as_one_type_but_reading_as_another_is_retyped_and_noted(vendor, fake_gmail):
    """The PAN card came too, so nothing is missing: re-typed and noted, no fix (DOC_TYPE_MATCH never warns)."""
    files = samples.document_files(india(), ["PAN_a.pdf", "BANK_a.pdf"])
    files["PAN_copy2.pdf"] = samples.pdf_document(samples.document_lines("GST", india()))  # the GST certificate
    results = run(vendor, fake_gmail, india(), files)
    retyped = Document.objects.get(filename="PAN_copy2.pdf")
    assert retyped.doc_type == "GST" and retyped.reading.declared_type == "PAN"
    assert AuditEvent.objects.filter(action="document.retyped", object_id=str(retyped.pk)).exists()
    result = results["DOC_TYPE_MATCH"]
    assert result.outcome == Outcome.PASS and not result.vendor_message
    assert "PAN_copy2.pdf: named PAN, reads as GST; re-typed; a PAN is already in" in result.internal_note
    assert vendor.status == Vendor.Status.APPROVED


def test_a_retyped_file_asks_for_the_type_its_name_claimed(vendor, fake_gmail):
    """No PAN card came: the GST certificate named PAN is filed as GST and the PAN card asked for (fix)."""
    files = samples.document_files(india(), ["BANK_a.pdf"])
    files["PAN_a.pdf"] = samples.pdf_document(samples.document_lines("GST", india()))  # the GST certificate
    result = run(vendor, fake_gmail, india(), files)["DOC_TYPE_MATCH"]
    assert Document.objects.get(filename="PAN_a.pdf").doc_type == "GST"
    assert result.outcome == Outcome.FIX and result.fields == ["documents.PAN"]
    assert "PAN_a.pdf" in result.vendor_message and "so we filed it as that" in result.vendor_message
    assert vendor.status == Vendor.Status.ACTION_NEEDED


def test_an_unrecognised_name_is_typed_from_its_content(vendor, fake_gmail):
    files = samples.document_files(india(), ["PAN_a.pdf", "GST_a.pdf"])
    files["scan_0042.pdf"] = samples.pdf_document(samples.document_lines("BANK", india()))
    results = run(vendor, fake_gmail, india(), files)
    assert Document.objects.get(filename="scan_0042.pdf").doc_type == "BANK"
    assert results["INTAKE_FILE_TYPES"].outcome == Outcome.PASS
    assert results["DOC_TYPE_MATCH"].outcome == Outcome.PASS  # nothing to tell: it had no type


def test_a_file_matching_no_type_is_asked_for_again(vendor, fake_gmail):
    files = samples.document_files(india(), ["PAN_a.pdf", "BANK_a.pdf"])
    files["GST_a.pdf"] = samples.pdf_document(["Lunch menu", "Soup of the day"])
    result = run(vendor, fake_gmail, india(), files)["DOC_TYPE_MATCH"]
    assert result.outcome == Outcome.FIX and result.fields == ["documents.GST"]
    assert "GST_a.pdf" in result.vendor_message and vendor.status == Vendor.Status.ACTION_NEEDED


def test_a_type_the_vendor_picked_that_reads_as_another_is_a_fix(vendor, fake_gmail):
    from onboarding.rules import engine

    files = samples.document_files(india(), IN_DOCS)
    results = run(vendor, fake_gmail, india(), files)
    assert results["DOC_TYPE_MATCH"].outcome == Outcome.PASS
    bank = Document.objects.get(filename="BANK_a.pdf")
    bank.doc_type = "PAN"  # as if picked on the status page (no re-typing there)
    bank.save()
    Document.objects.filter(filename="PAN_a.pdf").update(doc_type="BANK")
    submission = pipeline.new_version(vendor, kind=Submission.Kind.DOCUMENTS,
                                      values=pipeline.current_values(vendor), actor="vendor")
    engine.run(submission, trigger="test")
    result = CheckResult.objects.get(submission=submission, code="DOC_TYPE_MATCH")
    assert result.outcome == Outcome.FIX and "reads as your" in result.vendor_message


# --- Not read: not applicable, never a silent pass ---------------------------------------------


def test_unreadable_documents_are_not_applicable_with_the_reason(vendor, fake_gmail, no_ocr):
    png = b"\x89PNG\r\n\x1a\n" + b"x"
    files = {"PAN_a.png": png + b"1", "GST_a.png": png + b"2", "BANK_a.png": png + b"3"}
    results = run(vendor, fake_gmail, india(), files)
    for code in ("DOC_TYPE_MATCH", "DOC_DETAILS_MATCH", "DOC_IDS_MATCH"):
        assert results[code].outcome == Outcome.NA and results[code].internal_note.startswith("Not applicable")
        assert results[code].evidence["not_read"]["PAN"].startswith("OCR not available")


# --- Identifiers on another vendor's documents --------------------------------------------------


def test_an_identifier_read_on_another_vendors_documents_goes_to_review(vendor, fake_gmail):
    first = Vendor.objects.create(name="First", invited_email="first@example.com")
    run(first, fake_gmail, india(), samples.document_files(india(), IN_DOCS, tag="first"))
    # A different vendor re-saves the first one's PAN card (new bytes, same PAN printed).
    mine = samples.india_ids(5, initial="A")
    declared = india(**mine)
    files = samples.document_files(declared, ["GST_b.pdf", "BANK_b.pdf"], tag="second")
    files["PAN_b.pdf"] = samples.pdf_document([*samples.document_lines("PAN", india()), "re-saved"])
    results = run(vendor, fake_gmail, declared, files)
    result = results["RISK_DOCUMENT_IDS_REUSED"]
    assert result.outcome == Outcome.REVIEW
    assert result.evidence["identifiers"] == [f"PAN:{samples.ACME_PAN}"]
    assert results["RISK_DOCUMENT_REUSED"].outcome == Outcome.PASS  # different bytes: SHA-256 misses it
