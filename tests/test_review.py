"""Issue 4.3: review alert, review queue, evidence side by side, notes and override, result email."""

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from onboarding import intake, pipeline, review, samples
from onboarding.models import AuditEvent, Decision, Document, EmailLog, Submission, Vendor

PDF = b"%PDF-1.4 review test "
S = Vendor.Status


@pytest.fixture
def onboard(fake_gmail, django_capture_on_commit_callbacks):
    """Take a vendor through the form and the documents email, with on-commit handlers run."""

    def go(vendor, values, documents=samples.INDIA_DOCUMENTS):
        with django_capture_on_commit_callbacks(execute=True):
            pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, actor="vendor",
                                 values={**values, "contact_email": vendor.invited_email})
        send_documents(vendor, documents)
        return vendor

    def send_documents(vendor, documents):
        fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference} documents",
                           attachments={name: PDF + f"{vendor.invited_email} {name}".encode() for name in documents})
        with django_capture_on_commit_callbacks(execute=True):
            intake.poll(throttle=False)
        vendor.refresh_from_db()

    go.send_documents = send_documents
    return go


@pytest.fixture
def flagged(vendor, onboard, reviewer, team_admin):
    """Edge 2b: the account is held by an individual, so the vendor is under review."""
    onboard(vendor, samples.india_company(account_holder_name="Rahul Sharma"))
    assert vendor.status == S.UNDER_REVIEW
    return vendor


def alerts(fake_gmail):
    return [m for m in fake_gmail.outbox() if "Needs review" in m.subject]


# --- Alert ------------------------------------------------------------------------------


def test_entering_review_alerts_the_reviewers_only(flagged, fake_gmail, reviewer, team_admin, settings):
    [mail] = alerts(fake_gmail)
    assert mail.to == [reviewer.email]
    assert mail.subject == f"{flagged.reference} · Needs review: {flagged.name}"
    assert "CROSS_HOLDER_NAME" in mail.text and "Rahul Sharma" in mail.text
    assert settings.SITE_URL + reverse("review_detail", args=[flagged.reference]) in mail.text
    assert EmailLog.objects.get(kind=EmailLog.Kind.TEAM_ALERT).status == EmailLog.Status.SENT
    # Never to the vendor.
    assert not [m for m in fake_gmail.outbox(to=flagged.invited_email) if "Needs review" in m.subject]


def test_a_rerun_while_under_review_does_not_alert_again(flagged, fake_gmail, onboard):
    onboard.send_documents(flagged, ["MSME_extra.pdf"])
    assert flagged.submissions.count() == 2 and flagged.status == S.UNDER_REVIEW
    assert len(alerts(fake_gmail)) == 1


def test_without_an_active_reviewer_the_admins_get_the_alert(vendor, onboard, fake_gmail, team_admin):
    get_user_model().objects.create_user(email="gone@example.com", role="reviewer", is_active=False)
    onboard(vendor, samples.india_company(account_holder_name="Rahul Sharma"))
    [mail] = alerts(fake_gmail)
    assert mail.to == [team_admin.email]
    assert AuditEvent.objects.get(action="review.alert_fallback").after == {
        "reason": "no active reviewer", "sent_to": [team_admin.email]}


def test_with_no_active_team_the_alert_is_skipped_and_audited(vendor, onboard, fake_gmail):
    onboard(vendor, samples.india_company(account_holder_name="Rahul Sharma"))
    assert alerts(fake_gmail) == []
    assert AuditEvent.objects.filter(action="review.alert_skipped", vendor=vendor).exists()


# --- Queue and page ---------------------------------------------------------------------


def test_queue_lists_only_vendors_under_review(flagged, onboard, reviewer_client):
    clean = onboard(Vendor.objects.create(name="Clean Co", invited_email="clean@example.com"),
                    samples.india_company(**samples.india_ids(40)))
    assert clean.status == S.APPROVED
    response = reviewer_client.get(reverse("review_queue"))
    assert response.status_code == 200
    body = response.content.decode()
    assert "1 onboarding needs judgement" in body
    assert flagged.reference in body and "Clean Co" not in body
    assert "4/6 CROSS-FIELD" in body and "Rahul Sharma" in body
    [item] = review.queue()
    assert item.vendor == flagged and [f.code for f in item.flags] == ["CROSS_HOLDER_NAME"]


