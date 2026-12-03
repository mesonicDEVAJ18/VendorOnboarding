"""Issue 11.2: documents are read at intake (PDF text layer) and DOC_IDS_MATCH compares what they say."""

import pytest
from django.urls import reverse

from onboarding import intake, pipeline, samples
from onboarding.models import AuditEvent, CheckResult, DocumentReading, Outcome, Submission, Vendor
from onboarding.reader import read as reader
from onboarding.reader.extract import identifiers, numbers

PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"


@pytest.fixture
def no_ocr(monkeypatch):
    """As on a machine without Tesseract (OCR itself is tested in test_ocr.py)."""
    monkeypatch.setattr("onboarding.reader.ocr.command", lambda: None)


def form_in(vendor, **overrides):
    values = {**samples.india_company(**overrides), "contact_email": vendor.invited_email}
    return pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")


def deliver(fake_gmail, vendor, files):
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference} documents", attachments=files)
    intake.poll(throttle=False)
    vendor.refresh_from_db()


def documents(values, names=samples.INDIA_DOCUMENTS):
    return samples.document_files(values, names)


def result(vendor, code="DOC_IDS_MATCH"):
    return CheckResult.objects.filter(submission__vendor=vendor, code=code).order_by("-submission__version").first()


# --- Extraction ---------------------------------------------------------------------------


def test_identifiers_by_kind():
    found = identifiers(
        "Permanent Account Number: aaaca1234f\nGSTIN 27AAACA1234F1ZA and 27AAACA1234F1ZB (bad check digit)\n"
        "IFSC: HDFC0001234  MICR Code: 302240007\nA/C No. 5010 0123 456789\nIBAN: DE89 3704 0044 0532 0130 00\n"
        "SWIFT/BIC: DEUTDEFF  UDYAM-MH-27-0001234"
    )
    assert found["PAN"] == ["AAACA1234F"]  # the PAN inside the GSTIN is not repeated
    assert found["GSTIN"] == ["27AAACA1234F1ZA"]  # only a GSTIN with a valid check digit
    assert found["IFSC"] == ["HDFC0001234"] and found["MICR"] == ["302240007"]
    assert found["ACCOUNT"] == ["50100123456789"]
    assert found["IBAN"] == ["DE89370400440532013000"] and found["SWIFT"] == ["DEUTDEFF"]
    assert found["UDYAM"] == ["UDYAM-MH-27-0001234"]
    assert numbers("cheque 000123456789 and 12345") == ["000123456789"]


def test_ocr_split_tokens_are_joined():
    found = identifiers("Permanent Account Number: AAACA1 234F | IFSC HDFC 0001234 | GSTIN 27AAACA1234F 1ZA")
    assert found["PAN"] == ["AAACA1234F"] and found["IFSC"] == ["HDFC0001234"]
    assert found["GSTIN"] == ["27AAACA1234F1ZA"]


def test_reading_keeps_identifiers_never_the_text():
    data = samples.pdf_document(samples.document_lines("PAN", samples.india_company()))
    reading = reader.read(data)
    assert reading.is_read and reading.source == reader.TEXT_LAYER and reading.engine.startswith("pypdf ")
    assert reading.identifiers == ["PAN:AAACA1234F"]
    assert reading.metadata["producer"] == "Vendor Onboarding samples" and reading.metadata["pages"] == 1
    assert "INCOME TAX" not in str(reading.fields)  # only the fields read: here the name and date of incorporation
    assert reading.fields["labels"] == {"name": "ACME TECHNOLOGIES PVT LTD", "incorporated": "15/06/2015"}
    assert reading.type_read == "PAN"


@pytest.mark.parametrize("data, reason", [
    (b"", "empty file"),
    (b"%PDF-1.4 not really a pdf", "not a readable PDF"),
    (PNG, "OCR not available"),
    (samples.pdf_document([]), "OCR not available"),
])
def test_unreadable_files_say_why(no_ocr, data, reason):
    reading = reader.read(data)
    assert reading.status == reader.NOT_READ and reason in reading.reason


# --- At intake ----------------------------------------------------------------------------


def test_every_attachment_is_read_and_audited_at_intake(vendor, fake_gmail):
    form_in(vendor)
    deliver(fake_gmail, vendor, documents(samples.india_company()))
    readings = {r.document.doc_type: r for r in DocumentReading.objects.filter(document__vendor=vendor)}
    assert set(readings) == {"PAN", "GST", "BANK"}
    assert readings["BANK"].ids("ACCOUNT") == ["50100123456789"] and readings["BANK"].ids("IFSC") == ["HDFC0001234"]
    assert AuditEvent.objects.filter(vendor=vendor, action="document.read").count() == 3
    assert DocumentReading.objects.filter(identifiers__contains=["GSTIN:27AAACA1234F1ZA"]).count() == 1


