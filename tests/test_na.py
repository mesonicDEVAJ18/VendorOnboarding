"""Issue 8.1 (#92): "not applicable" is its own outcome, never a pass with a note."""

from types import SimpleNamespace

from django.urls import reverse

from onboarding import analytics, rail, samples, views
from onboarding.models import Outcome, Stage, Vendor
from onboarding.rules import engine
from onboarding.templatetags.ui import outcome_label
from tests.test_checks import run

INDIA_ONLY = {"FORMAT_PAN", "FORMAT_GSTIN", "CROSS_PAN_GSTIN", "CROSS_GSTIN_STATE", "CROSS_PAN_ENTITY", "CROSS_PAN_NAME"}


def view(*outcomes, stage=Stage.CROSS_FIELD):
    results = [SimpleNamespace(outcome=o, vendor_message="") for o in outcomes]
    return engine.StageView(stage, results, waiting=False, has_checks=True)


def test_na_counts_as_a_pass_when_deciding():
    assert engine.decide([Outcome.NA]) == engine.S.APPROVED
    assert engine.decide([Outcome.PASS, Outcome.NA, Outcome.WARN]) == engine.S.APPROVED
    assert engine.decide([Outcome.NA, Outcome.FIX]) == engine.S.ACTION_NEEDED


def test_a_stage_is_na_only_when_every_check_was():
    assert view(Outcome.PASS, Outcome.NA).outcome == Outcome.PASS
    assert view(Outcome.NA, Outcome.NA).outcome == Outcome.NA
    assert view(Outcome.NA, Outcome.REVIEW).outcome == Outcome.REVIEW
    assert rail.stage_node(view(Outcome.NA)) == "na"


def test_the_rail_line_passes_an_na_stage():
    steps = [{"index": i, "node": "na" if i == 2 else "pass"} for i in range(6)]
    steps.append({"index": rail.DECISION, "node": "decided"})
    assert all(step["reached"] for step in rail.finish(steps))


def test_na_helper_stores_the_reason_and_no_vendor_message(vendor):
    results = run(vendor, samples.german_gmbh(), samples.GENERIC_DOCUMENTS)
    na = {code for code, r in results.items() if r.outcome == Outcome.NA}
    assert INDIA_ONLY <= na
    for code in INDIA_ONLY:
        assert results[code].internal_note and results[code].vendor_message == ""
    assert vendor.status == Vendor.Status.APPROVED


def test_vendors_see_an_all_na_stage_as_not_applicable(vendor, monkeypatch):
    stages = [view(Outcome.PASS, stage=s) for s in engine.STAGE_ORDER]
    stages[3] = view(Outcome.NA, Outcome.NA, stage=Stage.CROSS_FIELD)
    stages[2] = view(Outcome.PASS, Outcome.NA, stage=Stage.FORMAT)
    monkeypatch.setattr(views.engine, "stage_views", lambda submission: stages)
    steps = views.vendor_stages(vendor, None)
    assert (steps[3]["node"], steps[3]["label"], steps[3]["note"]) == ("na", "Not applicable", "")
    assert (steps[2]["node"], steps[2]["label"]) == ("pass", "Passed")


def test_analytics_never_counts_na_as_a_signal(vendor):
    run(vendor, samples.india_company(account_number="", account_number_confirm=""))
    assert analytics._vendors_with(["RISK_DUPLICATE_BANK"]) == set()


def test_team_pages_show_na_as_a_grey_pill(vendor, reviewer_client):
    run(vendor, samples.german_gmbh(), samples.GENERIC_DOCUMENTS)
    html = reviewer_client.get(reverse("step_through", args=[vendor.reference, 1]) + "?stage=3").content.decode()
    assert 'class="outcome outcome--na">n/a</span>' in html
    assert outcome_label("na") == "n/a" and outcome_label(Outcome.FIX) == "fix"