def test_review_pages_need_a_team_login(flagged, client):
    for url in (reverse("review_queue"), reverse("review_detail", args=[flagged.reference])):
        response = client.get(url)
        assert response.status_code == 302 and response.url.startswith("/login/")
    response = client.post(reverse("review_decide", args=[flagged.reference]), {"status": "approved", "notes": "x"})
    assert response.status_code == 302 and flagged.decisions.count() == 1


def test_nav_links_the_review_queue(reviewer_client):
    assert f'href="{reverse("review_queue")}"' in reviewer_client.get(reverse("tracker")).content.decode()


def test_edge_1_shows_both_pans_side_by_side(vendor, onboard, reviewer_client):
    values = samples.india_company(tax_ids=[{"type": "PAN", "value": samples.OTHER_PAN},
                                            {"type": "GSTIN", "value": samples.ACME_GSTIN}])
    onboard(vendor, values)
    assert vendor.status == S.UNDER_REVIEW
    body = reviewer_client.get(reverse("review_detail", args=[vendor.reference])).content.decode()
    assert "Inside the GSTIN" in body and "Declared" in body
    row = body[body.index('<th scope="row" class="small">PAN</th>'):]
    assert row.index(samples.OTHER_PAN) < row.index(samples.ACME_PAN) < row.index("</tr>")


def test_edge_3_bank_swap_shows_old_and_new_side_by_side(vendor, onboard, reviewer_client):
    onboard(vendor, samples.india_company(), documents=("PAN_a.pdf", "BANK_a.pdf"))
    assert vendor.status == S.ACTION_NEEDED  # the GST certificate is missing
    latest = pipeline.latest_submission(vendor)
    values = {name: getattr(latest, name) for name in pipeline.SUBMISSION_FIELDS}
    values.update(account_number="50100999999999", account_number_confirm="50100999999999")
    submission = pipeline.new_version(vendor, kind=Submission.Kind.FULL_RESUBMISSION, values=values, actor="vendor")
    from onboarding.rules import engine

    engine.run(submission, trigger="test")
    vendor.refresh_from_db()
    assert vendor.status == S.UNDER_REVIEW
    body = reviewer_client.get(reverse("review_detail", args=[vendor.reference])).content.decode()
    assert "Earlier runs" in body and "This run" in body
    row = body[body.index('<th scope="row" class="small">Bank account</th>'):]
    assert row.index("50100123456789") < row.index("50100999999999") < row.index("</tr>")
    assert "Changed since run 1" in body


# --- Decide -----------------------------------------------------------------------------


