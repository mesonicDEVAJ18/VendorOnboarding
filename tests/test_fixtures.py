"""Issue 2.1: fixture vendors load through the real pipeline and land where expected."""

import pytest
from django.core.management import CommandError, call_command

from onboarding import fixture_vendors
from onboarding.models import AuditEvent, CheckResult, Document, EmailLog, Outcome, Vendor


@pytest.fixture
def loaded(db, settings, fake_gmail, django_capture_on_commit_callbacks):
    # The test transaction never commits, so on-commit handlers (approval email, archive) run when
    # the capture block ends, after load() has left its own fake-Gmail override: keep the fake on.
    settings.SITE_URL = "https://onboarding.example"
    with django_capture_on_commit_callbacks(execute=True):
        rows = fixture_vendors.load()
    return {row.fixture.key: row for row in rows}


def test_every_fixture_reaches_its_expected_status(loaded):
    assert len(loaded) == 10
    for key, row in loaded.items():
        assert row.vendor.status == row.fixture.expected, key
        assert row.created and row.status_url.startswith("https://onboarding.example/v/status/")


def test_edge_cases_trip_the_named_checks(loaded):
    def outcome(key, code):
        return CheckResult.objects.filter(submission__vendor=loaded[key].vendor, code=code).latest("id").outcome

    assert outcome("edge1_pan_gstin", "CROSS_PAN_GSTIN") == Outcome.REVIEW
    assert outcome("edge2a_suffixes", "CROSS_HOLDER_NAME") == Outcome.PASS
    assert outcome("edge2b_individual", "CROSS_HOLDER_NAME") == Outcome.REVIEW
    edge3 = loaded["edge3_bank_swap"].vendor
    # The resubmission waited for the certificate on the fix list: one run took both.
    assert [s.kind for s in edge3.submissions.order_by("version")] == ["initial", "full_resubmission"]
    assert CheckResult.objects.get(submission__vendor=edge3, submission__version=1,
                                   code="COMPLETE_DOCUMENTS").outcome == Outcome.FIX
    assert outcome("edge3_bank_swap", "COMPLETE_DOCUMENTS") == Outcome.PASS  # the GST certificate came
    assert outcome("edge3_bank_swap", "RISK_DETAILS_CHANGED") == Outcome.REVIEW  # and stays flagged
    assert edge3.resubmission_requests.get().submission.version == 2
    edge4 = loaded["edge4_unknown_sender"].vendor
    assert Document.objects.filter(vendor=edge4, held=True).count() == 3
    assert edge4.sender_holds.get().status == "pending"
    assert EmailLog.objects.filter(vendor=edge4, kind="sender_confirm").exists()
    declined = loaded["edge4_declined"].vendor
    assert declined.sender_holds.get().status == "declined"
    assert outcome("edge4_declined", "INTAKE_SENDER") == Outcome.REVIEW
    assert outcome("dup_bank", "RISK_DUPLICATE_BANK") == Outcome.REJECT
    assert EmailLog.objects.filter(vendor=loaded["dup_bank"].vendor, kind="rejection").exists()


def test_fixtures_write_real_records(loaded):
    clean = loaded["clean"].vendor
    kinds = set(EmailLog.objects.filter(vendor=clean).values_list("kind", flat=True))
    assert {"invite", "form_received", "inbound", "approval"} <= kinds
    assert all(d.archived_at for d in clean.documents.all())
    assert AuditEvent.objects.filter(action="fixture.loaded").count() == 10


def test_loading_again_keeps_what_is_there(loaded, settings):
    again = fixture_vendors.load()
    assert not any(row.created for row in again)
    assert Vendor.objects.count() == 10


def test_command_prints_status_links(db, capsys, fake_gmail):
    call_command("load_fixtures", "invited_only", "clean")
    out = capsys.readouterr().out
    assert "Nimbus Analytics" in out and "Acme Technologies" in out and "status page:" in out
    assert "2 created, 0 already there." in out


def test_command_refuses_unknown_keys(db):
    with pytest.raises(CommandError):
        call_command("load_fixtures", "nope")
