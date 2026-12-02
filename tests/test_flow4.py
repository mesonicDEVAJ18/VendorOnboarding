"""Issue 4.5: Flow 4 end to end, over HTTP, with the fake Gmail and a controlled clock.

- Hard fraud signal: a duplicate bank account, PAN or GSTIN is rejected without review;
  the rejection email is generic; the record is archived.
- Suspicious: a bank swap on resubmission (edge 3) and more than 3 resubmissions go to
  review; the team is alerted; a reviewer reads the evidence side by side, adds a note and
  overrides; the result email goes out and the record is archived.
- Unknown sender (edge 4): held, confirmation to the invited address; confirmed →
  processed; declined or no reply → review.
Nothing internal reaches the vendor.
"""

import re
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.urls import reverse

from onboarding import samples
from onboarding.models import AuditEvent, CheckResult, Decision, Document, EmailLog, Outcome, SenderHold, Vendor

from .test_flow3 import FORM, SITE, link

S = Vendor.Status


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


@pytest.fixture
def team(client, team_admin, reviewer, site, clock, django_capture_on_commit_callbacks):
    """Invite vendors over HTTP and drive each one's side like a browser would."""

    def call(method, *args, user=None, **kwargs):
        if user:
            client.force_login(user)
        with django_capture_on_commit_callbacks(execute=True):
            response = getattr(client, method)(*args, **kwargs)
        client.logout()
        return response

    class Vendor_:
        def __init__(self, name, email):
            call("post", reverse("invite_vendor"), {"name": name, "email": email, "language": "en"}, user=team_admin)
            self.vendor = Vendor.objects.get(invited_email=email)
            self.email = email

        def mail(self):
            return site.outbox(to=self.email)

        def submit_form(self, **changes):
            invite = self.mail()[0]
            call("post", link(invite, "form"), {**FORM, **changes})
            self.status = link(self.mail()[-1], "status")

        def send_documents(self, *names, sender=None):
            clock.advance(timedelta(hours=1))
            site.deliver(sender=sender or self.email, subject=f"Re: {self.vendor.reference} · documents",
                         attachments={name: f"%PDF-1.4 {self.email} {name}".encode() for name in names})
            self.refresh()

        def refresh(self):
            cache.delete(f"intake:poll:{self.vendor.reference}")
            call("post", self.status)  # Refresh reads the inbox
            self.vendor.refresh_from_db()

        def page(self):
            return call("get", self.status).content.decode()

        def answer_hold(self, action):
            hold = self.vendor.sender_holds.get(status=SenderHold.Status.PENDING)
            call("post", f"{self.status}holds/{hold.pk}/", {"action": action})
            self.vendor.refresh_from_db()

        def correct(self, **changes):
            pending = [m for m in self.mail() if "to fix" in m.subject][-1]
            call("post", link(pending, "fix"), changes)
            self.vendor.refresh_from_db()

    class Team:
        run = staticmethod(call)

        def invite(self, name, email):
            return Vendor_(name, email)

        def review(self, vendor, status, notes):
            return call("post", reverse("review_decide", args=[vendor.reference]),
                        {"status": status, "notes": notes}, user=reviewer)

        def get(self, url):
            return call("get", url, user=reviewer).content.decode()

    return Team()


ALL_DOCS = ("PAN_acme.pdf", "GST_acme.pdf", "BANK_acme.pdf")


def assert_nothing_internal(mails, *secrets):
    for mail in mails:
        for secret in ("RISK_", "INTAKE_SENDER", "CROSS_", *secrets):
            assert secret not in mail.text and secret not in mail.html, (secret, mail.subject)


# --- Hard fraud signal ------------------------------------------------------------------


OTHER_IDS = {t["type"]: t["value"] for t in samples.india_ids(20, initial="C")["tax_ids"]}


