from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.utils import timezone

from onboarding.models import (
    AccessToken,
    AppendOnlyError,
    AuditEvent,
    CheckResult,
    Decision,
    Outcome,
    Stage,
    Submission,
    Vendor,
)

User = get_user_model()


@pytest.fixture
def vendor(db):
    return Vendor.objects.create(name="Acme Technologies", invited_email="ops@acme.example")


def make_submission(vendor, version=1, **fields):
    return Submission.objects.create(vendor=vendor, version=version, **fields)


@pytest.mark.django_db
def test_migrations_are_up_to_date():
    call_command("makemigrations", "--check", "--dry-run", verbosity=0)


# --- User role -------------------------------------------------------------------


@pytest.mark.django_db
def test_user_role_defaults_to_reviewer():
    user = User.objects.create_user("rev", "rev@example.com", "pw-123456!")
    assert user.role == User.Role.REVIEWER
    assert not user.is_admin_role


@pytest.mark.parametrize("path", ["/admin/accounts/user/", "/admin/accounts/user/add/"])
def test_user_admin_shows_role(admin_client, path):
    response = admin_client.get(path)
    assert response.status_code == 200
    assert b"role" in response.content.lower()


@pytest.mark.django_db
def test_admin_role_and_superuser_are_admins():
    admin = User.objects.create_user("adm", "adm@example.com", "pw-123456!", role=User.Role.ADMIN)
    superuser = User.objects.create_superuser("root", "root@example.com", "pw-123456!")
    assert admin.is_admin_role
    assert superuser.is_admin_role


# --- Vendor ----------------------------------------------------------------------


@pytest.mark.django_db
def test_vendor_reference_is_generated():
    first = Vendor.objects.create(name="A", invited_email="a@example.com")
    second = Vendor.objects.create(name="B", invited_email="b@example.com")
    assert first.reference == f"VND-{first.pk:04d}"
    assert second.reference == f"VND-{second.pk:04d}"
    assert Vendor.objects.get(pk=first.pk).reference == first.reference


def test_vendor_defaults(vendor):
    assert vendor.status == Vendor.Status.INVITED
    assert vendor.language == "en"


def test_invited_email_cannot_change(vendor):
    loaded = Vendor.objects.get(pk=vendor.pk)
    loaded.status = Vendor.Status.SUBMITTED
    loaded.save()  # other fields can change

    loaded.invited_email = "attacker@example.com"
    with pytest.raises(ValueError):
        loaded.save()
    vendor.invited_email = "attacker@example.com"
    with pytest.raises(ValueError):
        vendor.save()


# --- Submissions are versioned, never edited --------------------------------------


def test_submission_version_is_unique_per_vendor(vendor):
    make_submission(vendor, version=1)
    with pytest.raises(IntegrityError), transaction.atomic():
        make_submission(vendor, version=1)


def test_submission_version_starts_at_one(vendor):
    with pytest.raises(IntegrityError), transaction.atomic():
        make_submission(vendor, version=0)


def test_submission_cannot_be_edited_or_deleted(vendor):
    submission = make_submission(vendor, legal_name="Acme")
    submission.legal_name = "Other"
    with pytest.raises(AppendOnlyError):
        submission.save()
    with pytest.raises(AppendOnlyError):
        submission.delete()
    with pytest.raises(AppendOnlyError):
        Submission.objects.filter(pk=submission.pk).update(legal_name="Other")
    with pytest.raises(AppendOnlyError):
        Submission.objects.filter(pk=submission.pk).delete()
    assert Submission.objects.get(pk=submission.pk).legal_name == "Acme"


def test_new_version_records_kind_and_changed_fields(vendor):
    make_submission(vendor, account_number="111")
    v2 = make_submission(
        vendor,
        version=2,
        kind=Submission.Kind.FULL_RESUBMISSION,
        account_number="222",
        changed_fields=["account_number"],
    )
    assert [s.version for s in vendor.submissions.all()] == [2, 1]
    assert v2.changed_fields == ["account_number"]


# --- Check results, decisions and audit events are append-only ---------------------


def test_check_result_is_append_only(vendor):
    result = CheckResult.objects.create(
        submission=make_submission(vendor),
        stage=Stage.FORMAT,
        code="FORMAT_PAN",
        outcome=Outcome.FIX,
        fields=["tax_ids"],
        vendor_message="PAN must look like ABCDE1234F.",
        internal_note="Pattern mismatch.",
    )
    result.outcome = Outcome.PASS
    with pytest.raises(AppendOnlyError):
        result.save()
    with pytest.raises(AppendOnlyError):
        result.delete()


def test_decision_is_append_only(vendor):
    decision = Decision.objects.create(vendor=vendor, status=Decision.Status.AUTO_CLOSED)
    assert decision.submission is None and decision.decided_by is None
    with pytest.raises(AppendOnlyError):
        decision.delete()


def test_audit_event_is_append_only_and_points_at_its_object(vendor):
    event = AuditEvent.objects.create(
        actor_type=AuditEvent.Actor.SYSTEM,
        vendor=vendor,
        action="vendor.invited",
        target=vendor,
        after={"status": "invited"},
    )
    assert AuditEvent.objects.get(pk=event.pk).target == vendor
    event.action = "edited"
    with pytest.raises(AppendOnlyError):
        event.save()
    with pytest.raises(AppendOnlyError):
        AuditEvent.objects.all().delete()


# --- Lookups the rules engine relies on -------------------------------------------


@pytest.mark.django_db
def test_tax_id_lookup_finds_duplicate_pan_across_vendors():
    a = Vendor.objects.create(name="A", invited_email="a@example.com")
    b = Vendor.objects.create(name="B", invited_email="b@example.com")
    make_submission(a, tax_ids=[{"type": "PAN", "value": "AAACA1234F"}, {"type": "GSTIN", "value": "27AAACA1234F1Z5"}])
    make_submission(b, tax_ids=[{"type": "PAN", "value": "BBBCB5678G"}])

    matches = Submission.objects.filter(tax_ids__contains=[{"type": "PAN", "value": "AAACA1234F"}]).exclude(vendor=b)
    assert list(matches.values_list("vendor", flat=True)) == [a.pk]


@pytest.mark.parametrize(
    "model",
    ["vendor", "submission", "checkresult", "decision", "document", "emaillog",
     "accesstoken", "resubmissionrequest", "auditevent"],
)
def test_admin_changelists_load(admin_client, vendor, model):
    make_submission(vendor)
    response = admin_client.get(f"/admin/onboarding/{model}/")
    assert response.status_code == 200


def test_access_token_hash_is_unique(vendor):
    expires = timezone.now() + timedelta(days=7)
    AccessToken.objects.create(vendor=vendor, purpose=AccessToken.Purpose.FORM, token_hash="a" * 64, expires_at=expires)
    with pytest.raises(IntegrityError), transaction.atomic():
        AccessToken.objects.create(vendor=vendor, purpose=AccessToken.Purpose.STATUS, token_hash="a" * 64, expires_at=expires)
