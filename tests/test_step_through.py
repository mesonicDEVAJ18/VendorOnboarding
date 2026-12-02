"""Issues 2.10 and #62: the step-through shows one verification run on a vertical rail."""

import re

import pytest
from django.urls import reverse

from onboarding import pipeline, rail, samples
from onboarding.models import Document, Submission
from onboarding.rules import engine


def run_version(vendor, *, kind=Submission.Kind.INITIAL, **overrides):
    values = {**samples.india_company(**overrides), "contact_email": vendor.invited_email}
    submission = pipeline.new_version(vendor, kind=kind, values=values, actor="vendor")
    engine.run(submission, trigger="test")
    return submission


@pytest.fixture
def with_documents(vendor):
    for name in samples.INDIA_DOCUMENTS:
        Document.objects.create(vendor=vendor, doc_type=name.split("_")[0], filename=name,
                                gmail_message_id="m", gmail_attachment_id=name)
    return vendor


def url(vendor, version, **query):
    path = reverse("step_through", args=[vendor.reference, version])
    return path + ("?" + "&".join(f"{k}={v}" for k, v in query.items()) if query else "")


def step_classes(html):
    """{index: class string} for each rail step."""
    return {int(i): cls for cls, i in re.findall(r'<li class="(rail__step[^"]*)" data-step="(\d)"', html)}


def shown_panel(html):
    shown = [int(i) for i, hidden in re.findall(r'data-panel="(\d)"[^>]*?( hidden)?>', html) if not hidden]
    assert len(shown) == 1, shown
    return shown[0]


def test_rail_has_six_stages_and_the_decision(reviewer_client, with_documents):
    vendor = with_documents
    run_version(vendor, account_holder_name="Rahul Sharma")
    html = reviewer_client.get(url(vendor, 1)).content.decode()
    steps = step_classes(html)
    assert sorted(steps) == [0, 1, 2, 3, 4, 5, 6]
    assert "rail__step--pass" in steps[0] and "rail__step--review" in steps[3]
    assert "rail__step--pass" in steps[5]  # first version: nothing earlier to compare
    assert "rail__step--decided" in steps[6] and "rail__step--decision" in steps[6]
    assert 'class="pill pill--review"' in html
    # Whole run: the line reaches the decision; the first stage that didn't pass is selected.
    assert all("is-reached" in steps[i] for i in range(7)) and not any("is-ahead" in c for c in steps.values())
    assert "is-current" in steps[3] and shown_panel(html) == 3
    assert 'href="' + url(vendor, 1, stage=3) + '" data-step-link="3" aria-current="step"' in html


def test_every_check_is_in_its_panel_with_internal_notes(reviewer_client, with_documents):
    vendor = with_documents
    run_version(vendor, account_holder_name="Rahul Sharma")
    html = reviewer_client.get(url(vendor, 1)).content.decode()
    for code in [c.code for c in engine.REGISTRY]:
        assert code in html, code
    assert "Account held by &#x27;Rahul Sharma&#x27;" in html  # internal note, team only
    # Evidence side by side, as on the review page (#94): holder | company, raw and normalised.
    assert "Bank account holder" in html and '<th scope="row" class="small">Normalised</th>' in html
    assert "rahul sharma" in html
    assert html.count('class="card stack-16 step-panel"') == 7


def test_stage_param_moves_the_cursor(reviewer_client, with_documents):
    vendor = with_documents
    run_version(vendor)
    html = reviewer_client.get(url(vendor, 1, stage=2)).content.decode()
    steps = step_classes(html)
    assert shown_panel(html) == 2 and "is-current" in steps[2]
    assert all("is-reached" in steps[i] for i in range(3)) and "is-linked" in steps[1] and "is-linked" not in steps[2]
    assert all("is-ahead" in steps[i] for i in range(3, 7))
    assert f'href="{url(vendor, 1, stage=1)}" data-step-prev' in html
    assert f'href="{url(vendor, 1, stage=3)}" data-step-next' in html
    assert "Stage 3 of 6" in html

    first = reviewer_client.get(url(vendor, 1, stage=0)).content.decode()
    assert 'data-step-prev aria-disabled="true"' in first
    last = reviewer_client.get(url(vendor, 1, stage=99)).content.decode()
    assert shown_panel(last) == 6 and 'data-step-next aria-disabled="true"' in last and ">Decision<" in last


def test_all_passed_selects_the_decision(reviewer_client, with_documents):
    run_version(with_documents)
    html = reviewer_client.get(url(with_documents, 1)).content.decode()
    assert shown_panel(html) == 6 and "Decided by" in html and "System" in html


def test_waiting_run_stops_the_line(reviewer_client, vendor):
    run_version(vendor)
    html = reviewer_client.get(url(vendor, 1)).content.decode()
    steps = step_classes(html)
    assert "rail__step--waiting" in steps[0]  # intake waits for the documents email
    assert not any("is-reached" in steps[i] for i in range(7))  # the line stops at the first waiting stage
    assert "rail__step--pass" in steps[1] and "1 waiting for documents" in html
    assert "rail__step--waiting" in steps[6] and "No decision until documents arrive" in html


def test_later_run_shows_what_changed(reviewer_client, with_documents):
    vendor = with_documents
    run_version(vendor)
    run_version(vendor, kind=Submission.Kind.FULL_RESUBMISSION, account_number="50100999999999",
                account_number_confirm="50100999999999")
    html = reviewer_client.get(url(vendor, 2)).content.decode()
    assert "Changed since run 1" in html
    assert "50100123456789" in html and "50100999999999" in html and "diff__before" in html
    assert f'href="{url(vendor, 1)}">Run 1</a>' in html and 'aria-current="page">Run 2<' in html


def test_play_and_keys_are_progressive(reviewer_client, with_documents):
    run_version(with_documents)
    html = reviewer_client.get(url(with_documents, 1)).content.decode()
    assert "data-step-play hidden" in html and "data-step-hint hidden" in html  # shown by the script
    assert "js/step_through.js" in html and "data-replay" not in html


def test_finish_marks_reach_link_and_ahead():
    steps = [{"index": i, "node": node} for i, node in enumerate(
        ["pass", "pass", "fix", "waiting", "pass", "none", "waiting"])]
    rail.finish(steps, cursor=4, selected=2)
    assert [s["reached"] for s in steps] == [True, True, True, False, False, False, False]
    assert [s["linked"] for s in steps] == [True, True, False, False, False, False, False]
    assert [s["ahead"] for s in steps] == [False] * 5 + [True, True]
    assert [s["current"] for s in steps].index(True) == 2


def test_unknown_run_is_404(reviewer_client, vendor):
    assert reviewer_client.get(url(vendor, 3)).status_code == 404


def test_vendors_and_visitors_cannot_see_it(client, with_documents):
    run_version(with_documents)
    response = client.get(url(with_documents, 1))
    assert response.status_code == 302 and response["Location"].startswith(reverse("login"))
