"""Issue 5.4: expiry renewals for approved vendors, with a moved clock and the fake Gmail.

Issue 7.3: files from an unknown sender are held during a renewal too.
"""

import re
from datetime import timedelta

import pytest
from django.utils import formats

from onboarding import access, daily, expected, holds, intake, invites, pipeline, renewals, review, samples
from onboarding.models import (AuditEvent, CheckResult, Decision, EmailLog, Outcome, Renewal, SenderHold, Submission,
                               Vendor)

S = Vendor.Status
SITE = "https://onboarding.example"
PDF = b"%PDF-1.4 renewal "
DOCUMENTS = (*samples.INDIA_DOCUMENTS, "INSURANCE_acme.pdf")

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


@pytest.fixture
def act(django_capture_on_commit_callbacks):
    """Call something with its after-commit handlers (emails, archive) run."""

    def call(func, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return func(*args, **kwargs)

    return call


@pytest.fixture
def mail(site, clock, act):
    def deliver(vendor, *files, sender=None):
        clock.advance(timedelta(minutes=1))
        site.deliver(sender=sender or vendor.invited_email, subject=f"Re: {vendor.reference}",
                     attachments={name: PDF + f"{clock.now().isoformat()} {name}".encode() for name in files})
        act(intake.poll, throttle=False)
        vendor.refresh_from_db()

    return deliver


@pytest.fixture
def approved(team_admin, clock, act, mail):
    """An approved Indian vendor whose insurance certificate expires in ``days`` days."""

    def make(days=40, email="ops@acme.example", insured=True, **ids):
        vendor, _ = act(invites.invite, name="Acme Technologies", email=email, language="en", actor=team_admin)
        token = access.issue(vendor, access.Purpose.FORM).token
        expiry = clock.now().date() + timedelta(days=days) if insured else None
        act(pipeline.submit_form, vendor, {**samples.india_company(insurance_expiry=expiry, **ids),
                                           "contact_email": vendor.invited_email}, token=token)
        mail(vendor, *(DOCUMENTS if insured else samples.INDIA_DOCUMENTS))
        assert vendor.status == S.APPROVED
        return vendor

    return make


def watch(act):
    return act(renewals.watch)


def notices(site, vendor):
    return [m for m in site.outbox(to=vendor.invited_email) if m.subject.startswith(f"{vendor.reference} · Your")]


def link(message, kind):
    match = re.search(re.escape(SITE) + rf"(/v/{kind}/[^\s\"<]+/)", message.text)
    return match.group(1) if match else None


# --- Notices -------------------------------------------------------------------------------


def test_notices_go_out_at_thirty_and_seven_days_once_each(approved, site, clock, act):
    vendor = approved(days=40)
    clock.advance(timedelta(days=9))  # 31 days left
    assert watch(act)["opened"] == 0 and not notices(site, vendor)

    clock.advance(timedelta(days=1))  # 30 days left
    assert watch(act) == {"opened": 1, "notices": 1, "failed": 0, "expired": 0}
    [first] = notices(site, vendor)
    expiry = vendor.submissions.get(version=1).insurance_expiry
    assert first.subject == f"{vendor.reference} · Your Insurance certificate expires on {formats.date_format(expiry)}"
    assert "in 30 days" in first.text and "INSURANCE_acme.pdf" in first.text
    assert link(first, "renew") and link(first, "status")
    renewal = Renewal.objects.get()
    assert renewal.doc_type == "INSURANCE" and renewal.expires_on == expiry and renewal.notices == 1
    assert EmailLog.objects.filter(kind=EmailLog.Kind.RENEWAL, vendor=vendor).count() == 1

    clock.advance(timedelta(hours=5))
    assert watch(act)["notices"] == 0  # same day again: nothing
    clock.advance(timedelta(days=22, hours=19))  # 7 days left
    assert watch(act)["notices"] == 1
    second = notices(site, vendor)[-1]
    assert "in 7 days" in second.text and link(second, "renew") != link(first, "renew")
    clock.advance(timedelta(days=1))
    assert watch(act)["notices"] == 0
    renewal.refresh_from_db()
    assert renewal.notices == 2 and renewal.status == Renewal.Status.OPEN
    assert AuditEvent.objects.filter(action="renewal.notified").count() == 2
    assert AuditEvent.objects.filter(action="renewal.opened").count() == 1


def test_a_renewal_first_seen_within_seven_days_gets_one_notice(approved, site, clock, act):
    vendor = approved(days=5)
    assert watch(act)["notices"] == 1
    clock.advance(timedelta(days=1))
    assert watch(act)["notices"] == 0
    assert len(notices(site, vendor)) == 1 and Renewal.objects.get().notices == 2


def test_a_failed_notice_is_sent_again_next_day(approved, site, clock, act):
    approved(days=30)
    site.fail.add("send")
    assert watch(act)["failed"] == 1 and Renewal.objects.get().notices == 0
    site.fail.clear()
    clock.advance(timedelta(days=1))
    assert watch(act)["notices"] == 1


def test_vendors_with_nothing_due_are_left_alone(approved, site, clock, act):
    approved(days=200)
    approved(email="two@acme2.example", insured=False, **samples.india_ids(2))
    sent = len(site.outbox())
    clock.advance(timedelta(days=30))
    assert watch(act) == {"opened": 0, "notices": 0, "failed": 0, "expired": 0}
    assert len(site.outbox()) == sent and not Renewal.objects.exists()


# --- The renewal page and the run ----------------------------------------------------------


def test_the_renewal_page_takes_a_new_date_once(approved, site, clock, act, client):
    vendor = approved(days=20)
    watch(act)
    renew = link(notices(site, vendor)[-1], "renew")
    page = client.get(renew)
    assert page.status_code == 200 and "New expiry date of your Insurance certificate" in page.content.decode()

    too_early = (clock.now().date() + timedelta(days=10)).isoformat()  # before the date on record
    page = client.post(renew, {"expiry_INSURANCE": too_early})
    assert "after the current expiry date" in page.content.decode()
    assert Renewal.objects.get().new_expiry is None

    new_date = clock.now().date() + timedelta(days=385)
    response = act(client.post, renew, {"expiry_INSURANCE": new_date.isoformat()})
    assert response.status_code == 302 and "/v/status/" in response.url
    renewal = Renewal.objects.get()
    assert renewal.new_expiry == new_date and renewal.date_entered_at == clock.now()
    event = AuditEvent.objects.get(action="renewal.date_entered")
    assert event.actor_type == "vendor" and event.after["new_expiry"] == new_date.isoformat()
    assert vendor.submissions.count() == 1  # the file isn't in yet
    assert [item.key for item in expected.outstanding(vendor)] == ["documents.INSURANCE"]
    assert client.get(renew).status_code == 410  # single use

    status = client.get(response.url).content.decode()
    assert "due for renewal" in status and "Your new Insurance certificate" in status


def test_the_new_date_and_file_run_every_check_and_renew(approved, site, clock, act, mail, client):
    vendor = approved(days=20)
    watch(act)
    new_date = clock.now().date() + timedelta(days=385)
    act(client.post, link(notices(site, vendor)[-1], "renew"), {"expiry_INSURANCE": new_date.isoformat()})
    clock.advance(timedelta(days=2))
    mail(vendor, "INSURANCE_2027.pdf")

    run = vendor.submissions.order_by("-version").first()
    assert run.version == 2 and run.kind == Submission.Kind.RENEWAL
    assert run.insurance_expiry == new_date
    assert run.changed_fields == ["insurance_expiry", "documents.INSURANCE"]
    assert run.run.trigger == "documents" and run.run.source["emails"]  # the file came last (#95)
    assert run.check_results.count() == CheckResult.objects.filter(submission__version=1, submission__vendor=vendor).count()
    assert run.check_results.get(code="DOC_EXPIRY").outcome == Outcome.PASS
    assert vendor.status == S.APPROVED and run.decisions.get().status == Decision.Status.APPROVED
    accepted = site.outbox(to=vendor.invited_email)[-1]
    assert accepted.subject == f"{vendor.reference} · Renewal accepted"
    renewal = Renewal.objects.get()
    assert renewal.status == Renewal.Status.DONE and renewal.submission == run
    new_file = vendor.documents.get(filename="INSURANCE_2027.pdf")
    assert new_file.submission == run and new_file.archived_at is not None

    clock.advance(timedelta(days=30))
    assert watch(act)["opened"] == 0  # the new date is a year away


def test_the_file_first_then_the_date_also_renews(approved, site, clock, act, mail, client):
    vendor = approved(days=20)
    watch(act)
    mail(vendor, "INSURANCE_2027.pdf")
    assert vendor.submissions.count() == 1  # waiting for the date
    assert AuditEvent.objects.filter(action="pipeline.waiting", after__waiting=["renewal.INSURANCE"]).exists()
    act(client.post, link(notices(site, vendor)[-1], "renew"),
        {"expiry_INSURANCE": (clock.now().date() + timedelta(days=400)).isoformat()})
    vendor.refresh_from_db()
    assert vendor.submissions.order_by("-version").first().kind == Submission.Kind.RENEWAL
    assert vendor.status == S.APPROVED and Renewal.objects.get().status == Renewal.Status.DONE


def test_a_file_before_any_renewal_changes_nothing(approved, site, clock, act, mail):
    vendor = approved(days=200)
    mail(vendor, "INSURANCE_early.pdf")
    assert vendor.submissions.count() == 1 and vendor.status == S.APPROVED
    assert AuditEvent.objects.filter(action="document.after_final").exists()


# --- Expiry without a renewal --------------------------------------------------------------


def test_an_expired_document_with_no_renewal_needs_action(approved, site, clock, act):
    vendor = approved(days=30)
    watch(act)
    clock.advance(timedelta(days=23))
    watch(act)  # notice 2
    clock.advance(timedelta(days=7))  # the expiry date
    assert watch(act)["expired"] == 1

    vendor.refresh_from_db()
    assert vendor.status == S.ACTION_NEEDED
    run = vendor.submissions.order_by("-version").first()
    assert run.kind == Submission.Kind.RENEWAL and run.changed_fields == []
    assert (run.run.trigger, run.run.actor, run.run.source) == ("expiry", "system", {})
    expiry = run.check_results.get(code="DOC_EXPIRY")
    assert expiry.outcome == Outcome.FIX and "documents.INSURANCE" in expiry.fields
    assert Renewal.objects.get().status == Renewal.Status.LAPSED
    pending = site.outbox(to=vendor.invited_email)[-1]
    assert "to fix" in pending.subject and "/v/fix/" in pending.text and "expired" in pending.text
    assert AuditEvent.objects.filter(action="renewal.lapsed").count() == 1

    clock.advance(timedelta(days=1))
    assert watch(act) == {"opened": 0, "notices": 0, "failed": 0, "expired": 0}


def test_the_daily_job_runs_the_renewal_step(approved, site, clock, django_capture_on_commit_callbacks):
    approved(days=30)
    with django_capture_on_commit_callbacks(execute=True):
        result = daily.run()
    assert result.steps["renewals"]["notices"] == 1 and not result.errors


def test_a_spent_renewal_link_asks_for_a_new_one_only_while_renewing(approved, site, clock, act, client):
    from onboarding.views import new_link_purpose

    vendor = approved(days=20)
    watch(act)
    token = access.find(link(notices(site, vendor)[-1], "renew").split("/")[3])
    assert new_link_purpose(token) == access.Purpose.RENEWAL
    clock.advance(timedelta(days=20))
    watch(act)  # expired: action needed
    token.refresh_from_db()
    assert new_link_purpose(token) == access.Purpose.STATUS


# --- Unknown senders during a renewal (issue 7.3) ------------------------------------------

STRANGER = "helper@agency.example"


def held_renewal(approved, site, clock, act, mail, **kwargs):
    """An approved vendor with a renewal open and the new file held from an unknown sender."""
    vendor = approved(**{"days": 20, **kwargs})
    watch(act)
    mail(vendor, "INSURANCE_2027.pdf", sender=STRANGER)
    return vendor, SenderHold.objects.get(vendor=vendor)


def test_a_file_from_an_unknown_sender_during_a_renewal_is_held(approved, site, clock, act, mail, client):
    vendor, hold = held_renewal(approved, site, clock, act, mail)
    assert hold.status == SenderHold.Status.PENDING and hold.sender == STRANGER
    assert vendor.documents.get(filename="INSURANCE_2027.pdf").held
    assert vendor.status == S.APPROVED and vendor.submissions.count() == 1
    [confirm] = [m for m in site.outbox(to=vendor.invited_email) if STRANGER in m.text]
    assert EmailLog.objects.filter(vendor=vendor, kind=EmailLog.Kind.SENDER_CONFIRM).count() == 1
    assert not site.outbox(to=STRANGER)
    # The held file doesn't count as the renewal's file, and the status page asks about it.
    assert "documents.INSURANCE" in {item.key for item in expected.outstanding(vendor)}
    page = client.get(link(confirm, "status")).content.decode()
    assert STRANGER in page and f"holds/{hold.pk}/" in page


def test_a_confirmed_sender_completes_the_renewal(approved, site, clock, act, mail, client):
    vendor, hold = held_renewal(approved, site, clock, act, mail)
    new_date = clock.now().date() + timedelta(days=380)
    act(client.post, link(notices(site, vendor)[-1], "renew"), {"expiry_INSURANCE": new_date.isoformat()})
    assert vendor.submissions.count() == 1  # the file is still held
    act(holds.confirm, vendor, hold.pk)

    vendor.refresh_from_db()
    run = vendor.submissions.order_by("-version").first()
    assert run.kind == Submission.Kind.RENEWAL and run.insurance_expiry == new_date
    assert run.check_results.get(code="INTAKE_SENDER").outcome == Outcome.PASS
    assert vendor.status == S.APPROVED and Renewal.objects.get().status == Renewal.Status.DONE
    assert vendor.documents.get(filename="INSURANCE_2027.pdf").submission == run


@pytest.mark.parametrize("answer", ["declined", "expired"])
def test_a_declined_or_unanswered_sender_sends_the_renewal_run_to_review(
        answer, approved, site, clock, act, mail, reviewer):
    vendor, hold = held_renewal(approved, site, clock, act, mail)
    if answer == "declined":
        act(holds.decline, vendor, hold.pk)
    else:
        clock.advance(timedelta(days=5))
        act(holds.expire_overdue)

    vendor.refresh_from_db()
    assert vendor.status == S.UNDER_REVIEW
    run = vendor.submissions.order_by("-version").first()
    assert run.kind == Submission.Kind.RENEWAL and run.version == 2
    assert run.check_results.get(code="INTAKE_SENDER").outcome == Outcome.REVIEW
    assert EmailLog.objects.filter(kind=EmailLog.Kind.TEAM_ALERT, vendor=vendor).exists()
    # Neither the date nor a usable file came in: the renewal stays open with the date on record.
    renewal = Renewal.objects.get()
    assert renewal.status == Renewal.Status.OPEN and renewal.submission is None
    assert run.insurance_expiry == vendor.submissions.get(version=1).insurance_expiry
    assert vendor.documents.get(filename="INSURANCE_2027.pdf").held

    # The reviewer approves; the daily job carries on with the open renewal.
    clock.advance(timedelta(hours=1))
    act(review.decide, vendor, status=Decision.Status.APPROVED, notes="Agency is known to us.", actor=reviewer)
    vendor.refresh_from_db()
    assert vendor.status == S.APPROVED and expected.renewing(vendor)
    clock.advance(timedelta(days=13 if answer == "declined" else 8))  # 7 days to go
    assert watch(act)["notices"] == 1
    clock.advance(timedelta(days=7))
    assert watch(act)["expired"] == 1
    vendor.refresh_from_db()
    assert vendor.status == S.ACTION_NEEDED


def test_a_lapse_with_a_hold_still_pending_keeps_the_files_held(approved, site, clock, act, mail):
    vendor, hold = held_renewal(approved, site, clock, act, mail, days=3)
    clock.advance(timedelta(days=3))  # the expiry date, three days into the hold
    assert watch(act)["expired"] == 1

    vendor.refresh_from_db()
    assert vendor.status == S.ACTION_NEEDED
    run = vendor.submissions.order_by("-version").first()
    assert run.kind == Submission.Kind.RENEWAL and run.changed_fields == []
    assert run.check_results.get(code="DOC_EXPIRY").outcome == Outcome.FIX
    assert run.check_results.get(code="INTAKE_SENDER").outcome == Outcome.PASS  # waiting, not flagged
    hold.refresh_from_db()
    assert hold.status == SenderHold.Status.PENDING
    assert vendor.documents.get(filename="INSURANCE_2027.pdf").held
    assert Renewal.objects.get().status == Renewal.Status.LAPSED

    # Confirmed later, the file is released like any other.
    act(holds.confirm, vendor, hold.pk)
    assert not vendor.documents.get(filename="INSURANCE_2027.pdf").held


def test_a_sender_declined_during_onboarding_does_not_follow_the_vendor_into_renewals(
        team_admin, reviewer, site, clock, act, mail, client):
    vendor, _ = act(invites.invite, name="Acme Technologies", email="ops@acme.example", language="en", actor=team_admin)
    token = access.issue(vendor, access.Purpose.FORM).token
    expiry = clock.now().date() + timedelta(days=60)
    act(pipeline.submit_form, vendor, {**samples.india_company(insurance_expiry=expiry),
                                       "contact_email": vendor.invited_email}, token=token)
    mail(vendor, "PAN_acme.pdf", sender=STRANGER)
    act(holds.decline, vendor, SenderHold.objects.get().pk)
    mail(vendor, *DOCUMENTS)
    assert vendor.status == S.UNDER_REVIEW
    clock.advance(timedelta(hours=1))
    act(review.decide, vendor, status=Decision.Status.APPROVED, notes="Spoke to Acme.", actor=reviewer)
    vendor.refresh_from_db()
    assert vendor.status == S.APPROVED

    clock.advance(timedelta(days=40))  # 20 days to go
    watch(act)
    act(client.post, link(notices(site, vendor)[-1], "renew"),
        {"expiry_INSURANCE": (clock.now().date() + timedelta(days=380)).isoformat()})
    mail(vendor, "INSURANCE_2027.pdf")
    run = vendor.submissions.order_by("-version").first()
    assert run.kind == Submission.Kind.RENEWAL
    assert run.check_results.get(code="INTAKE_SENDER").outcome == Outcome.PASS
    assert vendor.status == S.APPROVED


def test_an_approved_vendor_with_no_renewal_open_holds_nothing(approved, site, clock, act, mail):
    vendor = approved(days=200)
    mail(vendor, "INSURANCE_early.pdf", sender=STRANGER)
    assert not SenderHold.objects.exists()
    assert not EmailLog.objects.filter(kind=EmailLog.Kind.SENDER_CONFIRM).exists()
    assert vendor.documents.get(filename="INSURANCE_early.pdf").held
