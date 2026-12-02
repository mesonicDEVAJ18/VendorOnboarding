"""Issue 8.4 (#95): every run records why it started, the rules version, the checks that set the
status and its coverage; the step-through shows them."""

from types import SimpleNamespace

import pytest
from django.urls import reverse

from onboarding import fixture_vendors, runs, samples
from onboarding.models import Decision, Outcome, RunRecord, SenderHold, Submission
from onboarding.rules import engine
from tests.test_checks import run

S = Decision.Status


@pytest.fixture
def loaded(db, settings, fake_gmail, django_capture_on_commit_callbacks):
    settings.SITE_URL = "https://onboarding.example"
    with django_capture_on_commit_callbacks(execute=True):
        rows = fixture_vendors.load()
    return {row.fixture.key: row.vendor for row in rows}


def results(*outcomes):
    return [SimpleNamespace(code=f"C{i}", stage=i % 3, outcome=o) for i, o in enumerate(outcomes)]


def test_the_deciding_checks_follow_the_status_rule():
    mixed = results(Outcome.FIX, Outcome.REVIEW, Outcome.PASS, Outcome.REVIEW, Outcome.NA)
    status = engine.decide(r.outcome for r in mixed)
    assert status == S.UNDER_REVIEW and engine.deciding(mixed, status) == ["C1", "C3"]
    assert engine.deciding(results(Outcome.FIX, Outcome.WARN), S.ACTION_NEEDED) == ["C0"]
    assert engine.deciding(results(Outcome.PASS, Outcome.WARN), S.APPROVED) == []
    assert engine.coverage(results(Outcome.PASS, Outcome.NA, Outcome.NA, Outcome.FIX)) == {
        "0": {"pass": 1, "fix": 1}, "1": {"na": 1}, "2": {"na": 1}}


def test_a_run_records_its_rules_version_rule_and_coverage(vendor, settings):
    settings.RULES_VERSION = "abc123def456"
    edge1 = samples.india_company(tax_ids=[{"type": "PAN", "value": samples.OTHER_PAN},
                                           {"type": "GSTIN", "value": samples.ACME_GSTIN}])
    run(vendor, edge1)
    record = RunRecord.objects.get(submission__vendor=vendor)
    assert (record.trigger, record.actor, record.rules_version) == ("test", "system", "abc123def456")
    assert record.status == S.UNDER_REVIEW and record.deciding == ["CROSS_PAN_GSTIN"]
    assert record.rule == engine.RULES[S.UNDER_REVIEW]
    assert record.coverage["3"]["review"] == 1 and sum(sum(c.values()) for c in record.coverage.values()) == len(
        engine.REGISTRY)


def test_each_fixture_run_records_what_started_it(loaded):
    clean = loaded["clean"].submissions.get().run
    assert clean.trigger == "documents" and clean.status == S.APPROVED and clean.deciding == []
    email = loaded["clean"].emails.get(pk=clean.source["emails"][0])
    assert email.direction == "in" and email.documents.exists()

    # Edge 3: the full resubmission waited for the certificate; the email that brought it started the run.
    final = loaded["edge3_bank_swap"].submissions.order_by("-version").first()
    assert final.kind == Submission.Kind.FULL_RESUBMISSION and final.run.trigger == "documents"
    assert final.run.source["staged"] and final.run.source["emails"]
    assert final.run.status == S.UNDER_REVIEW and "RISK_DETAILS_CHANGED" in final.run.deciding

    # Edge 4, declined before the vendor's own documents: those started the run, which goes to review.
    declined = loaded["edge4_declined"].submissions.order_by("-version").first().run
    assert declined.trigger == "documents" and "INTAKE_SENDER" in declined.deciding
    assert SenderHold.objects.get(vendor=loaded["edge4_declined"]).status == SenderHold.Status.DECLINED

    rejected = loaded["dup_bank"].submissions.get().run
    assert rejected.status == S.REJECTED and rejected.deciding == ["RISK_DUPLICATE_BANK"]


def test_the_step_through_shows_the_run(loaded, reviewer_client):
    vendor = loaded["edge3_bank_swap"]
    submission = vendor.submissions.order_by("-version").first()
    html = reviewer_client.get(reverse("step_through", args=[vendor.reference, submission.version])
                               + "?stage=6").content.decode()
    facts = runs.run_facts(submission)
    assert f"<dt>Started by</dt><dd>{facts['trigger']}" in html
    assert f'<dd class="mono">{submission.run.rules_version}</dd>' in html
    assert engine.RULES[S.UNDER_REVIEW] in html
    assert f'href="{reverse("check_catalogue")}#RISK_DETAILS_CHANGED">RISK_DETAILS_CHANGED</a>' in html
    assert '<span class="label">Coverage</span>' in html and "<th scope=\"col\" class=\"mono\">n/a</th>" in html
    previous = runs.previous_run(submission)
    assert f"Changed since run {previous.version}" in html


def test_documents_link_to_their_email_on_the_vendor_page(loaded, reviewer_client):
    vendor = loaded["clean"]
    email_pk = vendor.submissions.get().run.source["emails"][0]
    step = reviewer_client.get(reverse("step_through", args=[vendor.reference, 1])).content.decode()
    assert f'{reverse("vendor_detail", args=[vendor.reference])}#email-{email_pk}' in step
    page = reviewer_client.get(reverse("vendor_detail", args=[vendor.reference])).content.decode()
    assert f'id="email-{email_pk}"' in page


def test_an_all_na_stage_stands_out_in_coverage(vendor, reviewer_client):
    run(vendor, samples.german_gmbh(), samples.GENERIC_DOCUMENTS)
    submission = Submission.objects.get(vendor=vendor)
    rows = {row["name"]: row for row in runs.coverage_rows(submission)}
    assert sum(rows["Format"]["counts"]) == rows["Format"]["total"] and not rows["Format"]["all_na"]
    na_index = list(Outcome.values).index(Outcome.NA)
    assert rows["Cross-field"]["counts"][na_index] >= 4  # the India-only cross-field checks


def test_runs_from_before_the_record_say_so(vendor, reviewer_client):
    run(vendor, samples.india_company())
    submission = Submission.objects.get(vendor=vendor)
    RunRecord.objects.filter(submission=submission)._raw_delete(RunRecord.objects.db)  # as before #95
    assert runs.run_facts(Submission.objects.get(pk=submission.pk)) is None
    html = reviewer_client.get(reverse("step_through", args=[vendor.reference, 1])).content.decode()
    assert "Not recorded (a run from before #95)" in html


def test_the_rules_version_comes_from_render(monkeypatch):
    from config import settings as config_settings

    monkeypatch.setenv("RENDER_GIT_COMMIT", "0123456789abcdef0123")
    assert config_settings._rules_version() == "0123456789ab"
    monkeypatch.delenv("RENDER_GIT_COMMIT")
    assert config_settings._rules_version() not in ("", None)
