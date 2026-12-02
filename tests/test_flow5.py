"""Issue 5.5: Flow 5 end to end. The daily job runs day by day on a moved clock, with the
real services, the fake Gmail and the vendor's side over HTTP.

Silent vendors are reminded on day 5 and auto-closed on day 14; a vendor who answers the
reminder is not. Approved vendors get renewal notices at 30 and 7 days; a renewed
document runs every check again; an ignored one turns into a fix on the expiry date,
and then Flow 3, the reminders and the auto-close take over. A day run twice sends
nothing twice.
"""

import re
from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from onboarding import access, intake, invites, pipeline, samples
from onboarding.models import AuditEvent, Decision, EmailLog, Renewal, Submission, Vendor

S = Vendor.Status
SITE = "https://onboarding.example"
PDF = b"%PDF-1.4 flow 5 "

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


def link(message, kind):
    match = re.search(re.escape(SITE) + rf"(/v/{kind}/[^\s\"<]+/)", message.text)
    assert match, message.text
    return match.group(1)


@pytest.fixture
def world(client, team_admin, site, clock, django_capture_on_commit_callbacks):
    """Day 0 is 09:00 today; ``on(n)`` moves to day n and runs the daily job, as the cron would."""
    start = timezone.localtime(clock.now()).replace(hour=9, minute=0, second=0, microsecond=0)
    clock.freeze(start)

    class World:
        def on(self, day, *args):
            clock.freeze(start + timedelta(days=day))
            with django_capture_on_commit_callbacks(execute=True):
                call_command("daily_job", *args, stdout=StringIO(), stderr=StringIO())

        def at(self, day, hours=2):
            """Move to day ``day`` (after the job) for something the vendor does."""
            clock.freeze(start + timedelta(days=day, hours=hours))

        def call(self, method, *args, **kwargs):
            with django_capture_on_commit_callbacks(execute=True):
                return getattr(client, method)(*args, **kwargs)

        def invite(self, email="ops@acme.example"):
            with django_capture_on_commit_callbacks(execute=True):
                vendor, _ = invites.invite(name="Acme Technologies", email=email, language="en", actor=team_admin)
            return vendor

        def submit(self, vendor, **values):
            token = access.issue(vendor, access.Purpose.FORM).token
            with django_capture_on_commit_callbacks(execute=True):
                pipeline.submit_form(vendor, {**samples.india_company(**values), "contact_email": vendor.invited_email},
                                     token=token)

        def send(self, vendor, *files):
            site.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}",
                         attachments={name: PDF + f"{clock.now().isoformat()} {name}".encode() for name in files})
            with django_capture_on_commit_callbacks(execute=True):
                intake.poll(throttle=False)
            vendor.refresh_from_db()

        def mail(self, vendor):
            return site.outbox(to=vendor.invited_email)

    return World()


def test_a_silent_invited_vendor_is_reminded_then_auto_closed(world, client, team_admin):
    vendor = world.invite()
    for day in range(1, 5):
        world.on(day)
    assert len(world.mail(vendor)) == 1  # the invite

    world.on(5)
    assert len(world.mail(vendor)) == 2 and "Reminder: your onboarding form is waiting" in world.mail(vendor)[-1].subject
    for day in range(6, 12):
        world.on(day)
    assert len(world.mail(vendor)) == 2  # one reminder per silence
    world.on(12)
    assert len(world.mail(vendor)) == 3 and "Last reminder: we'll close this onboarding on" in world.mail(vendor)[-1].subject
    world.on(13)
    assert len(world.mail(vendor)) == 3  # one final warning per silence
    world.on(14)

    vendor.refresh_from_db()
    assert vendor.status == S.AUTO_CLOSED
    assert world.mail(vendor)[-1].subject.endswith("Onboarding closed")
    decision = vendor.decisions.get()
    assert decision.status == Decision.Status.AUTO_CLOSED and decision.notes == "Silent for 14 days; auto-closed."
    assert AuditEvent.objects.filter(action="job.daily_ran").count() == 14
    assert world.call("get", link(world.mail(vendor)[-2], "form")).status_code == 410

    client.force_login(team_admin)
    tracker = client.get(reverse("tracker")).content.decode()
    assert "Silent for 14 days; auto-closed." in tracker and vendor.reference in tracker
    for day in range(15, 20):
        world.on(day)
    assert len(world.mail(vendor)) == 4


