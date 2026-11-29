from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.utils import timezone

from onboarding.audit import diff, record, snapshot
from onboarding.models import (
    AccessToken,
    AuditEvent,
    Document,
    DocumentType,
    ResubmissionRequest,
    Submission,
    Vendor,
)

User = get_user_model()


@pytest.fixture
def vendor(db):
    return Vendor.objects.create(name="Acme Technologies", invited_email="ops@acme.example")


@pytest.fixture
def reviewer(db):
    return User.objects.create_user("rev", "rev@example.com", "pw-123456!")


def make_document(vendor):
    return Document.objects.create(
        vendor=vendor, doc_type=DocumentType.PAN, filename="PAN_acme.pdf",
        gmail_message_id="msg-1", gmail_attachment_id="att-1",
    )


# --- Actors ------------------------------------------------------------------------


def test_actor_defaults_to_system(vendor):
    event = record("vendor.invited", target=vendor)
    assert event.actor_type == AuditEvent.Actor.SYSTEM
    assert event.actor_user is None


def test_team_member_is_recorded_as_reviewer_with_user(vendor, reviewer):
    event = record("decision.overridden", actor=reviewer, target=vendor)
    assert event.actor_type == AuditEvent.Actor.REVIEWER
    assert event.actor_user == reviewer


def test_vendor_actor_has_no_user(vendor):
    event = record("resubmission.requested", actor="vendor", target=vendor)
    assert event.actor_type == AuditEvent.Actor.VENDOR
    assert event.actor_user is None


@pytest.mark.parametrize("actor", [AnonymousUser(), "reviewer", "bot", 42])
def test_unknown_actor_is_refused(vendor, actor):
    with pytest.raises(ValueError):
        record("vendor.invited", actor=actor, target=vendor)
    assert not AuditEvent.objects.exists()


# --- Vendor and target ---------------------------------------------------------------


def test_vendor_is_inferred_from_a_vendor_target(vendor):
    assert record("vendor.invited", target=vendor).vendor == vendor


def test_vendor_is_inferred_from_a_related_target(vendor):
    submission = Submission.objects.create(vendor=vendor, version=1)
    event = record("submission.created", target=submission)
    assert event.vendor == vendor
    assert AuditEvent.objects.get(pk=event.pk).target == submission


def test_explicit_vendor_wins(vendor):
    other = Vendor.objects.create(name="Other", invited_email="o@example.com")
    assert record("vendor.note_added", target=other, vendor=vendor).vendor == vendor


def test_no_target_is_allowed(db):
    event = record("daily_job.ran")
    assert event.target is None and event.vendor is None


def test_unsaved_target_is_refused(db):
    with pytest.raises(ValueError):
        record("vendor.invited", target=Vendor(name="X", invited_email="x@example.com"))


@pytest.mark.parametrize("action", ["", "invited", "Vendor.Invited", "vendor.", "vendor invited", "a." + "b" * 70])
def test_badly_named_action_is_refused(vendor, action):
    with pytest.raises(ValueError):
        record(action, target=vendor)


# --- Before and after ----------------------------------------------------------------


def test_before_and_after_are_stored_as_json(vendor):
    when = datetime(2026, 11, 29, 10, 30, tzinfo=dt_timezone.utc)
    event = record(
        "document.expiry_changed", target=vendor,
        before={"expiry": date(2026, 12, 1), "amount": Decimal("10.50")},
        after={"expiry": date(2027, 12, 1), "checked_at": when},
    )
    stored = AuditEvent.objects.get(pk=event.pk)
    assert stored.before == {"expiry": "2026-12-01", "amount": "10.50"}
    assert stored.after == {"expiry": "2027-12-01", "checked_at": "2026-11-29T10:30:00Z"}


def test_snapshot_gives_foreign_keys_as_ids_and_skips_secrets(vendor):
    token = AccessToken.objects.create(
        vendor=vendor, purpose=AccessToken.Purpose.FORM, token_hash="a" * 64,
        expires_at=timezone.now() + timedelta(days=7),
    )
    values = snapshot(token)
    assert values["vendor"] == vendor.pk
    assert values["purpose"] == "form"
    assert "token_hash" not in values


def test_snapshot_limits_to_named_fields(vendor):
    assert snapshot(vendor, ["status"]) == {"status": "invited"}


def test_diff_keeps_only_changed_keys():
    before = {"status": "invited", "name": "Acme", "language": "en"}
    after = {"status": "approved", "name": "Acme", "language": "hi"}
    assert diff(before, after) == ({"status": "invited", "language": "en"}, {"status": "approved", "language": "hi"})
    assert diff(before, dict(before)) == ({}, {})


# --- Admin edits are audited ---------------------------------------------------------


def vendor_form(vendor, **changes):
    data = {"name": vendor.name, "language": vendor.language, "status": vendor.status, "invited_by": ""}
    return {**data, **changes}


def test_admin_change_records_before_and_after(admin_client, admin_user, vendor):
    response = admin_client.post(
        f"/admin/onboarding/vendor/{vendor.pk}/change/", vendor_form(vendor, status="approved")
    )
    assert response.status_code == 302
    event = AuditEvent.objects.get(action="admin.vendor.changed")
    assert event.before == {"status": "invited"}
    assert event.after == {"status": "approved"}
    assert event.actor_type == AuditEvent.Actor.REVIEWER
    assert event.actor_user == admin_user
    assert event.vendor == vendor


def test_admin_save_without_changes_records_nothing(admin_client, vendor):
    response = admin_client.post(f"/admin/onboarding/vendor/{vendor.pk}/change/", vendor_form(vendor))
    assert response.status_code == 302
    assert not AuditEvent.objects.exists()


def test_admin_add_records_created(admin_client, vendor):
    response = admin_client.post(
        "/admin/onboarding/resubmissionrequest/add/",
        {"vendor": vendor.pk, "fields_requested": '["account_number"]', "reason": "New bank",
         "granted_at_0": "", "granted_at_1": ""},
    )
    assert response.status_code == 302
    request = ResubmissionRequest.objects.get()
    event = AuditEvent.objects.get(action="admin.resubmissionrequest.created")
    assert event.target == request
    assert event.vendor == vendor
    assert event.after["reason"] == "New bank"


def test_admin_delete_records_snapshot(admin_client, vendor):
    document = make_document(vendor)
    response = admin_client.post(f"/admin/onboarding/document/{document.pk}/delete/", {"post": "yes"})
    assert response.status_code == 302
    assert not Document.objects.exists()
    event = AuditEvent.objects.get(action="admin.document.deleted")
    assert event.before["filename"] == "PAN_acme.pdf"
    assert event.object_id == str(document.pk)
    assert event.vendor == vendor


def test_admin_bulk_delete_records_each_object(admin_client, vendor):
    docs = [make_document(vendor), make_document(vendor)]
    response = admin_client.post(
        "/admin/onboarding/document/",
        {"action": "delete_selected", "_selected_action": [d.pk for d in docs], "post": "yes"},
    )
    assert response.status_code == 302
    assert not Document.objects.exists()
    deleted = AuditEvent.objects.filter(action="admin.document.deleted")
    assert sorted(deleted.values_list("object_id", flat=True)) == sorted(str(d.pk) for d in docs)
