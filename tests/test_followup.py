"""Issue 5.3: reminders after 5 days of silence, auto-close after 14, with a moved clock.

Issue 7.2: a final warning on day 12 that names the closing date.
"""

import re
from datetime import timedelta

import pytest
from django.utils import formats

from onboarding import access, daily, followup, intake, invites, pipeline, samples, tracker
from onboarding.models import AuditEvent, Decision, EmailLog, Submission, Vendor

S = Vendor.Status
SITE = "https://onboarding.example"
PDF = b"%PDF-1.4 followup "

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


@pytest.fixture
def run(django_capture_on_commit_callbacks):
    """Call a follow-up function with its after-commit handlers (emails, archive) run."""

    def call(func, *args):
        with django_capture_on_commit_callbacks(execute=True):
            return func(*args)

    return call


@pytest.fixture
def invited(team_admin, clock):
    vendor, _ = invites.invite(name="Acme Technologies", email="ops@acme.example", language="en", actor=team_admin)
    return vendor


def submit_form(vendor):
    token = access.issue(vendor, access.Purpose.FORM).token
    pipeline.submit_form(vendor, {**samples.india_company(), "contact_email": vendor.invited_email}, token=token)
    vendor.refresh_from_db()


def send_documents(vendor, fake_gmail, clock, run, files=samples.INDIA_DOCUMENTS):
    clock.advance(timedelta(minutes=1))
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}",
                       attachments={name: PDF + name.encode() for name in files})
    run(intake.poll)
    vendor.refresh_from_db()


def reminders(fake_gmail, vendor):
    return [m for m in fake_gmail.outbox(to=vendor.invited_email) if "Reminder" in m.subject]


def final_warnings(fake_gmail, vendor):
    return [m for m in fake_gmail.outbox(to=vendor.invited_email) if "Last reminder" in m.subject]


def link(message, kind):
    match = re.search(re.escape(SITE) + rf"/v/{kind}/([^\s\"<]+)/", message.text)
    return match.group(1) if match else None


# --- Reminders -----------------------------------------------------------------------------


def test_an_invited_vendor_is_reminded_on_day_five_with_a_fresh_form_link(invited, site, clock, run):
    old_form = link(site.outbox()[0], "form")
    clock.advance(timedelta(days=4, hours=23))
    assert run(followup.send_reminders) == {"sent": 0, "failed": 0}
    clock.advance(timedelta(hours=1))
    assert run(followup.send_reminders) == {"sent": 1, "failed": 0}

    [reminder] = reminders(site, invited)
    assert reminder.subject == f"{invited.reference} · Reminder: your onboarding form is waiting"
    assert "for 5 days" in reminder.text and "close this onboarding" in reminder.text
    new_form = link(reminder, "form")
    assert new_form and new_form != old_form
    assert access.find(new_form, access.Purpose.FORM).expires_at > clock.now()
    assert access.find(old_form, access.Purpose.FORM).expires_at <= clock.now()  # replaced
    assert link(reminder, "status")
    event = AuditEvent.objects.get(action="vendor.reminded")
    assert event.after["silent_days"] == 5 and event.after["status"] == S.INVITED and event.after["sent"]
    assert EmailLog.objects.get(kind=EmailLog.Kind.REMINDER).vendor == invited

    clock.advance(timedelta(days=1))
    assert run(followup.send_reminders)["sent"] == 0  # once per silence


def test_a_vendor_with_the_form_in_is_reminded_to_send_documents(invited, site, clock, run):
    submit_form(invited)
    assert invited.status == S.SUBMITTED
    clock.advance(timedelta(days=5))
    run(followup.send_reminders)
    [reminder] = reminders(site, invited)
    assert "waiting for your documents" in reminder.subject
    assert "Your documents, as a reply to our email" in reminder.text
    assert "PAN: PAN card" in reminder.text and link(reminder, "form") is None


def test_an_action_needed_vendor_gets_whats_still_open_and_a_correction_link(invited, site, clock, run):
    submit_form(invited)
    send_documents(invited, site, clock, run, files=("PAN_acme.pdf", "BANK_acme.pdf"))
    assert invited.status == S.ACTION_NEEDED  # the GST certificate is missing
    clock.advance(timedelta(days=5))
    run(followup.send_reminders)
    [reminder] = reminders(site, invited)
    assert "a few things still to fix" in reminder.subject
    assert "GST certificate" in reminder.text
    assert access.find(link(reminder, "fix"), access.Purpose.CORRECTION).used_at is None


