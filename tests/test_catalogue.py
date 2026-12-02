"""Issue 8.2 (#93): every check says what it tests, on whose authority, and what it can return."""

import pytest
from django.urls import reverse

from onboarding import samples
from onboarding.models import Outcome, Stage, Submission
from onboarding.rules import engine
from tests.test_checks import run
from tests.test_engine import make_submission, registry  # noqa: F401 (fixture)


def test_every_check_has_a_catalogue_entry():
    assert len(engine.REGISTRY) >= 37
    for c in engine.REGISTRY:
        assert c.rule.endswith(".") and "→" in c.rule, c.code  # the rule and what happens when it fails
        assert c.authority and c.kinds and all(k in engine.KINDS for k in c.kinds), c.code
        assert Outcome.PASS in c.outcomes and set(c.outcomes) <= set(Outcome.values), c.code
        assert c.packs and set(c.packs) <= set(engine.PACKS), c.code
        assert c.fails_with, c.code  # every check can stop an approval


def test_india_only_checks_name_their_pack():
    india = {c.code for c in engine.REGISTRY if c.packs == ("IN",)}
    assert {"FORMAT_PAN", "FORMAT_GSTIN", "CROSS_PAN_GSTIN", "CROSS_PAN_NAME", "DOC_CROSS_MATCH"} <= india
    assert engine.get_check("FORMAT_TAX_ID").packs == ("GENERIC",)


@pytest.mark.parametrize("kwargs", [
    {"rule": "", "authority": "A", "kind": "Policy", "outcomes": ("pass",)},
    {"rule": "R → fix.", "authority": "A", "kind": "Guess", "outcomes": ("pass",)},
    {"rule": "R → fix.", "authority": "A", "kind": "Policy", "outcomes": ("maybe",)},
    {"rule": "R → fix.", "authority": "A", "kind": "Policy", "outcomes": ("pass",), "packs": ("FR",)},
])
def test_an_incomplete_entry_is_refused(registry, kwargs):  # noqa: F811
    with pytest.raises(ValueError):
        engine.check("X", Stage.INTAKE, title="X", **kwargs)


def test_an_undeclared_outcome_stops_the_run(vendor, registry):  # noqa: F811
    engine.check("ONLY_PASS", Stage.INTAKE, title="Only pass", rule="Passes → never fails.", authority="Tests",
                 kind="Policy", outcomes=("pass",))(lambda ctx: engine.na("Nothing here."))
    with pytest.raises(TypeError, match="doesn't declare"):
        engine.run(make_submission(vendor), trigger="test")


def test_the_catalogue_page_lists_every_check(reviewer_client):
    response = reviewer_client.get(reverse("check_catalogue"))
    html = response.content.decode()
    assert response.status_code == 200 and f"{len(engine.REGISTRY)} checks in 6 stages" in html
    for c in engine.REGISTRY:
        assert f'id="{c.code}"' in html
    assert "GSTN (the GSTIN embeds the PAN)" in html and "US Treasury (OFAC SDN)" in html
    assert 'class="outcome outcome--reject">reject</span>' in html and "India" in html
    assert f'href="{reverse("check_catalogue")}" aria-current="page">Checks</a>' in html


def test_the_catalogue_needs_a_team_login(client):
    response = client.get(reverse("check_catalogue"))
    assert response.status_code == 302 and "/login/" in response.url


def test_the_step_through_shows_the_rule_and_links_the_catalogue(vendor, reviewer_client):
    run(vendor, samples.india_company())
    html = reviewer_client.get(reverse("step_through", args=[vendor.reference, 1])).content.decode()
    assert "Rule: Characters 3–12 of the GSTIN equal the declared PAN; otherwise → review." in html
    assert f'href="{reverse("check_catalogue")}#CROSS_PAN_GSTIN"' in html
    assert Submission.objects.count() == 1
