"""Issue 2.11: the onboarding tracker, vendor page and audit trail."""

import pytest
from django.urls import reverse

from onboarding import fixture_vendors, tracker
from onboarding.rules import engine
from onboarding.models import AuditEvent, Vendor


@pytest.fixture
def loaded(db, settings, fake_gmail, django_capture_on_commit_callbacks):
    settings.SITE_URL = "https://onboarding.example"
    with django_capture_on_commit_callbacks(execute=True):
        rows = fixture_vendors.load()
    return {row.fixture.key: row.vendor for row in rows}


def test_home_is_the_tracker(reviewer_client):
    assert reviewer_client.get(reverse("home"))["Location"] == reverse("tracker")


def test_kpis(loaded):
    kpis = tracker.kpis()
    assert kpis.total == 11
    assert kpis.in_pipeline == 6  # 4 review, 1 submitted, 1 invited
    assert kpis.needs_judgement == 4
    assert kpis.auto_approved_pct == 80  # 4 approved by the system, 1 rejected
    assert kpis.median_to_decision[1] in {"min", "h", "days"}


def test_rows_name_the_stage_and_reason(loaded):
    rows = {row.vendor.pk: row for row in tracker.rows(Vendor.objects.all())}
    clean = rows[loaded["clean"].pk]
    na = loaded["clean"].submissions.get().check_results.filter(outcome="na").count()
    assert na  # e.g. FORMAT_TAX_ID: India uses PAN and GSTIN (#92)
    applied = len(engine.REGISTRY) - na
    assert clean.stage == "6/6 RISK" and clean.reason == f"All {applied} checks that applied passed; {na} not applicable."
    assert clean.inactive
    edge1 = rows[loaded["edge1_pan_gstin"].pk]
    assert edge1.stage == "4/6 CROSS-FIELD" and "carries PAN" in edge1.reason
    edge3 = rows[loaded["edge3_bank_swap"].pk]
    assert edge3.stage == "6/6 RISK" and "Bank account changed from an earlier version" in edge3.reason
    assert rows[loaded["edge4_unknown_sender"].pk].reason == "Form in; waiting for documents."
    invited = rows[loaded["invited_only"].pk]
    assert invited.stage == "1/6 INTAKE" and invited.reason == "Invite sent; waiting for the form."
    assert all(row.last_action for row in rows.values())


def test_tracker_page(reviewer_client, loaded):
    html = reviewer_client.get(reverse("tracker")).content.decode()
    assert "11 onboardings" in html and "Needs judgement" in html and "kpi--alert" in html
    for vendor in loaded.values():
        assert vendor.name in html
    assert reverse("step_through", args=[loaded["clean"].reference, 1]) in html  # one run: form + documents
    assert 'aria-current="page">Tracker</a>' in html and "Check inbox" in html


def test_tracker_filters(reviewer_client, loaded):
    html = reviewer_client.get(reverse("tracker"), {"status": "under_review"}).content.decode()
    assert "4 matches" in html and "Kestrel Logistics" in html and "Orbit Packaging" in html and "Acme Technologies" not in html
    html = reviewer_client.get(reverse("tracker"), {"since": "2000-01-01", "until": "2000-01-02"}).content.decode()
    assert "No vendor matches these filters." in html
    html = reviewer_client.get(reverse("tracker"), {"status": "nonsense"}).content.decode()
    assert "Acme Technologies" in html  # an invalid filter is ignored, not an error


def test_vendor_detail(reviewer_client, loaded):
    vendor = loaded["clean"]
    html = reviewer_client.get(reverse("vendor_detail", args=[vendor.reference])).content.decode()
    assert "1 verification run<" in html and "Form submitted" in html  # the form waited for the documents
    assert "A verification run starts once every expected change is in" in html
    assert "3 documents" in html and "Archived" in html
    assert "OUT · invite" in html and "IN · inbound" in html and "OUT · approval" in html
    assert "decision.made" in html and reverse("record_pack", args=[vendor.reference]) in html
    assert "Resend invite" not in html


def test_vendor_detail_shows_held_documents(reviewer_client, loaded):
    vendor = loaded["edge4_unknown_sender"]
    html = reviewer_client.get(reverse("vendor_detail", args=[vendor.reference])).content.decode()
    assert "Held" in html and "assistant@gmail.example" in html


def test_admin_can_resend_from_the_vendor_page(team_admin_client, loaded):
    vendor = loaded["invited_only"]
    html = team_admin_client.get(reverse("vendor_detail", args=[vendor.reference])).content.decode()
    assert "Resend invite" in html


def test_audit_trail(reviewer_client, loaded):
    html = reviewer_client.get(reverse("audit_trail")).content.decode()
    total = AuditEvent.objects.count()
    assert f"{total} events" in html and ">Older<" in html
    assert f"Page 1 of {-(-total // 20)}" in html  # 20 events a page
    assert html.count("</tr>") - 1 == 20  # body rows (minus the header row)

    ref = loaded["clean"].reference
    html = reviewer_client.get(reverse("audit_trail"), {"vendor": ref.lower(), "action": "decision."}).content.decode()
    assert "1 event" in html and "decision.made" in html and "vendor.invited" not in html

    html = reviewer_client.get(reverse("audit_trail"), {"actor": "vendor", "page": 2}).content.decode()
    assert "actor=vendor&amp;page=1" in html or "actor=vendor&page=1" in html


def test_audit_log_download(reviewer_client, reviewer, loaded):
    ref = loaded["clean"].reference
    page = reviewer_client.get(reverse("audit_trail"), {"vendor": ref}).content.decode()
    assert f'href="{reverse("audit_trail_log")}?vendor={ref}" download>Download .log' in page

    expected = AuditEvent.objects.filter(vendor=loaded["clean"]).count()
    response = reviewer_client.get(reverse("audit_trail_log"), {"vendor": ref})
    assert response.status_code == 200
    assert response["Content-Type"] == "text/plain; charset=utf-8" and response["Cache-Control"] == "no-store"
    assert response["Content-Disposition"].startswith('attachment; filename="audit-trail-')
    assert response["Content-Disposition"].endswith('.log"')

    header, *lines = b"".join(response.streaming_content).decode().splitlines()
    assert header.startswith("# Vendor Onboarding audit trail") and f"{expected} events" in header
    assert f"vendor={ref}" in header and reviewer.email in header
    assert len(lines) == expected > 20  # every matching event, not one page
    assert lines[0].split("  ")[2:4] == ["system", "vendor.invited"]  # oldest first
    assert all(f"  {ref}  " in line and "  before=" in line and "  after=" in line for line in lines)
    assert any("decision.made" in line and '"status":"approved"' in line for line in lines)

    export = AuditEvent.objects.get(action="audit.exported")
    assert export.actor_user == reviewer
    assert export.after == {"filters": {"vendor": ref}, "events": expected, "format": "log"}


def test_audit_log_never_holds_secrets(reviewer_client, loaded):
    body = b"".join(reviewer_client.get(reverse("audit_trail_log")).streaming_content).decode()
    assert "token_hash" not in body and "password" not in body


@pytest.mark.parametrize("name, args", [("tracker", []), ("audit_trail", []), ("audit_trail_log", []), ("analytics", []),
                                        ("vendor_detail", ["VND-0001"])])
def test_team_only(client, db, name, args):
    response = client.get(reverse(name, args=args))
    assert response.status_code == 302 and response["Location"].startswith(reverse("login"))