def test_vendor_activity_restarts_the_silence(invited, site, clock, run):
    clock.advance(timedelta(days=4))
    submit_form(invited)
    clock.advance(timedelta(days=4))  # day 8, 4 days since the form
    assert run(followup.send_reminders)["sent"] == 0
    clock.advance(timedelta(days=1))
    assert run(followup.send_reminders)["sent"] == 1
    assert followup.silent_days(invited) == 5


def test_a_reminder_that_failed_to_send_is_tried_again_next_day(invited, site, clock, run):
    clock.advance(timedelta(days=5))
    site.fail.add("send")
    assert run(followup.send_reminders) == {"sent": 0, "failed": 1}
    site.fail.clear()
    clock.advance(timedelta(days=1))
    assert run(followup.send_reminders) == {"sent": 1, "failed": 0}


def test_vendors_under_review_or_finished_are_left_alone(team_admin, site, clock, run):
    for status in (S.UNDER_REVIEW, S.APPROVED, S.REJECTED):
        vendor = Vendor.objects.create(name=status, invited_email=f"{status}@acme.example")
        Vendor.objects.filter(pk=vendor.pk).update(status=status)
    clock.advance(timedelta(days=30))
    assert run(followup.send_reminders)["sent"] == 0
    assert run(followup.close_silent)["closed"] == 0
    assert not site.outbox()


# --- Final warning (issue 7.2) -------------------------------------------------------------


def test_days_five_twelve_and_fourteen(invited, site, clock, run, client):
    """Reminder on day 5, final warning on day 12, closed on day 14, one of each."""
    def day():
        return {"warn": run(followup.send_final_warnings)["sent"], "remind": run(followup.send_reminders)["sent"]}

    clock.advance(timedelta(days=5))
    assert day() == {"warn": 0, "remind": 1}
    clock.advance(timedelta(days=6, hours=23))  # day 11, 23:00
    assert day() == {"warn": 0, "remind": 0}
    old_form = link(reminders(site, invited)[0], "form")
    clock.advance(timedelta(hours=1))  # day 12
    assert day() == {"warn": 1, "remind": 0}

    [warning] = final_warnings(site, invited)
    closes_on = formats.date_format((invited.created_at + timedelta(days=14)).date())
    assert warning.subject == f"{invited.reference} · Last reminder: we'll close this onboarding on {closes_on}"
    assert warning.text.split("\n\n")[1].startswith(f"We'll close this onboarding on {closes_on}")
    assert "for 12 days" in warning.text
    new_form = link(warning, "form")
    assert new_form and new_form != old_form and link(warning, "status")
    assert access.find(new_form, access.Purpose.FORM).expires_at > clock.now()
    log = EmailLog.objects.get(kind=EmailLog.Kind.FINAL_WARNING)
    assert log.vendor == invited and log.status == EmailLog.Status.SENT
    event = AuditEvent.objects.get(action="vendor.final_warning")
    assert event.after["silent_days"] == 12 and event.after["sent"]

    clock.advance(timedelta(days=1))  # day 13: nothing new
    assert day() == {"warn": 0, "remind": 0}
    assert run(followup.close_silent)["closed"] == 0
    clock.advance(timedelta(days=1))  # day 14
    assert run(followup.close_silent)["closed"] == 1
    invited.refresh_from_db()
    assert invited.status == S.AUTO_CLOSED
    assert len(reminders(site, invited)) == 1 and len(final_warnings(site, invited)) == 1
    # The warning's form link is still within its 5 days, but the onboarding is closed.
    assert access.find(new_form, access.Purpose.FORM).expires_at > clock.now()
    assert client.get(f"/v/form/{new_form}/").status_code == 410
    with pytest.raises(pipeline.FormClosed):
        pipeline.submit_form(invited, {**samples.india_company(), "contact_email": invited.invited_email},
                             token=access.find(new_form, access.Purpose.FORM))


def test_a_vendor_first_seen_on_day_twelve_gets_only_the_final_warning(invited, site, clock, run):
    clock.advance(timedelta(days=12, hours=3))  # the job didn't run since the invite
    assert run(followup.send_final_warnings)["sent"] == 1
    assert run(followup.send_reminders)["sent"] == 0
    assert not reminders(site, invited) and len(final_warnings(site, invited)) == 1


def test_an_action_needed_final_warning_lists_whats_open_with_a_correction_link(invited, site, clock, run):
    submit_form(invited)
    send_documents(invited, site, clock, run, files=("PAN_acme.pdf", "BANK_acme.pdf"))
    assert invited.status == S.ACTION_NEEDED
    clock.advance(timedelta(days=12))
    run(followup.send_final_warnings)
    [warning] = final_warnings(site, invited)
    assert "GST certificate" in warning.text
    assert access.find(link(warning, "fix"), access.Purpose.CORRECTION).used_at is None