def test_documents_that_say_what_was_declared_pass(vendor, fake_gmail):
    form_in(vendor)
    deliver(fake_gmail, vendor, documents(samples.india_company()))
    check = result(vendor)
    assert check.outcome == Outcome.PASS
    assert [(r["label"], r["result"]) for r in check.evidence["matches"]] == [
        ("PAN card · PAN", "match"), ("GST certificate · GSTIN", "match"),
        ("Bank proof · Account number", "match"), ("Bank proof · IFSC", "match"),
        ("Bank proof · MICR (the IFSC branch's)", "match")]
    assert vendor.status == Vendor.Status.APPROVED


def test_a_different_pan_on_the_card_goes_to_review(vendor, fake_gmail):
    form_in(vendor)
    files = documents(samples.india_company(tax_ids=[{"type": "PAN", "value": samples.OTHER_PAN}]), ["PAN_a.pdf"])
    files |= documents(samples.india_company(), ["GST_a.pdf", "BANK_a.pdf"])
    deliver(fake_gmail, vendor, files)
    check = result(vendor)
    assert check.outcome == Outcome.REVIEW and check.vendor_message == ""
    assert check.fields == ["tax_ids.PAN"]
    assert f"document shows {samples.OTHER_PAN}" in check.internal_note
    assert vendor.status == Vendor.Status.UNDER_REVIEW


def test_a_bank_letter_for_another_account_goes_to_review(vendor, fake_gmail):
    form_in(vendor)
    other = samples.india_company(account_number="50100999999999", bank_id_value="ICIC0001234")
    deliver(fake_gmail, vendor, documents(samples.india_company(), ["PAN_a.pdf", "GST_a.pdf"])
            | documents(other, ["BANK_a.pdf"]))
    check = result(vendor)
    assert check.outcome == Outcome.REVIEW
    assert {r["field"]: r["result"] for r in check.evidence["matches"] if r["doc_type"] == "BANK"} == {
        "account_number": "mismatch", "bank_id_value": "mismatch", "micr": "mismatch"}


def test_a_document_without_the_identifier_goes_to_review(vendor, fake_gmail):
    form_in(vendor)
    files = documents(samples.india_company(), ["GST_a.pdf", "BANK_a.pdf"])
    files["PAN_a.pdf"] = samples.pdf_document(["INCOME TAX DEPARTMENT", "Name: ACME TECHNOLOGIES PVT LTD"])
    deliver(fake_gmail, vendor, files)
    check = result(vendor)
    assert check.outcome == Outcome.REVIEW and "not found in the document" in check.internal_note


def test_bank_letter_without_an_ifsc_still_passes_on_the_account(vendor, fake_gmail):
    form_in(vendor)
    files = documents(samples.india_company(), ["PAN_a.pdf", "GST_a.pdf"])
    files["BANK_a.pdf"] = samples.pdf_document(["Account confirmation", "Account No: 50100123456789"])
    deliver(fake_gmail, vendor, files)
    assert result(vendor).outcome == Outcome.PASS


def test_unread_files_are_not_applicable_with_the_reason(vendor, fake_gmail, no_ocr):
    form_in(vendor)
    deliver(fake_gmail, vendor, {"PAN_a.png": PNG + b"p", "GST_a.pdf": b"%PDF-1.4 g", "BANK_a.png": PNG + b"b"})
    check = result(vendor)
    assert check.outcome == Outcome.NA and check.internal_note.startswith("Not applicable")
    assert check.evidence["not_read"]["PAN"].startswith("OCR not available")
    assert "not a readable PDF" in check.evidence["not_read"]["GST"]


def test_review_page_shows_declared_next_to_read(vendor, fake_gmail, reviewer_client):
    form_in(vendor)
    files = documents(samples.india_company(tax_ids=[{"type": "PAN", "value": samples.OTHER_PAN}]), ["PAN_a.pdf"])
    files |= documents(samples.india_company(), ["GST_a.pdf", "BANK_a.pdf"])
    deliver(fake_gmail, vendor, files)
    html = reviewer_client.get(reverse("review_detail", args=[vendor.reference])).content.decode()
    assert "Read from the document" in html and "PAN card · PAN (mismatch)" in html
    assert samples.OTHER_PAN in html and samples.ACME_PAN in html
