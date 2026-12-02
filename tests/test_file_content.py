"""Issue 11.1: INTAKE_FILE_CONTENT, attachments are real PDF, JPEG or PNG files, not empty, within the limit."""

import pytest

from onboarding import expected, intake, pipeline, samples
from onboarding.models import CheckResult, Document, Outcome, Submission, Vendor
from onboarding.reader.sniff import file_format

PDF = b"%PDF-1.4\n% test\n"
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00"
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"


@pytest.mark.parametrize("data, fmt", [
    (PDF, "pdf"), (b"\xef\xbb\xbf%PDF-1.7 with a BOM first", "pdf"), (JPEG, "jpeg"), (PNG, "png"),
    (b"", ""), (b"PK\x03\x04 a zip renamed .pdf", ""), (b"<html>not a pdf</html>", ""), (b"GIF89a", ""),
])
def test_format_comes_from_the_first_bytes(data, fmt):
    assert file_format(data) == fmt


def form_in(vendor):
    values = {**samples.india_company(), "contact_email": vendor.invited_email}
    return pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")


def deliver(fake_gmail, vendor, files):
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference} documents", attachments=files)
    intake.poll(throttle=False)
    vendor.refresh_from_db()


def latest_result(vendor, code="INTAKE_FILE_CONTENT"):
    return CheckResult.objects.filter(submission__vendor=vendor, code=code).order_by("-submission__version").first()


def test_format_is_stored_at_intake_never_the_bytes(vendor, fake_gmail):
    form_in(vendor)
    deliver(fake_gmail, vendor, {"PAN_a.pdf": PDF + b"pan", "GST_a.jpg": JPEG + b"gst", "BANK_a.png": PNG + b"bank"})
    formats = dict(Document.objects.filter(vendor=vendor).values_list("doc_type", "file_format"))
    assert formats == {"PAN": "pdf", "GST": "jpeg", "BANK": "png"}
    result = latest_result(vendor)
    assert result.outcome == Outcome.PASS
    assert result.evidence == {"PAN_a.pdf": "pdf", "GST_a.jpg": "jpeg", "BANK_a.png": "png"}


@pytest.mark.parametrize("data, why", [
    (b"", "empty"),
    (b"PK\x03\x04 zip pretending to be a pdf", "not a PDF, JPEG or PNG"),
])
def test_empty_or_disguised_file_is_a_fix_asking_for_that_document(vendor, fake_gmail, data, why):
    form_in(vendor)
    deliver(fake_gmail, vendor, {"PAN_a.pdf": PDF + b"pan", "GST_a.pdf": data, "BANK_a.pdf": PDF + b"bank"})
    result = latest_result(vendor)
    assert result.outcome == Outcome.FIX
    assert result.fields == ["documents.GST"]
    assert why in result.internal_note and "GST_a.pdf" in result.vendor_message
    assert vendor.status == Vendor.Status.ACTION_NEEDED
    # The expected list asks for a new GST file; a good one completes it.
    assert [item.key for item in expected.outstanding(vendor)] == ["documents.GST"]
    deliver(fake_gmail, vendor, {"GST_new.pdf": PDF + b"gst"})
    assert latest_result(vendor).outcome == Outcome.PASS
    assert vendor.status == Vendor.Status.APPROVED


def test_file_over_the_limit_is_a_fix(vendor, fake_gmail, settings):
    settings.DOCUMENT_MAX_BYTES = 100
    form_in(vendor)
    deliver(fake_gmail, vendor, {"PAN_a.pdf": PDF + b"x" * 200, "GST_a.pdf": PDF, "BANK_a.pdf": PDF + b"b"})
    result = latest_result(vendor)
    assert result.outcome == Outcome.FIX and result.fields == ["documents.PAN"]
    assert "over the 100-byte limit" in result.internal_note


def test_unrecognised_file_is_left_to_the_file_types_check(vendor, fake_gmail):
    form_in(vendor)
    deliver(fake_gmail, vendor, {"PAN_a.pdf": PDF, "GST_a.pdf": PDF + b"g", "BANK_a.pdf": PDF + b"b",
                                 "scan.pdf": b"garbage"})
    assert latest_result(vendor).outcome == Outcome.PASS
    assert latest_result(vendor, "INTAKE_FILE_TYPES").outcome == Outcome.FIX


def test_documents_never_inspected_are_skipped(vendor):
    for doc_type in ("PAN", "GST", "BANK"):
        Document.objects.create(vendor=vendor, doc_type=doc_type, filename=f"{doc_type}.pdf",
                                gmail_message_id="m", gmail_attachment_id=doc_type, sha256=doc_type * 8)
    from onboarding.rules import engine
    engine.run(form_in(vendor), trigger="test")
    result = latest_result(vendor)
    assert result.outcome == Outcome.NA and "was inspected at intake (BANK.pdf, GST.pdf, PAN.pdf)" in result.internal_note


def test_vendor_message_is_translated(vendor, fake_gmail):
    vendor.language = "de"
    vendor.save(update_fields=["language"])
    form_in(vendor)
    deliver(fake_gmail, vendor, {"PAN_a.pdf": b"", "GST_a.pdf": PDF + b"g", "BANK_a.pdf": PDF + b"b"})
    message = latest_result(vendor).vendor_message
    assert "PAN_a.pdf" in message and "We can't use" not in message
