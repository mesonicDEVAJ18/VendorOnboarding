"""Issue 4.6: analytics metrics (pipeline, speed, problems, telemetry; design.pdf §10)."""

from datetime import timedelta

import pytest
from django.urls import reverse

from onboarding import analytics, intake, samples
from onboarding.audit import record
from onboarding.gmail import get_gmail_service
from onboarding.models import Decision, Document, EmailLog, Stage

D = Decision.Status


@pytest.fixture
def loaded(fixture_vendors_by_key):
    """{fixture key: Vendor}, loaded once for the module (conftest.fixture_vendor_rows)."""
    return fixture_vendors_by_key


# --- Pipeline ---------------------------------------------------------------------------


def test_pipeline_counts_every_status_and_the_rates(loaded):
    p = analytics.pipeline()
    assert p.total == 11 and sum(bar.value for bar in p.by_status) == 11
    by = {bar.code: bar.value for bar in p.by_status}
    assert by["approved"] == 4 and by["under_review"] == 4 and by["rejected"] == 1
    assert max(bar.width for bar in p.by_status) == 100
    assert p.finished == 5 and p.approval_rate == 80  # 4 approved of 5 finished
    # 9 vendors have a decision; the 4 clean ones were approved on their first run.
    assert p.decided == 9 and p.first_time_right == 4 and p.first_time_right_rate == 44


def test_empty_database_has_no_rates(db):
    p = analytics.pipeline()
    assert p.total == 0 and p.approval_rate is None and p.first_time_right_rate is None
    s = analytics.speed()
    assert s.to_decision.value == "—" and s.vendor_response.count == 0 and s.reviewer_response.count == 0


# --- Speed ------------------------------------------------------------------------------


def test_vendor_response_runs_from_each_request_to_the_next_vendor_action(clock, vendor):
    clock.advance(timedelta(hours=1))
    record("submission.created", actor="vendor", target=vendor)  # the invite answered in 1 h
    clock.advance(timedelta(days=1))
    Decision.objects.create(vendor=vendor, status=D.ACTION_NEEDED)
    clock.advance(timedelta(days=2))
    record("correction.staged", actor="vendor", target=vendor)  # the fix list answered in 2 days
    clock.advance(timedelta(days=1))
    Decision.objects.create(vendor=vendor, status=D.ACTION_NEEDED)  # not answered yet: not counted

    assert sorted(analytics.vendor_responses()) == [timedelta(hours=1), timedelta(days=2)]
    assert analytics.speed().vendor_response.count == 2


def test_reviewer_response_runs_from_entering_review_to_the_decision(clock, vendor, reviewer):
    Decision.objects.create(vendor=vendor, status=D.UNDER_REVIEW)
    clock.advance(timedelta(hours=1))
    Decision.objects.create(vendor=vendor, status=D.UNDER_REVIEW)  # a later run, still under review
    clock.advance(timedelta(hours=2))
    Decision.objects.create(vendor=vendor, status=D.APPROVED, decided_by=reviewer, notes="Checked.")

    assert analytics.reviewer_responses() == [timedelta(hours=3)]
    median = analytics.speed().reviewer_response
    assert (median.value, median.unit, median.count) == ("3.0", "h", 1)


def test_speed_from_the_fixtures(loaded):
    s = analytics.speed()
    assert s.to_decision.count == 5 and s.to_decision.unit in {"min", "h", "days"}
    assert s.vendor_response.count >= 10  # every invite answered except invited_only
    assert s.reviewer_response.count == 0  # no reviewer has decided yet


# --- Problems ---------------------------------------------------------------------------


