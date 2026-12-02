"""Issue 5.2: the daily job: steps in order, failures isolated, --at, and the cron endpoint."""

from datetime import timedelta
from io import StringIO

import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from onboarding import clock as clock_module, daily, pipeline, samples
from onboarding.models import AuditEvent, EmailLog, SenderHold, Submission

pytestmark = pytest.mark.django_db

TOKEN = "daily-test-token"


@pytest.fixture(autouse=True)
def mailbox(fake_gmail):
    """Never the real Gmail: the job reads the inbox."""
    return fake_gmail


def run_job(*args):
    out, err = StringIO(), StringIO()
    call_command("daily_job", *args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


def test_the_job_reads_the_inbox_and_audits_the_run(vendor, fake_gmail):
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}",
                       attachments={"PAN_acme.pdf": b"%PDF-1.4 pan"})
    out, _ = run_job()
    assert "inbox: fetched 1, processed 1, documents 1" in out and "holds: expired 0" in out
    assert EmailLog.objects.filter(direction=EmailLog.Direction.IN, processed_at__isnull=False).count() == 1
    event = AuditEvent.objects.get(action="job.daily_ran")
    assert event.actor_type == "system"
    assert set(event.after["steps"]) == {name for name, _ in daily.STEPS}
    assert event.after["errors"] == {}


def test_overdue_sender_holds_expire(vendor, fake_gmail, clock):
    pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, actor="vendor",
                         values={**samples.india_company(), "contact_email": vendor.invited_email})
    fake_gmail.deliver(sender="someone@else.example", subject=f"Re: {vendor.reference}",
                       attachments={"PAN_acme.pdf": b"%PDF-1.4 pan"})
    run_job()
    assert SenderHold.objects.get().status == SenderHold.Status.PENDING
    clock.advance(timedelta(days=6))
    out, _ = run_job()
    assert "holds: expired 1" in out
    assert SenderHold.objects.get().status == SenderHold.Status.EXPIRED


def test_a_failing_step_is_reported_and_the_rest_still_run(monkeypatch, db):
    ran = []

    def broken():
        raise RuntimeError("boom")

    monkeypatch.setattr(daily, "STEPS", [("first", broken), ("second", lambda: ran.append(1) or {"done": 1})])
    result = daily.run()
    assert ran == [1] and result.steps == {"second": {"done": 1}}
    assert result.errors == {"first": "RuntimeError: boom"} and not result.ok
    assert AuditEvent.objects.get(action="job.daily_ran").after["errors"] == {"first": "RuntimeError: boom"}
    with pytest.raises(SystemExit):
        run_job()
    assert cache.get(daily.LOCK_KEY) is None  # the lock is freed after a failure


def test_a_run_already_going_is_skipped(db):
    cache.add(daily.LOCK_KEY, "running")
    result = daily.run()
    assert result.skipped and not result.steps
    assert not AuditEvent.objects.filter(action="job.daily_ran").exists()
    out, _ = run_job()
    assert "still running" in out


def test_at_runs_as_of_that_day_and_puts_the_clock_back(db):
    out, _ = run_job("--at", "2027-01-15")
    assert "Running as of 2027-01-15 09:00" in out
    out, _ = run_job("--at", "2027-01-16T18:30")
    assert "Running as of 2027-01-16 18:30" in out
    first, second = AuditEvent.objects.filter(action="job.daily_ran").order_by("created_at")
    assert timezone.localtime(first.created_at).isoformat().startswith("2027-01-15T09:00")
    assert timezone.localtime(second.created_at).isoformat().startswith("2027-01-16T18:30")
    assert not clock_module.is_frozen()


def test_at_rejects_a_bad_date(db):
    from django.core.management.base import CommandError

    with pytest.raises(CommandError):
        run_job("--at", "next tuesday")
    with pytest.raises(CommandError):
        run_job("--at", "2027-02-30")


# --- The cron endpoint ---------------------------------------------------------------------


def test_the_endpoint_is_off_without_a_token(client, settings):
    settings.DAILY_JOB_TOKEN = ""
    assert client.post(reverse("daily_job"), HTTP_AUTHORIZATION=f"Bearer {TOKEN}").status_code == 404


def test_the_endpoint_needs_the_token(client, settings):
    settings.DAILY_JOB_TOKEN = TOKEN
    assert client.post(reverse("daily_job")).status_code == 403
    assert client.post(reverse("daily_job"), HTTP_AUTHORIZATION="Bearer wrong").status_code == 403
    assert client.get(reverse("daily_job"), HTTP_AUTHORIZATION=f"Bearer {TOKEN}").status_code == 405
    assert not AuditEvent.objects.filter(action="job.daily_ran").exists()


def test_the_endpoint_runs_the_job(client, settings, fake_gmail):
    settings.DAILY_JOB_TOKEN = TOKEN
    response = client.post(reverse("daily_job"), HTTP_AUTHORIZATION=f"Bearer {TOKEN}")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok" and set(body["steps"]) == {name for name, _ in daily.STEPS}
    assert AuditEvent.objects.filter(action="job.daily_ran").count() == 1


def test_the_endpoint_reports_a_failed_step(client, settings, monkeypatch, db):
    settings.DAILY_JOB_TOKEN = TOKEN
    monkeypatch.setattr(daily, "STEPS", [("inbox", lambda: (_ for _ in ()).throw(daily.StepFailed("Gmail: down")))])
    response = client.post(reverse("daily_job"), HTTP_AUTHORIZATION=f"Bearer {TOKEN}")
    assert response.status_code == 500 and response.json()["errors"] == {"inbox": "Gmail: down"}