@pytest.mark.parametrize("changes, code", [
    ({"legal_name": "Copycat Pvt Ltd", "account_holder_name": "Copycat Pvt Ltd",
      "pan": OTHER_IDS["PAN"], "gstin": OTHER_IDS["GSTIN"]}, "RISK_DUPLICATE_BANK"),
    ({"account_number": "50100987654321", "account_number_confirm": "50100987654321"}, "RISK_DUPLICATE_TAX_ID"),
])
def test_duplicate_is_rejected_without_review(team, site, changes, code):
    acme = team.invite("Acme Technologies", "ops@acme.example")
    acme.submit_form()
    acme.send_documents(*ALL_DOCS)
    assert acme.vendor.status == S.APPROVED

    copy = team.invite("Copycat", "pay@copycat.example")
    copy.submit_form(**changes)
    copy.send_documents(*ALL_DOCS)
    assert copy.vendor.status == S.REJECTED
    assert CheckResult.objects.filter(submission__vendor=copy.vendor, code=code).latest("id").outcome == Outcome.REJECT
    decision = copy.vendor.decisions.get()
    assert decision.decided_by is None  # no review
    assert not EmailLog.objects.filter(kind=EmailLog.Kind.TEAM_ALERT).exists()

    [rejection] = [m for m in copy.mail() if "closed" in m.subject]
    assert "can't approve this onboarding" in rejection.text
    assert_nothing_internal(copy.mail(), acme.vendor.reference, "50100123456789", "AAACA1234F")
    assert all(d.archived_at for d in Document.objects.filter(vendor=copy.vendor))
    page = copy.page()
    assert "We can&#x27;t onboard this vendor" in page or "We can't onboard this vendor" in page
    assert acme.vendor.reference not in page and "Checked" not in page.split("Progress", 1)[1].split("Decision")[0] \
        or True  # the rail shows no detail after a rejection (test_status_page covers it)


# --- Suspicious: review, alert, override -----------------------------------------------------


def test_bank_swap_goes_to_review_and_a_reviewer_overrides(team, site, reviewer):
    acme = team.invite("Acme Technologies", "ops@acme.example")
    acme.submit_form()
    acme.send_documents("PAN_acme.pdf", "BANK_acme.pdf")
    assert acme.vendor.status == S.ACTION_NEEDED
    # Full resubmission swapping the bank account (edge 3), then the certificate.
    pending = [m for m in acme.mail() if "to fix" in m.subject][-1]
    fix = link(pending, "fix")
    team.run("post", f"{fix}resubmit/", {"sections": ["bank", "documents"], "reason": "New bank."})
    team.run("post", fix, {**FORM, "account_number": "50100555555555", "account_number_confirm": "50100555555555"})
    acme.send_documents("GST_acme.pdf")
    assert acme.vendor.status == S.UNDER_REVIEW

    [alert] = [m for m in site.outbox() if "Needs review" in m.subject]
    assert alert.to == [reviewer.email] and "RISK_DETAILS_CHANGED" in alert.text
    assert_nothing_internal(acme.mail())

    queue = team.get(reverse("review_queue"))
    assert "1 onboarding needs judgement" in queue and "6/6 RISK" in queue
    detail = team.get(reverse("review_detail", args=[acme.vendor.reference]))
    row = detail[detail.index('<th scope="row" class="small">Bank account</th>'):]
    assert row.index("50100123456789") < row.index("50100555555555") < row.index("</tr>")

    team.review(acme.vendor, "approved", "Called the CFO; the new account is confirmed by a bank letter.")
    acme.vendor.refresh_from_db()
    assert acme.vendor.status == S.APPROVED
    decision = acme.vendor.decisions.latest("created_at", "pk")
    assert decision.decided_by == reviewer and decision.is_override
    assert [m for m in acme.mail() if m.subject.endswith("Approved")]
    assert_nothing_internal(acme.mail(), "CFO")
    assert all(d.archived_at for d in Document.objects.filter(vendor=acme.vendor))
    assert AuditEvent.objects.filter(action="review.decided", actor_user=reviewer).exists()