def test_problems_name_the_checks_and_the_fraud_signals(loaded):
    pr = analytics.problems()
    reasons = {r.code: r for r in pr.reasons}
    assert reasons["CROSS_PAN_GSTIN"].title and reasons["CROSS_PAN_GSTIN"].stage == "4/6 CROSS-FIELD"
    assert reasons["CROSS_PAN_GSTIN"].outcome == "review" and reasons["CROSS_PAN_GSTIN"].vendors == 1
    assert len(pr.reasons) <= analytics.TOP_REASONS

    fraud = {bar.label: bar.value for bar in pr.fraud}
    assert fraud["Duplicates"] == 1  # dup_bank
    assert fraud["Bank swaps"] == 1  # edge 3
    assert fraud["Unknown senders"] == 2  # edge 4, edge 4 declined
    assert pr.fraud_vendors == 4
    assert pr.holds["Declined"] == 1 and pr.holds["Waiting for the invited address"] == 1

    buckets = {bar.label: bar.value for bar in pr.resubmissions}
    assert buckets["1"] == 1  # edge 3's full resubmission
    assert pr.resubmitted_vendors == sum(buckets.values()) == 10


# --- Telemetry --------------------------------------------------------------------------


def test_telemetry_times_every_stage_and_counts_emails(loaded):
    t = analytics.telemetry()
    assert [st.label.split()[1] for st in t.stages] == [Stage(s).label.upper() for s in Stage.values]
    assert all(st.runs > 0 and st.median_ms != "—" for st in t.stages)
    assert t.sent > 0 and t.failed == 0 and t.gmail_errors == 0
    assert any(e.label == "Invite" and e.sent == 11 for e in t.emails)


def test_every_fixture_document_was_read_from_its_text_layer(loaded):
    d = analytics.telemetry().documents
    assert d.total > 0 and d.read == d.total == d.text_layer
    assert d.not_read == d.ocr == d.no_reading == 0 and d.reasons == []


def test_documents_not_read_are_counted_by_reason(vendor, fake_gmail):
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}", attachments={
        "PAN_a.pdf": b"", "GST_a.pdf": b"plain text, not a PDF", "BANK_a.pdf": b"",
        "MSME_a.pdf": samples.pdf_document(samples.document_lines("MSME", samples.india_company())),
    })
    intake.poll(throttle=False)
    Document.objects.create(vendor=vendor, doc_type="TRC", filename="TRC.pdf", gmail_message_id="m",
                            gmail_attachment_id="a")  # outside intake: never read

    d = analytics.documents_read()
    assert (d.total, d.read, d.text_layer, d.ocr, d.not_read, d.no_reading) == (5, 1, 1, 0, 3, 1)
    assert d.reasons == [("empty file", 2), ("not a PDF, JPEG or PNG", 1)]


def test_gmail_failures_are_counted_and_listed(db, fake_gmail):
    fake_gmail.fail.add("send")
    log = get_gmail_service().send(to="ops@acme.example", subject="Hello", text="Hi", kind=EmailLog.Kind.TEST)
    assert log.status == EmailLog.Status.FAILED

    t = analytics.telemetry()
    assert t.failed == 1 and t.gmail_errors == 1 and t.send_errors == 1 and t.inbox_errors == 0
    assert t.recent_errors == [log]


# --- Page -------------------------------------------------------------------------------


def test_page_shows_every_group(reviewer_client, loaded):
    html = reviewer_client.get(reverse("analytics")).content.decode()
    for text in ("Pipeline", "Speed", "Problems", "Telemetry", "Approval rate", "First-time-right",
                 "Fraud signals caught", "CROSS_PAN_GSTIN", "Gmail API errors", "No Gmail API errors.",
                 "Documents read", "PDF text layer"):
        assert text in html
    assert 'href="/analytics/" aria-current="page">Analytics</a>' in html


def test_page_on_an_empty_database(reviewer_client):
    html = reviewer_client.get(reverse("analytics")).content.decode()
    assert "No vendors yet." in html and "No check has failed yet." in html and "No email sent yet." in html
    assert "No document received yet." in html


def test_page_is_team_only(client, db):
    response = client.get(reverse("analytics"))
    assert response.status_code == 302 and response["Location"].startswith(reverse("login"))
