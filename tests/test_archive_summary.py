"""Issue 11.6: the archive summary, a stored record of each vendor's documents."""

import io
import json
import zipfile
from datetime import timedelta

import pytest
from django.urls import reverse

from onboarding import archive, intake, pipeline, samples
from onboarding.models import AppendOnlyError, ArchiveEntry, AuditEvent, Document, Submission, Vendor

VALUES = samples.india_company()


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = "https://onboarding.example"
    return fake_gmail


def send(fake_gmail, vendor, files, subject=None):
    fake_gmail.deliver(sender=vendor.invited_email, subject=subject or f"Re: {vendor.reference} documents",
                       attachments=files)
    intake.poll(throttle=False)
    vendor.refresh_from_db()


@pytest.fixture
def approved(vendor, fake_gmail, django_capture_on_commit_callbacks):
    values = {**VALUES, "contact_email": vendor.invited_email}
    pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")
    with django_capture_on_commit_callbacks(execute=True):
        send(fake_gmail, vendor, samples.document_files(VALUES, samples.INDIA_DOCUMENTS))
    assert vendor.status == Vendor.Status.APPROVED
    return vendor


def entry(vendor, doc_type, version=None):
    entries = ArchiveEntry.objects.filter(document__vendor=vendor, document__doc_type=doc_type)
    if version:
        entries = entries.filter(submission__version=version)
    return entries.order_by("-submission__version").first()


def test_one_entry_per_document_with_the_run(approved):
    run = approved.submissions.get()
    assert ArchiveEntry.objects.filter(submission=run).count() == 3
    bank = entry(approved, "BANK")
    assert bank.file["filename"] == "BANK_acme_cheque.pdf" and bank.file["format"] == "pdf"
    assert bank.file["sender"] == approved.invited_email and approved.reference in bank.file["subject"]
    assert bank.file["sha256"] == Document.objects.get(doc_type="BANK").sha256
    assert bank.declared == {"account_holder_name": VALUES["account_holder_name"],
                             "account_number": VALUES["account_number"], "bank_id": "IFSC HDFC0001234",
                             "bank_country": "IN"}
    assert bank.reading["status"] == "read" and bank.reading["source"] == "text_layer"
    assert bank.reading["engine"].startswith("pypdf") and bank.reading["type_read"] == "BANK"
    results = {m["label"]: m["result"] for m in bank.matches}
    assert results["Bank proof · Account number"] == "match" and results["Bank proof · Account holder"] == "match"
    assert results["Bank proof · MICR (the IFSC branch's)"] == "match"
    assert entry(approved, "PAN").cross == {"pan_consistency": "match"}


def test_the_summary_never_holds_the_text(approved):
    for e in ArchiveEntry.objects.filter(document__vendor=approved):
        assert "INCOME TAX DEPARTMENT" not in json.dumps([e.file, e.declared, e.reading, e.matches])


def test_later_runs_add_entries_and_never_rewrite_earlier_ones(vendor, fake_gmail, clock):
    values = {**VALUES, "contact_email": vendor.invited_email}
    pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")
    other = samples.india_company(tax_ids=[{"type": "PAN", "value": samples.OTHER_PAN},
                                           {"type": "GSTIN", "value": samples.ACME_GSTIN}])
    send(fake_gmail, vendor, samples.document_files(VALUES, ["GST_a.pdf", "BANK_a.pdf"])
         | samples.document_files(other, ["PAN_a.pdf"]))
    assert vendor.status == Vendor.Status.UNDER_REVIEW
    first = entry(vendor, "PAN", 1)
    before = (first.matches, first.declared, first.cross)
    clock.advance(timedelta(minutes=5))
    send(fake_gmail, vendor, samples.document_files(VALUES, ["PAN_fixed.pdf"]))  # under review: re-runs at once
    assert vendor.submissions.count() == 2
    first.refresh_from_db()
    assert (first.matches, first.declared, first.cross) == before
    assert entry(vendor, "PAN", 2).file["filename"] == "PAN_fixed.pdf"
    assert ArchiveEntry.objects.filter(submission__version=2).count() == 3
    with pytest.raises(AppendOnlyError):
        first.save()


def test_unread_documents_are_summarised_with_the_reason(vendor, fake_gmail, monkeypatch):
    monkeypatch.setattr("onboarding.reader.ocr.command", lambda: None)
    values = {**VALUES, "contact_email": vendor.invited_email}
    pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")
    png = b"\x89PNG\r\n\x1a\n"
    send(fake_gmail, vendor, {"PAN_a.png": png + b"1", "GST_a.png": png + b"2", "BANK_a.png": png + b"3"})
    pan = entry(vendor, "PAN")
    assert pan.reading["status"] == "not_read" and pan.reading["reason"].startswith("OCR not available")
    assert pan.matches == [] and pan.declared["PAN"] == samples.ACME_PAN


def test_manifest_includes_the_archive(approved, reviewer_client):
    response = reviewer_client.get(reverse("record_pack", args=[approved.reference]))
    data = json.loads(zipfile.ZipFile(io.BytesIO(response.content)).read("manifest.json"))
    assert len(data["archive"]) == 3
    assert {e["file"]["type"] for e in data["archive"]} == {"PAN", "GST", "BANK"}
    assert all(e["version"] == 1 and e["matches"] for e in data["archive"])


def test_fetching_stamps_verified_and_a_lost_file_is_marked_missing(approved, reviewer_client, fake_gmail):
    bank = Document.objects.get(vendor=approved, doc_type="BANK")
    assert bank.archived_at and bank.verified_at and bank.missing_since is None  # finalise fetched it
    fake_gmail.attachments.clear()  # the emails were deleted
    reviewer_client.get(reverse("record_pack", args=[approved.reference]))
    bank.refresh_from_db()
    assert bank.missing_since is not None
    assert AuditEvent.objects.filter(action="document.missing", object_id=str(bank.pk)).count() == 1
    reviewer_client.get(reverse("record_pack", args=[approved.reference]))  # still missing: stamped once
    assert AuditEvent.objects.filter(action="document.missing", object_id=str(bank.pk)).count() == 1
    # The summary survives: everything read is still on record.
    assert entry(approved, "BANK").matches


def test_vendor_page_shows_the_archive(approved, reviewer_client, fake_gmail):
    html = reviewer_client.get(reverse("vendor_detail", args=[approved.reference])).content.decode()
    assert "Archive · 3 documents" in html and "BANK_acme_cheque.pdf" in html
    assert "Bank proof · Account number" in html and "Verified" in html
    fake_gmail.attachments.clear()
    archive.record_pack(approved, actor="system")
    html = reviewer_client.get(reverse("vendor_detail", args=[approved.reference])).content.decode()
    assert "Missing since" in html