def test_reviewer_approves_with_a_note_as_an_override(flagged, reviewer, reviewer_client, fake_gmail,
                                                      django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        response = reviewer_client.post(reverse("review_decide", args=[flagged.reference]), {
            "status": "approved", "notes": "  Rahul Sharma is the sole director; board letter on file.  "})
    assert response.status_code == 302 and response.url == reverse("review_queue")
    flagged.refresh_from_db()
    assert flagged.status == S.APPROVED
    decision = flagged.decisions.order_by("-created_at", "-pk").first()
    assert decision.status == Decision.Status.APPROVED and decision.decided_by == reviewer
    assert decision.is_override and decision.notes == "Rahul Sharma is the sole director; board letter on file."
    assert decision.submission == pipeline.latest_submission(flagged)

    event = AuditEvent.objects.get(action="review.decided")
    assert event.actor_user == reviewer and event.before == {"status": "under_review"}
    assert event.after["status"] == "approved" and event.after["override"] is True
    assert event.after["flags"] == ["CROSS_HOLDER_NAME"]
    assert AuditEvent.objects.filter(action="vendor.status_changed", actor_user=reviewer, vendor=flagged).exists()

    [mail] = [m for m in fake_gmail.outbox(to=flagged.invited_email) if "Approved" in m.subject]
    assert "board letter" not in mail.text  # the note is internal
    assert all(d.archived_at for d in Document.objects.filter(vendor=flagged))
    # The tracker gives the reviewer's note as the reason.
    body = reviewer_client.get(reverse("tracker")).content.decode()
    assert "board letter on file" in body


def test_reviewer_rejects_with_the_generic_email(flagged, reviewer_client, fake_gmail,
                                                 django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        reviewer_client.post(reverse("review_decide", args=[flagged.reference]), {
            "status": "rejected", "notes": "Account holder unrelated to the company."})
    flagged.refresh_from_db()
    assert flagged.status == S.REJECTED
    decision = flagged.decisions.order_by("-created_at", "-pk").first()
    assert not decision.is_override
    [mail] = [m for m in fake_gmail.outbox(to=flagged.invited_email) if "closed" in m.subject]
    assert "unrelated" not in mail.text and "Rahul" not in mail.text
    assert all(d.archived_at for d in Document.objects.filter(vendor=flagged))


def test_a_decision_needs_a_note(flagged, reviewer_client):
    response = reviewer_client.post(reverse("review_decide", args=[flagged.reference]),
                                    {"status": "approved", "notes": "   "})
    assert response.status_code == 400
    assert "every reviewer decision is logged with one" in response.content.decode()
    flagged.refresh_from_db()
    assert flagged.status == S.UNDER_REVIEW and flagged.decisions.count() == 1


def test_only_approve_or_reject(flagged, reviewer):
    with pytest.raises(ValueError):
        review.decide(flagged, status=Decision.Status.ACTION_NEEDED, notes="n", actor=reviewer)
    with pytest.raises(review.NotesRequired):
        review.decide(flagged, status=Decision.Status.APPROVED, notes=" ", actor=reviewer)


def test_a_vendor_not_under_review_cannot_be_decided(vendor, onboard, reviewer, reviewer_client):
    onboard(vendor, samples.india_company())
    assert vendor.status == S.APPROVED
    with pytest.raises(review.ReviewClosed):
        review.decide(vendor, status=Decision.Status.REJECTED, notes="n", actor=reviewer)
    response = reviewer_client.post(reverse("review_decide", args=[vendor.reference]),
                                    {"status": "rejected", "notes": "Changed my mind."}, follow=True)
    assert "not under review" in response.content.decode()
    vendor.refresh_from_db()
    assert vendor.status == S.APPROVED and vendor.decisions.count() == 1


def test_a_decided_review_leaves_the_queue_and_shows_in_the_history(flagged, reviewer, reviewer_client):
    review.decide(flagged, status=Decision.Status.APPROVED, notes="Checked with the bank.", actor=reviewer)
    body = reviewer_client.get(reverse("review_queue")).content.decode()
    assert "0 onboardings need judgement" in body
    assert "Checked with the bank." in body and "Override" in body
    page = reviewer_client.get(reverse("review_detail", args=[flagged.reference])).content.decode()
    assert "Not under review any more" in page and 'name="notes"' not in page


# --- Flagged first, then every check (#96) ---------------------------------------------------


def test_the_review_page_shows_flags_first_and_can_show_every_check(flagged, reviewer_client):
    from onboarding.rules import engine

    url = reverse("review_detail", args=[flagged.reference])
    body = reviewer_client.get(url).content.decode()
    total = len(engine.REGISTRY)
    assert f'href="{url}?checks=all#all-checks">Show all {total} checks in this run</a>' in body
    assert 'id="all-checks"' not in body and "FORMAT_PAN" not in body  # only the flag
    assert "Status rule" in body and "Under review: no check rejected" in body
    assert f'href="{reverse("check_catalogue")}#CROSS_HOLDER_NAME">CROSS_HOLDER_NAME</a>' in body

    body = reviewer_client.get(url + "?checks=all").content.decode()
    assert f"All {total} checks in run 1" in body and f'href="{url}">Flagged only</a>' in body
    for check in engine.REGISTRY:
        assert f"#{check.code}\">{check.code}</a>" in body, check.code
    assert 'class="outcome outcome--na">n/a</span>' in body  # FORMAT_TAX_ID: India uses PAN and GSTIN
    assert body.index("need") < body.index('id="all-checks"')  # the flags stay first
    assert body.count("Flagged above.") == 1  # CROSS_HOLDER_NAME isn't repeated
    assert "What it read" in body
