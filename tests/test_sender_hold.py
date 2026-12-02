"""Issue 4.4 (edge case 4): documents from an unknown sender are held until the invited address answers."""

from datetime import timedelta

import pytest
from django.urls import reverse

from onboarding import access, holds, intake, pipeline, samples
from onboarding.models import AuditEvent, CheckResult, Document, EmailLog, Outcome, SenderHold, Submission, Vendor

PDF = b"%PDF-1.4 hold test "
S = Vendor.Status
H = SenderHold.Status
STRANGER = "assistant@gmail.example"


@pytest.fixture
def mail(fake_gmail, clock, django_capture_on_commit_callbacks):
    """Deliver an email and poll, with on-commit handlers (emails) run."""

    def deliver(vendor, sender=None, files=samples.INDIA_DOCUMENTS):
        clock.advance(timedelta(minutes=1))  # each email arrives after what came before
        fake_gmail.deliver(sender=sender or vendor.invited_email, subject=f"Re: {vendor.reference} documents",
                           attachments={name: PDF + name.encode() for name in files})
        with django_capture_on_commit_callbacks(execute=True):
            intake.poll(throttle=False)
        vendor.refresh_from_db()

    return deliver


@pytest.fixture
def submitted(vendor, fake_gmail):
    pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, actor="vendor",
                         values={**samples.india_company(), "contact_email": vendor.invited_email})
    Vendor.objects.filter(pk=vendor.pk).update(status=S.SUBMITTED)
    vendor.refresh_from_db()
    return vendor


@pytest.fixture
def status_path(vendor):
    return access.issue(vendor, access.Purpose.STATUS).path


def answer(client, status_path, hold, action, capture):
    with capture(execute=True):
        return client.post(f"{status_path}holds/{hold.pk}/", {"action": action}, follow=True)


# --- Hold -----------------------------------------------------------------------------


def test_unknown_sender_is_held_and_the_invited_address_is_asked(submitted, mail, fake_gmail):
    mail(submitted, sender=f"Someone <{STRANGER}>")
    hold = SenderHold.objects.get()
    assert hold.vendor == submitted and hold.sender == STRANGER and hold.status == H.PENDING
    assert list(hold.documents().values_list("held", flat=True)) == [True, True, True]
    assert submitted.status == S.SUBMITTED and not submitted.decisions.exists()  # nothing processed

    [ask] = [m for m in fake_gmail.outbox() if "Did you send" in m.subject]
    assert ask.to == [submitted.invited_email]  # never the sender
    assert ask.subject == f"{submitted.reference} · Did you send these documents?"
    assert STRANGER in ask.text and "PAN_acme.pdf" in ask.text and "/v/status/" in ask.text
    assert "5 days" in ask.text
    assert not fake_gmail.outbox(to=STRANGER)
    assert EmailLog.objects.get(kind=EmailLog.Kind.SENDER_CONFIRM).vendor == submitted
    event = AuditEvent.objects.get(action="sender.held")
    assert event.after["sender"] == STRANGER and event.after["documents"] == list(samples.INDIA_DOCUMENTS)


def test_status_page_asks_and_never_lists_held_files_as_received(submitted, mail, client, status_path):
    mail(submitted, sender=STRANGER)
    html = client.get(status_path).content.decode()
    assert f"Did {STRANGER} send these for you?" in html
    assert 'value="confirm">Yes, they' in html and 'value="decline">No, I don' in html
    assert "0 documents received" in html


def test_a_pending_hold_does_not_block_or_flag_the_run(submitted, mail):
    mail(submitted, sender=STRANGER, files=("PAN_x.pdf",))
    mail(submitted)  # the vendor's own documents
    result = CheckResult.objects.get(code="INTAKE_SENDER", submission__vendor=submitted)
    assert result.outcome == Outcome.PASS
    assert f"held until {submitted.invited_email} confirms" in result.internal_note
    assert submitted.status == S.APPROVED


# --- Confirm ----------------------------------------------------------------------------


def test_confirm_releases_the_documents_into_the_pipeline(submitted, mail, client, status_path,
                                                         django_capture_on_commit_callbacks):
    mail(submitted, sender=STRANGER)
    hold = SenderHold.objects.get()
    response = answer(client, status_path, hold, "confirm", django_capture_on_commit_callbacks)
    assert "are now with your documents" in response.content.decode()
    hold.refresh_from_db()
    submitted.refresh_from_db()
    assert hold.status == H.CONFIRMED and hold.decided_at
    assert not Document.objects.filter(held=True).exists()
    assert submitted.status == S.APPROVED  # form + documents: every check ran
    result = CheckResult.objects.get(code="INTAKE_SENDER", submission__vendor=submitted)
    assert result.outcome == Outcome.PASS and f"confirmed {STRANGER}" in result.internal_note
    assert AuditEvent.objects.filter(action="document.released", actor_type="vendor").count() == 3
    confirmed = AuditEvent.objects.get(action="sender.confirmed")
    assert confirmed.actor_type == "vendor" and confirmed.before == {"status": "pending"}


def test_a_released_file_answers_a_pending_fix(submitted, mail, client, status_path,
                                              django_capture_on_commit_callbacks):
    mail(submitted, files=("PAN_acme.pdf", "BANK_acme.pdf"))
    assert submitted.status == S.ACTION_NEEDED  # the GST certificate is missing
    mail(submitted, sender=STRANGER, files=("GST_acme.pdf",))
    answer(client, status_path, SenderHold.objects.get(), "confirm", django_capture_on_commit_callbacks)
    submitted.refresh_from_db()
    assert submitted.submissions.count() == 2 and submitted.status == S.APPROVED