def test_a_final_warning_that_failed_to_send_is_tried_again_next_day(invited, site, clock, run):
    clock.advance(timedelta(days=12))
    site.fail.add("send")
    assert run(followup.send_final_warnings) == {"sent": 0, "failed": 1}
    site.fail.clear()
    clock.advance(timedelta(days=1))
    assert run(followup.send_final_warnings) == {"sent": 1, "failed": 0}
    clock.advance(timedelta(hours=1))
    assert run(followup.send_final_warnings) == {"sent": 0, "failed": 0}


def test_vendor_activity_after_the_final_warning_starts_a_new_silence(invited, site, clock, run):
    clock.advance(timedelta(days=12))
    run(followup.send_final_warnings)
    clock.advance(timedelta(hours=2))
    submit_form(invited)  # the vendor answers on day 12
    clock.advance(timedelta(days=2))
    assert run(followup.close_silent)["closed"] == 0
    clock.advance(timedelta(days=10))  # 12 days after the form: a new silence, a new warning
    assert run(followup.send_final_warnings)["sent"] == 1
    assert len(final_warnings(site, invited)) == 2


def test_the_final_warning_is_translated(team_admin, site, clock, run):
    vendor, _ = invites.invite(name="Acme GmbH", email="ops@acme.de", language="de", actor=team_admin)
    clock.advance(timedelta(days=12))
    run(followup.send_final_warnings)
    [warning] = [m for m in site.outbox(to=vendor.invited_email) if "Letzte Erinnerung" in m.subject]
    assert "schließen wir dieses Onboarding am" in warning.text


# --- Auto-close ----------------------------------------------------------------------------


def test_a_silent_invited_vendor_is_auto_closed_on_day_fourteen(invited, site, clock, run):
    clock.advance(timedelta(days=5))
    run(followup.send_reminders)
    clock.advance(timedelta(days=8, hours=23))
    assert run(followup.close_silent)["closed"] == 0
    clock.advance(timedelta(hours=1))
    assert run(followup.close_silent) == {"closed": 1, "vendors": [invited.reference]}

    invited.refresh_from_db()
    assert invited.status == S.AUTO_CLOSED
    decision = invited.decisions.get()
    assert decision.status == Decision.Status.AUTO_CLOSED and decision.submission is None
    assert decision.decided_by is None and decision.notes == "Silent for 14 days; auto-closed."
    made = AuditEvent.objects.get(action="decision.made")
    assert made.after["previous_status"] == S.INVITED and made.after["silent_days"] == 14
    assert AuditEvent.objects.filter(action="vendor.status_changed", after__status=S.AUTO_CLOSED).exists()

    closing = site.outbox()[-1]
    assert closing.subject == f"{invited.reference} · Onboarding closed"
    assert "for 14 days" in closing.text and "/v/" not in closing.text
    assert EmailLog.objects.filter(kind=EmailLog.Kind.AUTO_CLOSED, vendor=invited).count() == 1
    assert AuditEvent.objects.filter(action="vendor.archived", vendor=invited).exists()
    assert tracker.row_for(invited).reason == "Silent for 14 days; auto-closed."

    clock.advance(timedelta(days=5))
    assert run(followup.send_reminders)["sent"] == 0 and run(followup.close_silent)["closed"] == 0


def test_auto_close_keeps_the_latest_run_and_archives_its_documents(invited, site, clock, run):
    submit_form(invited)
    send_documents(invited, site, clock, run, files=("PAN_acme.pdf", "BANK_acme.pdf"))
    assert invited.status == S.ACTION_NEEDED
    clock.advance(timedelta(days=15))
    run(followup.close_silent)
    invited.refresh_from_db()
    decision = invited.decisions.latest("created_at", "pk")
    assert decision.status == Decision.Status.AUTO_CLOSED
    assert decision.submission == invited.submissions.get(kind=Submission.Kind.INITIAL)
    assert decision.notes == "Silent for 15 days; auto-closed."
    assert not invited.documents.filter(archived_at__isnull=True).exists()


def test_the_daily_job_closes_before_it_reminds(invited, site, clock, django_capture_on_commit_callbacks):
    clock.advance(timedelta(days=20))  # the job didn't run for a while
    with django_capture_on_commit_callbacks(execute=True):
        result = daily.run()
    assert result.steps["auto_close"]["closed"] == 1 and result.steps["reminders"]["sent"] == 0
    assert not reminders(site, invited)
