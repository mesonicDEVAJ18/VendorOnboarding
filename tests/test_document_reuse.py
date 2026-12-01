"""Issue 4.9: one file sent as two documents (fix), or a file another vendor already sent (review)."""

import pytest

from onboarding import expected, intake, pipeline, samples
from onboarding.models import CheckResult, Outcome, Submission, Vendor

S = Vendor.Status
PDF = b"%PDF-1.4 reuse test "


@pytest.fixture
def send(fake_gmail, django_capture_on_commit_callbacks):
    """Email ``files`` ({name: bytes}) from the vendor and read the inbox."""

    def go(vendor, files):
        fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference} documents", attachments=files)
        with django_capture_on_commit_callbacks(execute=True):
            intake.poll(throttle=False)
        vendor.refresh_from_db()

    return go


def submit(vendor, **values):
    pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, actor="vendor",
                         values={**samples.india_company(**values), "contact_email": vendor.invited_email})


def latest(vendor, code):
    return CheckResult.objects.filter(submission__vendor=vendor, code=code).latest("id")


def test_one_file_sent_as_two_documents_asks_for_the_second(vendor, send):
    submit(vendor)
    scan = PDF + b"the PAN card"
    send(vendor, {"PAN_acme.pdf": scan, "GST_acme.pdf": scan, "BANK_acme.pdf": PDF + b"cheque"})
    result = latest(vendor, "DOC_REUSED")
    assert result.outcome == Outcome.FIX and result.fields == ["documents.GST"]
    assert "same file (PAN_acme.pdf) as your PAN card and your GST certificate" in result.vendor_message
    assert "Send your GST certificate" in result.vendor_message
    assert vendor.status == S.ACTION_NEEDED

    # The GST file on record is why it was asked for: it doesn't count as received.
    [item] = expected.expected_changes(vendor)
    assert item.key == "documents.GST" and not item.received
    send(vendor, {"GST_acme.pdf": PDF + b"the real GST certificate"})
    assert latest(vendor, "DOC_REUSED").outcome == Outcome.PASS
    assert vendor.status == S.APPROVED


def test_the_same_file_sent_twice_for_one_document_is_fine(vendor, send):
    submit(vendor)
    files = {name: PDF + name.encode() for name in samples.INDIA_DOCUMENTS}
    send(vendor, {"PAN_acme.pdf": files["PAN_acme.pdf"]})
    send(vendor, files)
    assert latest(vendor, "DOC_REUSED").outcome == Outcome.PASS
    assert vendor.status == S.APPROVED


def test_a_file_another_vendor_sent_goes_to_review(vendor, send):
    submit(vendor)
    shared = PDF + b"one cancelled cheque"
    send(vendor, {"PAN_acme.pdf": PDF + b"pan", "GST_acme.pdf": PDF + b"gst", "BANK_acme.pdf": shared})
    assert vendor.status == S.APPROVED

    other = Vendor.objects.create(name="Other Co", invited_email="ap@other.example")
    submit(other, legal_name="Acme Other Pvt Ltd", account_holder_name="Acme Other Pvt Ltd",
           **samples.india_ids(30, initial="A"))
    send(other, {"PAN_o.pdf": PDF + b"pan o", "GST_o.pdf": PDF + b"gst o", "BANK_o.pdf": shared})
    result = latest(other, "RISK_DOCUMENT_REUSED")
    assert result.outcome == Outcome.REVIEW and result.vendor_message == ""
    assert result.evidence["files"] == ["BANK_o.pdf"]
    assert result.evidence["other_vendors"] == [f"{vendor.reference} (approved)"]
    assert other.status == S.UNDER_REVIEW
    # The first vendor is final: nothing re-runs, and its own run had passed.
    assert latest(vendor, "RISK_DOCUMENT_REUSED").outcome == Outcome.PASS


def test_held_files_from_another_vendor_do_not_count(vendor, send, fake_gmail, django_capture_on_commit_callbacks):
    shared = PDF + b"forwarded cheque"
    other = Vendor.objects.create(name="Other Co", invited_email="ap@other.example")
    fake_gmail.deliver(sender="stranger@example.com", subject=f"Re: {other.reference}",
                       attachments={"BANK_x.pdf": shared})
    with django_capture_on_commit_callbacks(execute=True):
        intake.poll(throttle=False)
    submit(vendor)
    send(vendor, {"PAN_acme.pdf": PDF + b"pan", "GST_acme.pdf": PDF + b"gst", "BANK_acme.pdf": shared})
    assert latest(vendor, "RISK_DOCUMENT_REUSED").outcome == Outcome.PASS