# --- Decline and no reply -----------------------------------------------------------------


def test_decline_sends_the_onboarding_to_review(submitted, mail, client, status_path, fake_gmail,
                                               django_capture_on_commit_callbacks):
    mail(submitted, files=("PAN_acme.pdf", "BANK_acme.pdf"))
    assert submitted.status == S.ACTION_NEEDED
    mail(submitted, sender=STRANGER, files=("GST_acme.pdf",))
    response = answer(client, status_path, SenderHold.objects.get(), "decline", django_capture_on_commit_callbacks)
    assert "our team will check your onboarding" in response.content.decode()
    submitted.refresh_from_db()
    # A risk signal: every check runs now, though the GST certificate is still outstanding.
    assert submitted.status == S.UNDER_REVIEW
    result = CheckResult.objects.filter(code="INTAKE_SENDER", submission__vendor=submitted).latest("id")
    assert result.outcome == Outcome.REVIEW and result.vendor_message == ""
    assert result.evidence["senders"] == [STRANGER] and result.evidence["held"] == ["GST_acme.pdf"]
    assert "declined" in result.internal_note
    # The run records the hold it answers (#95).
    record = result.submission.run
    assert (record.trigger, record.source, record.actor) == ("sender_declined", {"hold": SenderHold.objects.get().pk}, "vendor")
    assert Document.objects.get(filename="GST_acme.pdf").held  # never processed
    assert AuditEvent.objects.get(action="sender.declined").actor_type == "vendor"
    # The vendor's page never says why.
    html = client.get(status_path).content.decode()
    assert STRANGER not in html and "INTAKE_SENDER" not in html


def test_decline_before_the_vendors_own_documents_waits_for_them(submitted, mail, client, status_path,
                                                                 django_capture_on_commit_callbacks):
    mail(submitted, sender=STRANGER)
    answer(client, status_path, SenderHold.objects.get(), "decline", django_capture_on_commit_callbacks)
    submitted.refresh_from_db()
    assert submitted.status == S.SUBMITTED
    assert AuditEvent.objects.filter(action="pipeline.waiting", after__trigger="sender_declined").exists()
    mail(submitted)  # the vendor's own documents: the first run goes to review
    assert submitted.status == S.UNDER_REVIEW


def test_no_reply_within_five_days_expires_to_review(submitted, mail, clock):
    mail(submitted, files=("PAN_acme.pdf", "BANK_acme.pdf"))
    mail(submitted, sender=STRANGER, files=("GST_acme.pdf",))
    clock.advance(timedelta(days=4, hours=23))
    intake.poll(throttle=False)
    assert SenderHold.objects.get().status == H.PENDING
    clock.advance(timedelta(hours=2))
    intake.poll(throttle=False)
    hold = SenderHold.objects.get()
    submitted.refresh_from_db()
    assert hold.status == H.EXPIRED and submitted.status == S.UNDER_REVIEW
    result = CheckResult.objects.filter(code="INTAKE_SENDER", submission__vendor=submitted).latest("id")
    assert result.outcome == Outcome.REVIEW and "didn't reply in time" in result.internal_note
    assert AuditEvent.objects.get(action="sender.expired").actor_type == "system"
    assert (result.submission.run.trigger, result.submission.run.source) == ("sender_expired", {"hold": hold.pk})


def test_an_answered_or_expired_hold_cannot_be_answered_again(submitted, mail, client, clock,
                                                              django_capture_on_commit_callbacks):
    mail(submitted, sender=STRANGER)
    hold = SenderHold.objects.get()
    clock.advance(timedelta(days=6))
    fresh = access.issue(submitted, access.Purpose.STATUS).path  # the first link expired too
    response = answer(client, fresh, hold, "confirm", django_capture_on_commit_callbacks)
    assert "already answered or has expired" in response.content.decode()
    hold.refresh_from_db()
    assert hold.status == H.EXPIRED and Document.objects.filter(held=True).count() == 3
    with pytest.raises(holds.HoldClosed):
        holds.decline(submitted, hold.pk)


def test_another_vendors_link_cannot_answer_the_hold(submitted, mail, client):
    mail(submitted, sender=STRANGER)
    other = Vendor.objects.create(name="Other", invited_email="other@example.com")
    path = access.issue(other, access.Purpose.STATUS).path
    client.post(f"{path}holds/{SenderHold.objects.get().pk}/", {"action": "confirm"})
    assert SenderHold.objects.get().status == H.PENDING


def test_a_finished_onboarding_holds_nothing_new(vendor, mail, fake_gmail):
    Vendor.objects.filter(pk=vendor.pk).update(status=S.APPROVED)
    mail(vendor, sender=STRANGER)
    assert not SenderHold.objects.exists()
    assert not [m for m in fake_gmail.outbox() if "Did you send" in m.subject]


def test_review_page_lists_the_holds(submitted, mail, client, status_path, reviewer_client,
                                     django_capture_on_commit_callbacks):
    mail(submitted, files=("PAN_acme.pdf", "BANK_acme.pdf"))
    mail(submitted, sender=STRANGER, files=("GST_acme.pdf",))
    answer(client, status_path, SenderHold.objects.get(), "decline", django_capture_on_commit_callbacks)
    html = reviewer_client.get(reverse("review_detail", args=[submitted.reference])).content.decode()
    assert "1 email from another address" in html and "GST_acme.pdf" in html and "Declined" in html
    assert "Sent from" in html and "Invited address" in html  # INTAKE_SENDER side by side
