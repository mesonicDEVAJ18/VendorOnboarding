"""Issue 8.6 (#97): a verification run exported as JSON, team only and audited; nothing internal
reaches the vendor."""

import json

from django.urls import reverse

from onboarding import access, runs, samples
from onboarding.models import AuditEvent, Decision, Outcome
from onboarding.rules import engine
from tests.test_checks import run

EDGE1 = {"tax_ids": [{"type": "PAN", "value": samples.OTHER_PAN}, {"type": "GSTIN", "value": samples.ACME_GSTIN}]}


def test_a_reviewer_downloads_a_run_as_json(vendor, reviewer_client, reviewer):
    run(vendor, samples.india_company(**EDGE1))
    response = reviewer_client.get(reverse("run_export", args=[vendor.reference, 1]))
    assert response.status_code == 200 and response["Content-Type"] == "application/json"
    assert response["Content-Disposition"] == f'attachment; filename="{vendor.reference}-run-1.json"'
    assert response["Cache-Control"] == "no-store"

    data = json.loads(response.content)
    assert data["vendor"]["reference"] == vendor.reference and data["run"]["version"] == 1
    assert data["run"]["trigger"] == "test" and data["run"]["rules_version"]
    assert data["decision"] == {"status": Decision.Status.UNDER_REVIEW, "rule": engine.RULES["under_review"],
                                "deciding": ["CROSS_PAN_GSTIN"]}
    assert data["decisions"][0]["decided_by"] == "system"
    assert len(data["checks"]) == len(engine.REGISTRY)
    assert sum(sum(stage.values()) for stage in data["coverage"].values()) == len(engine.REGISTRY)
    cross = next(c for c in data["checks"] if c["code"] == "CROSS_PAN_GSTIN")
    assert cross["outcome"] == Outcome.REVIEW and cross["authority"] == "GSTN (the GSTIN embeds the PAN)"
    assert cross["inputs"]["fields"] == {"tax_ids.PAN": samples.OTHER_PAN, "tax_ids.GSTIN": samples.ACME_GSTIN}
    assert ["PAN inside the GSTIN", samples.ACME_PAN] in cross["evidence_labelled"]
    assert cross["internal_note"] and cross["vendor_message"] == ""
    assert any(c["outcome"] == Outcome.NA for c in data["checks"])

    event = AuditEvent.objects.get(action="run.exported")
    assert event.actor_user == reviewer and event.after == {"version": 1, "checks": len(engine.REGISTRY)}


def test_the_export_needs_a_team_login(vendor, client):
    run(vendor, samples.india_company())
    response = client.get(reverse("run_export", args=[vendor.reference, 1]))
    assert response.status_code == 302 and "/login/" in response.url
    assert not AuditEvent.objects.filter(action="run.exported").exists()


def test_the_step_through_links_the_export(vendor, reviewer_client):
    run(vendor, samples.india_company())
    html = reviewer_client.get(reverse("step_through", args=[vendor.reference, 1])).content.decode()
    assert f'href="{reverse("run_export", args=[vendor.reference, 1])}">Download run (.json)</a>' in html


def test_nothing_internal_reaches_the_vendor(vendor, client, fake_gmail):
    run(vendor, samples.india_company(**EDGE1))
    exported = runs.export(vendor.submissions.get())
    internal = [c["internal_note"] for c in exported["checks"] if c["internal_note"]]
    html = client.get(access.issue(vendor, access.Purpose.STATUS).path).content.decode()
    for note in internal:
        assert note not in html
    for text in ("What it read", "Rule:", "CROSS_PAN_GSTIN", "Coverage", "Rules version", "n/a"):
        assert text not in html
