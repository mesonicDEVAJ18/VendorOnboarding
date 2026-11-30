"""Issue 2.5: inbox intake (stage 0): match by reference + sender, classify, hash, re-run."""

import hashlib
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from onboarding import expected, intake, pipeline
from onboarding.models import (
    AuditEvent, CheckResult, Decision, Document, DocumentType, EmailLog, Outcome, Submission, Vendor,
)

PDF = b"%PDF-1.4 fake"


@pytest.fixture
def mailbox(fake_gmail):
    return fake_gmail


def submit(vendor, **values):
    """Store version 1 as the form would (no link needed here)."""
    base = {name: "" for name in pipeline.SUBMISSION_FIELDS}
    base.update(tax_ids=[], gst_registered=True, gst_declaration=False, insurance_expiry=None,
                trc_expiry=None, country="IN", legal_name="Acme", **values)
    submission = pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=base, actor="vendor")
    from onboarding.rules import engine

    engine.run(submission, trigger="form")
    return submission


def reply(mailbox, vendor, files=("PAN_acme.pdf", "GST_acme.pdf", "BANK_acme.pdf"), sender=None, subject=None):
    return mailbox.deliver(
        sender=sender or f"Riya <{vendor.invited_email.upper()}>",
        subject=subject or f"Re: {vendor.reference} · Details received",
        attachments={name: PDF + name.encode() for name in files},
    )


@pytest.mark.parametrize("filename, expected", [
    ("PAN_acme.pdf", "PAN"), ("pan-acme.pdf", "PAN"), ("GST.pdf", "GST"), ("Bank statement.pdf", "BANK"),
    ("INSURANCE_2027.pdf", "INSURANCE"), ("msme_udyam.jpg", "MSME"), ("TRC_2026.pdf", "TRC"),
    # Anywhere in the name, as a whole word, any case.
    ("my PAN.pdf", "PAN"), ("acme_pan.pdf", "PAN"), ("Acme GST certificate.pdf", "GST"),
    ("2026.11-acme-Bank-letter (1).PDF", "BANK"), ("acme_TRC.v2.pdf", "TRC"), ("PAN_pan_copy.pdf", "PAN"),
    # Not a whole word, only the extension, two types, or nothing.
    ("GSTIN_acme.pdf", "UNKNOWN"), ("PANCARD.pdf", "UNKNOWN"), ("company_letter.pdf", "UNKNOWN"),
    ("acme.pan", "UNKNOWN"), ("PAN_and_GST.pdf", "UNKNOWN"), ("scan001.pdf", "UNKNOWN"), ("", "UNKNOWN"),
])
def test_classify_by_word_anywhere(filename, expected):
    assert intake.classify(filename) == expected


@pytest.mark.parametrize("subject, expected", [
    ("Re: VND-0042 · Start your onboarding", "VND-0042"), ("docs for vnd-12345", "VND-12345"),
    ("VND-42", None), ("no reference", None), ("XVND-0042", None),
])
def test_reference_in_subject(subject, expected):
    assert intake.reference_in(subject) == expected


def test_reply_from_invited_address_stores_documents_and_reruns(vendor, mailbox):
    v1 = submit(vendor)
    message_id = reply(mailbox, vendor)

    result = intake.poll(throttle=False)
    assert result.fetched == 1 and len(result.processed) == 1 and result.documents == 3

    log = EmailLog.objects.get(direction="in")
    assert log.vendor == vendor and log.processed_at is not None
    docs = {d.doc_type: d for d in Document.objects.all()}
    assert set(docs) == {"PAN", "GST", "BANK"}
    pan = docs["PAN"]
    assert pan.gmail_message_id == message_id and pan.gmail_attachment_id and not pan.held
    assert pan.sha256 == hashlib.sha256(PDF + b"PAN_acme.pdf").hexdigest() and pan.size == len(PDF) + 12
    assert pan.archived_at is None  # verified only at finalisation; the file is never stored

    v2 = Submission.objects.get(version=2)
    assert v2.kind == Submission.Kind.DOCUMENTS
    assert v2.changed_fields == ["documents.BANK", "documents.GST", "documents.PAN"]
    assert v2.legal_name == v1.legal_name and pan.submission == v2
    assert CheckResult.objects.filter(submission=v2, code="INTAKE_SENDER", outcome=Outcome.PASS).exists()
    assert Decision.objects.filter(submission=v2).exists()  # documents in: the run decides
    actions = list(AuditEvent.objects.values_list("action", flat=True))
    assert "email.matched" in actions and actions.count("document.received") == 3