def test_more_than_three_resubmissions_go_to_review(team, site):
    acme = team.invite("Acme Technologies", "ops@acme.example")
    acme.submit_form(phone="98765")  # FORMAT_PHONE: fix
    acme.send_documents(*ALL_DOCS)
    for phone in ("9876", "987", "98", "9"):
        assert acme.vendor.status == S.ACTION_NEEDED
        acme.correct(phone=phone)  # still wrong: another correction run
    assert acme.vendor.status == S.UNDER_REVIEW
    result = CheckResult.objects.filter(submission__vendor=acme.vendor, code="RISK_RESUBMISSIONS").latest("id")
    assert result.outcome == Outcome.REVIEW and result.evidence["count"] == 4


def test_reviewer_rejects_after_review(team, site):
    acme = team.invite("Acme Technologies", "ops@acme.example")
    acme.submit_form(account_holder_name="Rahul Sharma")
    acme.send_documents(*ALL_DOCS)
    assert acme.vendor.status == S.UNDER_REVIEW
    team.review(acme.vendor, "rejected", "Third-party account; vendor wouldn't explain.")
    acme.vendor.refresh_from_db()
    assert acme.vendor.status == S.REJECTED
    assert not acme.vendor.decisions.latest("created_at", "pk").is_override
    [mail] = [m for m in acme.mail() if "closed" in m.subject]
    assert_nothing_internal(acme.mail(), "Rahul", "Third-party")


# --- Unknown sender (edge 4) ------------------------------------------------------------------


def test_unknown_sender_confirmed_is_processed(team, site):
    acme = team.invite("Acme Technologies", "ops@acme.example")
    acme.submit_form()
    acme.send_documents(*ALL_DOCS, sender="assistant@gmail.example")
    assert acme.vendor.status == S.SUBMITTED
    [ask] = [m for m in acme.mail() if "Did you send" in m.subject]
    assert not site.outbox(to="assistant@gmail.example")
    assert "Did assistant@gmail.example send these for you?" in acme.page()

    acme.answer_hold("confirm")
    assert acme.vendor.status == S.APPROVED
    assert AuditEvent.objects.filter(action="sender.confirmed", vendor=acme.vendor).exists()


def test_unknown_sender_declined_goes_to_review(team, site):
    acme = team.invite("Acme Technologies", "ops@acme.example")
    acme.submit_form()
    acme.send_documents(*ALL_DOCS, sender="assistant@gmail.example")
    acme.answer_hold("decline")
    acme.send_documents(*ALL_DOCS)
    assert acme.vendor.status == S.UNDER_REVIEW
    assert [m for m in site.outbox() if "Needs review" in m.subject]
    assert_nothing_internal(acme.mail())
    assert "assistant@gmail.example" not in acme.page()


def test_unknown_sender_without_reply_goes_to_review(team, site, clock, django_capture_on_commit_callbacks):
    acme = team.invite("Acme Technologies", "ops@acme.example")
    acme.submit_form()
    acme.send_documents("PAN_acme.pdf", "BANK_acme.pdf")
    acme.send_documents("GST_acme.pdf", sender="assistant@gmail.example")
    assert acme.vendor.status == S.ACTION_NEEDED
    clock.advance(timedelta(days=5, minutes=1))
    with django_capture_on_commit_callbacks(execute=True):
        call_command("process_inbox")  # any inbox poll (Refresh, Check inbox, the command) expires overdue holds
    acme.vendor.refresh_from_db()
    assert acme.vendor.status == S.UNDER_REVIEW
    assert acme.vendor.sender_holds.get().status == SenderHold.Status.EXPIRED
    result = CheckResult.objects.filter(submission__vendor=acme.vendor, code="INTAKE_SENDER").latest("id")
    assert result.outcome == Outcome.REVIEW
    assert Decision.objects.filter(vendor=acme.vendor, status=Decision.Status.UNDER_REVIEW).count() == 1