def test_a_vendor_who_answers_the_reminder_is_not_closed(world):
    vendor = world.invite()
    world.at(0)
    world.submit(vendor, phone="12345")  # not an international number
    world.send(vendor, *samples.INDIA_DOCUMENTS)
    assert vendor.status == S.ACTION_NEEDED

    world.on(5)  # the vendor last acted at 11:00 on day 0: not 5 days yet
    assert "to fix" in world.mail(vendor)[-1].subject and "Reminder" not in world.mail(vendor)[-1].subject
    world.on(6)
    reminder = world.mail(vendor)[-1]
    assert "a few things still to fix" in reminder.subject and "phone" in reminder.text.lower()
    world.at(6)
    response = world.call("post", link(reminder, "fix"), {"phone": "+91 98765 43210"})
    assert response.status_code == 302
    vendor.refresh_from_db()
    assert vendor.status == S.APPROVED
    assert vendor.submissions.order_by("-version").first().kind == Submission.Kind.CORRECTION

    for day in range(7, 25):
        world.on(day)
    vendor.refresh_from_db()
    assert vendor.status == S.APPROVED and not vendor.decisions.filter(status=Decision.Status.AUTO_CLOSED).exists()


def test_an_approved_vendor_renews_before_the_expiry_date(world, clock):
    vendor = world.invite()
    world.at(0)
    world.submit(vendor, insurance_expiry=clock.now().date() + timedelta(days=35))
    world.send(vendor, *samples.INDIA_DOCUMENTS, "INSURANCE_acme.pdf")
    assert vendor.status == S.APPROVED

    for day in range(1, 5):
        world.on(day)
    assert not Renewal.objects.exists()
    world.on(5)  # 30 days left
    notice = world.mail(vendor)[-1]
    assert "expires on" in notice.subject

    world.at(8)
    new_expiry = clock.now().date() + timedelta(days=365)
    world.call("post", link(notice, "renew"), {"expiry_INSURANCE": new_expiry.isoformat()})
    world.at(9)
    world.send(vendor, "INSURANCE_2027.pdf")

    renewal_run = vendor.submissions.order_by("-version").first()
    assert renewal_run.kind == Submission.Kind.RENEWAL and renewal_run.insurance_expiry == new_expiry
    assert vendor.status == S.APPROVED and world.mail(vendor)[-1].subject.endswith("Renewal accepted")
    sent = len(world.mail(vendor))
    for day in range(10, 45):
        world.on(day)
    assert len(world.mail(vendor)) == sent  # nothing more: the next expiry is a year away


def test_an_ignored_renewal_needs_action_then_closes(world, clock):
    vendor = world.invite()
    world.at(0)
    world.submit(vendor, insurance_expiry=clock.now().date() + timedelta(days=31))
    world.send(vendor, *samples.INDIA_DOCUMENTS, "INSURANCE_acme.pdf")
    assert vendor.status == S.APPROVED

    for day in range(1, 31):
        world.on(day)
    renewal = Renewal.objects.get()
    assert renewal.notices == 2
    assert EmailLog.objects.filter(vendor=vendor, kind=EmailLog.Kind.RENEWAL).count() == 2

    world.on(31)  # the expiry date
    vendor.refresh_from_db()
    renewal.refresh_from_db()
    assert vendor.status == S.ACTION_NEEDED and renewal.status == Renewal.Status.LAPSED
    pending = world.mail(vendor)[-1]
    assert "to fix" in pending.subject and "expired" in pending.text

    for day in range(32, 37):
        world.on(day)
    assert "Reminder" in world.mail(vendor)[-1].subject  # day 36: 5 days after the expiry run
    for day in range(37, 45):
        world.on(day)
    vendor.refresh_from_db()
    assert vendor.status == S.ACTION_NEEDED
    world.on(45)  # 14 days after the expiry run
    vendor.refresh_from_db()
    assert vendor.status == S.AUTO_CLOSED
    assert vendor.decisions.order_by("-created_at", "-pk").first().notes == "Silent for 14 days; auto-closed."


def test_running_the_same_day_twice_sends_nothing_twice(world, clock):
    silent = world.invite()
    renewing = world.invite(email="ops@renewing.example")
    world.at(0)
    world.submit(renewing, insurance_expiry=clock.now().date() + timedelta(days=12),
                 **samples.india_ids(2))
    world.send(renewing, *samples.INDIA_DOCUMENTS, "INSURANCE_acme.pdf")
    assert renewing.status == S.APPROVED

    day = (timezone.localtime(clock.now()) + timedelta(days=5)).date().isoformat()
    world.on(0, "--at", day)
    first = len(world.mail(silent)), len(world.mail(renewing))
    world.on(0, "--at", day)
    world.on(0, "--at", f"{day}T17:00")
    assert (len(world.mail(silent)), len(world.mail(renewing))) == first
    assert "Reminder" in world.mail(silent)[-1].subject and "expires on" in world.mail(renewing)[-1].subject
    assert AuditEvent.objects.filter(action="job.daily_ran").count() == 3