def test_polling_again_processes_nothing_new(vendor, mailbox):
    submit(vendor)
    reply(mailbox, vendor)
    intake.poll(throttle=False)
    again = intake.poll(throttle=False)
    assert again.fetched == 0 and again.processed == []
    assert Document.objects.count() == 3 and Submission.objects.count() == 2


def test_documents_before_the_form_wait_for_it(client, vendor, mailbox):
    reply(mailbox, vendor)
    intake.poll(throttle=False)
    assert not Submission.objects.exists()
    vendor.refresh_from_db()
    assert vendor.status == Vendor.Status.INVITED
    assert AuditEvent.objects.get(action="pipeline.waiting").after == {"trigger": "documents", "waiting": ["form"]}

    from onboarding import access

    link = access.issue(vendor, access.Purpose.FORM)
    client.post(link.path, {"country": "IN", "legal_name": "Acme"})
    v1 = Submission.objects.get()
    assert set(Document.objects.values_list("submission", flat=True)) == {v1.pk}
    assert Decision.objects.filter(submission=v1).exists()  # form + documents: decided at once


def test_unknown_sender_documents_are_held(vendor, mailbox):
    submit(vendor)
    reply(mailbox, vendor, sender="Someone <colleague@acme.example>")
    intake.poll(throttle=False)
    assert Document.objects.filter(held=True).count() == 3
    assert Submission.objects.count() == 1  # held documents never trigger a run
    assert AuditEvent.objects.filter(action="document.held").count() == 3
    assert AuditEvent.objects.get(action="email.matched").after["sender_matched"] is False


def test_held_documents_wait_for_the_invited_address(vendor, mailbox):
    """A pending hold isn't processed and doesn't flag the run; declined or no reply does (test_sender_hold)."""
    submit(vendor)
    reply(mailbox, vendor, sender="colleague@acme.example", files=("PAN_x.pdf",))
    reply(mailbox, vendor)
    intake.poll(throttle=False)
    result = CheckResult.objects.get(code="INTAKE_SENDER", submission__version=2)
    assert result.outcome == Outcome.PASS and result.vendor_message == ""
    assert "colleague@acme.example" in result.internal_note and "held until" in result.internal_note


def test_unrecognised_file_asks_for_a_fix_once(vendor, mailbox):
    submit(vendor)
    reply(mailbox, vendor, files=("PAN_acme.pdf", "scan001.pdf"))
    intake.poll(throttle=False)
    first = CheckResult.objects.get(code="INTAKE_FILE_TYPES", submission__version=2)
    assert first.outcome == Outcome.FIX and "scan001.pdf" in first.vendor_message
    assert Document.objects.get(filename="scan001.pdf").doc_type == DocumentType.UNKNOWN

    # A correctly named file answers the unrecognised-file item; the run waits for the rest of the list.
    reply(mailbox, vendor, files=("GST_acme.pdf",))
    intake.poll(throttle=False)
    vendor.refresh_from_db()
    items = {item.key: item for item in expected.expected_changes(vendor)}
    assert items["INTAKE_FILE_TYPES"].received and items["documents.GST"].received
    assert not items["documents.BANK"].received and not items["COMPLETE_FIELDS"].received
    assert not Submission.objects.filter(version=3).exists()


def test_unmatched_email_is_logged_and_skipped(vendor, mailbox):
    mailbox.deliver(sender="x@spam.example", subject="Re: VND-9999 hello", attachments={"PAN.pdf": PDF})
    mailbox.deliver(sender="x@spam.example", subject="VND without number", attachments={})
    intake.poll(throttle=False)
    assert not Document.objects.exists()
    assert AuditEvent.objects.filter(action="email.unmatched").count() == 2
    assert not EmailLog.objects.filter(direction="in", processed_at__isnull=True).exists()


