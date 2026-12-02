"""Issue 2.7: approval email, archive (hashes only) and the record pack."""

import io
import json
import zipfile
from datetime import timedelta

import pytest
from django.urls import reverse

from onboarding import archive, intake, pipeline, samples
from onboarding.models import AuditEvent, Document, EmailLog, Submission, Vendor
from onboarding.rules import engine

PDF = b"%PDF-1.4 approval test "


@pytest.fixture
def approved(vendor, fake_gmail, django_capture_on_commit_callbacks):
    """A vendor taken through form + emailed documents to Approved, with on-commit handlers run."""
    values = {**samples.india_company(), "contact_email": vendor.invited_email}
    with django_capture_on_commit_callbacks(execute=True):
        submission = pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")
        engine.run(submission, trigger="form")
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}",
                       attachments={name: PDF + name.encode() for name in samples.INDIA_DOCUMENTS})
    with django_capture_on_commit_callbacks(execute=True):
        intake.poll(throttle=False)
    vendor.refresh_from_db()
    return vendor


def test_approval_email_and_archive(approved, fake_gmail):
    assert approved.status == Vendor.Status.APPROVED
    [mail] = [m for m in fake_gmail.outbox() if "Approved" in m.subject]
    assert mail.subject == f"{approved.reference} · Approved"
    assert mail.to == [approved.invited_email]
    assert "Every check passed" in mail.text and "/v/status/" in mail.text
    assert EmailLog.objects.get(kind=EmailLog.Kind.APPROVAL).status == EmailLog.Status.SENT

    documents = Document.objects.filter(vendor=approved)
    assert documents.count() == 3 and all(d.archived_at for d in documents)
    assert AuditEvent.objects.filter(action="document.archived").count() == 3
    assert AuditEvent.objects.get(action="vendor.archived").after == {
        "archived": 3, "failed": 0, "storage": "hashes only",
    }


def test_warnings_are_attached_to_the_approval(vendor, fake_gmail, clock, django_capture_on_commit_callbacks):
    expiry = clock.now().date() + timedelta(days=12)
    values = {**samples.india_company(insurance_expiry=expiry), "contact_email": vendor.invited_email}
    for name in (*samples.INDIA_DOCUMENTS, "INSURANCE_policy.pdf"):
        Document.objects.create(vendor=vendor, doc_type=name.split("_")[0], filename=name,
                                gmail_message_id="m1", gmail_attachment_id=name, sha256="")
        fake_gmail.attachments[("m1", name)] = b"x"
    with django_capture_on_commit_callbacks(execute=True):
        submission = pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")
        engine.run(submission, trigger="test")
    [mail] = fake_gmail.outbox()
    assert "Worth knowing:" in mail.text and "expires on" in mail.text and "remind you to renew" in mail.text


def test_changed_file_is_not_archived(approved, fake_gmail):
    Document.objects.filter(vendor=approved).update(archived_at=None)
    doc = Document.objects.filter(vendor=approved).first()
    fake_gmail.attachments[(doc.gmail_message_id, doc.gmail_attachment_id)] = b"tampered"
    result = archive.finalise(approved)
    assert len(result.archived) == 2 and [d.pk for d, _ in result.failed] == [doc.pk]
    doc.refresh_from_db()
    assert doc.archived_at is None
    assert "SHA-256 changed" in AuditEvent.objects.get(action="document.archive_failed").after["error"]


def test_gmail_failure_leaves_documents_to_retry(approved, fake_gmail):
    Document.objects.filter(vendor=approved).update(archived_at=None)
    saved = dict(fake_gmail.attachments)
    fake_gmail.attachments.clear()
    assert not archive.finalise(approved).complete
    fake_gmail.attachments.update(saved)
    assert archive.finalise(approved).complete


def test_record_pack(approved, reviewer_client, reviewer, fake_gmail):
    response = reviewer_client.get(reverse("record_pack", args=[approved.reference]))
    assert response.status_code == 200 and response["Content-Type"] == "application/zip"
    assert f"{approved.reference}-record-pack.zip" in response["Content-Disposition"]

    pack = zipfile.ZipFile(io.BytesIO(response.content))
    names = pack.namelist()
    assert "manifest.json" in names and "README.txt" in names
    assert sum(n.startswith("files/") for n in names) == 3
    data = json.loads(pack.read("manifest.json"))
    assert data["vendor"]["reference"] == approved.reference
    assert [s["version"] for s in data["submissions"]] == [1, 2]
    assert data["submissions"][1]["check_results"] and data["decisions"][0]["status"] == "approved"
    assert all(d["included"] and len(d["sha256"]) == 64 for d in data["documents"])
    assert any(e["action"] == "decision.made" for e in data["audit_trail"])
    raw = pack.read("manifest.json").decode()
    assert "token_hash" not in raw and "password" not in raw
    # Every verification run in full (#97), in the manifest and as its own file.
    assert [r["run"]["version"] for r in data["runs"]] == [1, 2]
    assert {"runs/run-1.json", "runs/run-2.json"} <= set(names)
    run2 = json.loads(pack.read("runs/run-2.json"))
    assert run2["decision"]["status"] == "approved" and run2["checks"][0]["rule"]
    assert "runs/run-N.json" in pack.read("README.txt").decode()

    event = AuditEvent.objects.get(action="vendor.record_pack_downloaded")
    assert event.actor_user == reviewer and event.after == {"files": 3, "documents": 3}


def test_record_pack_lists_files_gmail_no_longer_has(approved, reviewer_client, fake_gmail):
    fake_gmail.attachments.clear()
    response = reviewer_client.get(reverse("record_pack", args=[approved.reference]))
    pack = zipfile.ZipFile(io.BytesIO(response.content))
    data = json.loads(pack.read("manifest.json"))
    assert not any(n.startswith("files/") for n in pack.namelist())
    assert all(not d["included"] and "Not retrievable" in d["reason"] for d in data["documents"])


def test_record_pack_needs_a_team_member(client, vendor):
    response = client.get(reverse("record_pack", args=[vendor.reference]))
    assert response.status_code == 302 and response["Location"].startswith(reverse("login"))
