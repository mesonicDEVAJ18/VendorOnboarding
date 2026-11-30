"""Issue 2.10: the stage step-through shows every check of a run, stage by stage."""

import pytest
from django.urls import reverse

from onboarding import pipeline, samples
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


def test_whole_run_with_internal_notes(reviewer_client, with_documents):
    vendor = with_documents
    run_version(vendor, account_holder_name="Rahul Sharma")
    html = reviewer_client.get(url(vendor, 1)).content.decode()
    for code in [c.code for c in engine.REGISTRY]:
        assert code in html, code
    assert "Account held by &#x27;Rahul Sharma&#x27;" in html  # internal note, team only
    assert "holder normalised" in html and "rahul sharma" in html  # evidence pairs
    assert "1/6 Intake" in html and "No checks at this stage yet" in html  # stage 5 until 4.1
    assert 'class="pill pill--review"' in html


def test_step_by_step_reveals_stages_in_order(reviewer_client, with_documents):
    vendor = with_documents
    run_version(vendor)
    first = reviewer_client.get(url(vendor, 1, stage=0)).content.decode()
    assert "INTAKE_SENDER" in first and "COMPLETE_FIELDS" not in first
    assert first.count("Not reached yet") == 4  # stages 1-4; stage 5 has no checks
    assert 'href="?stage=1">Next' in first

    third = reviewer_client.get(url(vendor, 1, stage=2)).content.decode()
    assert "FORMAT_PAN" in third and "INTAKE_SENDER" not in third  # only the current stage is open
    assert 'href="?stage=1">Prev' in third and 'href="?stage=3">Next' in third

    last = reviewer_client.get(url(vendor, 1, stage=99)).content.decode()
    assert ">Next<" not in last


def test_waiting_run_shows_waiting_stages(reviewer_client, vendor):
    run_version(vendor)
    html = reviewer_client.get(url(vendor, 1)).content.decode()
    assert "No decision: waiting for documents" in html
    assert html.count("Waiting for documents") == 2  # intake and documents stages
    assert "1 check · " in html and "1 waiting for documents" in html  # completeness: fields ran, documents wait


def test_later_version_shows_what_changed(reviewer_client, with_documents):
    vendor = with_documents
    run_version(vendor)
    run_version(vendor, kind=Submission.Kind.FULL_RESUBMISSION, account_number="50100999999999",
                account_number_confirm="50100999999999")
    html = reviewer_client.get(url(vendor, 2)).content.decode()
    assert "Changed since run 1" in html
    assert "50100123456789" in html and "50100999999999" in html and "diff__before" in html
    assert f'href="{url(vendor, 1)}">Run 1</a> · <span class="secondary">Form submitted' in html


def test_unknown_version_is_404(reviewer_client, vendor):
    assert reviewer_client.get(url(vendor, 3)).status_code == 404


def test_vendors_and_visitors_cannot_see_it(client, with_documents):
    run_version(with_documents)
    response = client.get(url(with_documents, 1))
    assert response.status_code == 302 and response["Location"].startswith(reverse("login"))


def test_replay_is_progressive_and_respects_reduced_motion(reviewer_client, with_documents):
    run_version(with_documents)
    html = reviewer_client.get(url(with_documents, 1)).content.decode()
    assert "data-replay hidden" in html and "js/step_through.js" in html