def test_attachment_failure_leaves_the_message_for_the_next_poll(vendor, mailbox):
    submit(vendor)
    message_id = reply(mailbox, vendor, files=("PAN_acme.pdf",))
    saved = dict(mailbox.attachments)
    mailbox.attachments.clear()
    result = intake.poll(throttle=False)
    assert result.processed == [] and not Document.objects.exists()
    assert EmailLog.objects.get(gmail_message_id=message_id).processed_at is None

    mailbox.attachments.update(saved)
    retry = intake.poll(throttle=False)
    assert retry.fetched == 0 and len(retry.processed) == 1  # re-read by ID, not re-fetched
    assert Document.objects.count() == 1


def test_list_failure_is_reported_not_raised(vendor, mailbox):
    mailbox.fail.add("list")
    result = intake.poll(throttle=False)
    assert result.error and result.processed == []


def test_final_vendor_gets_no_rerun(vendor, mailbox):
    submit(vendor)
    Vendor.objects.filter(pk=vendor.pk).update(status=Vendor.Status.APPROVED)
    reply(mailbox, vendor)
    intake.poll(throttle=False)
    assert Submission.objects.count() == 1
    assert AuditEvent.objects.filter(action="document.after_final").exists()


def test_poll_is_throttled_per_vendor_and_for_the_team(vendor, mailbox):
    assert not intake.poll(reference=vendor.reference).throttled
    assert intake.poll(reference=vendor.reference).throttled
    assert not intake.poll(reference="VND-9999").throttled
    assert not intake.poll().throttled
    assert intake.poll().throttled


def test_process_inbox_command(vendor, mailbox, capsys):
    submit(vendor)
    reply(mailbox, vendor)
    call_command("process_inbox")
    assert "processed 1, 3 document(s)" in capsys.readouterr().out


def test_check_inbox_button(reviewer_client, vendor, mailbox, clock):
    submit(vendor)
    reply(mailbox, vendor)
    when = timezone.localtime(clock.now()).strftime("%H:%M:%S")
    html = reviewer_client.post(reverse("check_inbox"), follow=True).content.decode()
    expected = (f"Inbox checked at {when}: 1 new email, 3 documents. "
                f"{vendor.reference}: Submitted → Pending: action needed.")
    assert expected in html


def test_repeat_click_reports_the_same_check_not_a_stale_notice(reviewer_client, vendor, mailbox, clock):
    """#60: a second click inside the throttle shows the first check's result, with its time."""
    submit(vendor)
    reply(mailbox, vendor)
    when = timezone.localtime(clock.now()).strftime("%H:%M:%S")
    reviewer_client.post(reverse("check_inbox"))
    clock.advance(timedelta(seconds=3))
    html = reviewer_client.post(reverse("check_inbox"), follow=True).content.decode()
    assert f"Inbox checked at {when}: 1 new email, 3 documents." in html
    assert "seconds ago" not in html
    assert Document.objects.count() == 3  # the second click didn't read the inbox again


def test_click_during_a_running_check_says_so(reviewer_client, db, clock):
    from django.core.cache import cache

    started = clock.now()
    cache.add("intake:poll", 1, timeout=15)
    cache.set(intake.LAST_CHECK_KEY, {"started": started.isoformat(), "finished": False})
    html = reviewer_client.post(reverse("check_inbox"), follow=True).content.decode()
    assert f"A check started at {timezone.localtime(started):%H:%M:%S} is still running" in html


def test_no_new_mail_says_so(reviewer_client, db, mailbox):
    html = reviewer_client.post(reverse("check_inbox"), follow=True).content.decode()
    assert ": no new email." in html


def test_check_inbox_button_disables_itself(reviewer_client, db):
    html = reviewer_client.get(reverse("tracker")).content.decode()
    assert "data-check-inbox" in html and 'data-busy-label="Checking inbox…"' in html
    assert "js/check_inbox.js" in html


def test_check_inbox_needs_a_team_member(client, db):
    response = client.post(reverse("check_inbox"))
    assert response.status_code == 302 and response["Location"].startswith(reverse("login"))
