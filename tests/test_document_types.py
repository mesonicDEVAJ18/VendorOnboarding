"""Vendors name their documents' types on the status page; a changed type re-runs every stage."""

import pytest

from onboarding import access, intake, pipeline, samples
from onboarding.models import AuditEvent, Document, Submission, Vendor
from onboarding.rules import engine

PDF = b"%PDF-1.4 document types test "


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = "https://onboarding.example"
    return fake_gmail


@pytest.fixture
def capture(django_capture_on_commit_callbacks):
    return django_capture_on_commit_callbacks


@pytest.fixture
def status(vendor):
    return access.issue(vendor, access.Purpose.STATUS).path


def submit_form(vendor, capture):
    values = {**samples.india_company(), "contact_email": vendor.invited_email}
    with capture(execute=True):
        submission = pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")
        engine.run(submission, trigger="form")


def email(vendor, site, capture, *names, sender=None):
    site.deliver(sender=sender or vendor.invited_email, subject=f"Re: {vendor.reference}",
                 attachments={name: PDF + name.encode() for name in names})
    with capture(execute=True):
        intake.poll(throttle=False)
    vendor.refresh_from_db()


@pytest.fixture
def unnamed_gst(vendor, site, capture):
    """Form in; PAN and BANK named, the GST certificate sent as scan001.pdf."""
    submit_form(vendor, capture)
    email(vendor, site, capture, "acme_PAN.pdf", "Bank letter.pdf", "scan001.pdf")
    assert vendor.status == Vendor.Status.ACTION_NEEDED
    return vendor


def doc(vendor, filename):
    return Document.objects.get(vendor=vendor, filename=filename)


def test_status_page_offers_the_packs_types(client, unnamed_gst, status):
    html = client.get(status).content.decode()
    scan = doc(unnamed_gst, "scan001.pdf")
    assert "We couldn't tell what 1 file is. Choose its type below." in html
    assert f'name="type-{scan.pk}"' in html and "Choose a type…" in html
    assert 'value="GST"' in html and 'value="MSME"' in html and 'value="TRC"' not in html  # India pack
    pan = doc(unnamed_gst, "acme_PAN.pdf")
    assert f'<option value="PAN" selected>' in html.split(f'name="type-{pan.pk}"')[1]
    assert f'action="{status}documents/"' in html


def test_assigning_a_type_reruns_every_stage(client, unnamed_gst, status, capture, site):
    scan = doc(unnamed_gst, "scan001.pdf")
    versions = unnamed_gst.submissions.count()
    with capture(execute=True):
        response = client.post(f"{status}documents/", {f"type-{scan.pk}": "GST"})
    assert response.status_code == 302 and response.url == status

    scan.refresh_from_db()
    assert scan.doc_type == "GST"
    event = AuditEvent.objects.get(action="document.type_assigned")
    assert event.actor_type == "vendor" and event.vendor == unnamed_gst
    assert event.before == {"doc_type": "UNKNOWN"} and event.after["doc_type"] == "GST"

    latest = pipeline.latest_submission(unnamed_gst)
    assert unnamed_gst.submissions.count() == versions + 1
    assert latest.kind == Submission.Kind.DOCUMENTS and latest.changed_fields == ["documents.GST"]
    assert latest.check_results.count() == len(engine.REGISTRY)
    unnamed_gst.refresh_from_db()
    assert unnamed_gst.status == Vendor.Status.APPROVED
    assert "Document types saved. Every stage ran again." in client.get(status).content.decode()


def test_only_own_usable_documents_and_listed_types_change(client, unnamed_gst, status, site, capture, db):
    other = Vendor.objects.create(name="Other", invited_email="x@other.example")
    theirs = Document.objects.create(vendor=other, doc_type="UNKNOWN", filename="x.pdf",
                                     gmail_message_id="m", gmail_attachment_id="a")
    email(unnamed_gst, site, capture, "GST_from_someone.pdf", sender="someone@else.example")
    held = doc(unnamed_gst, "GST_from_someone.pdf")
    scan = doc(unnamed_gst, "scan001.pdf")
    versions = unnamed_gst.submissions.count()

    client.post(f"{status}documents/", {f"type-{theirs.pk}": "PAN", f"type-{held.pk}": "PAN",
                                        f"type-{scan.pk}": "UNKNOWN", "type-x": "PAN"})
    for document in (theirs, held, scan):
        before = document.doc_type
        document.refresh_from_db()
        assert document.doc_type == before
    client.post(f"{status}documents/", {f"type-{scan.pk}": "TRC"})  # not in the India pack
    scan.refresh_from_db()
    assert scan.doc_type == "UNKNOWN" and unnamed_gst.submissions.count() == versions
    assert not AuditEvent.objects.filter(action="document.type_assigned").exists()


def test_before_the_form_the_type_waits(client, vendor, status, site, capture):
    email(vendor, site, capture, "scan001.pdf")
    scan = doc(vendor, "scan001.pdf")
    html = client.get(status).content.decode()
    assert 'value="TRC"' in html and 'value="PAN"' in html  # no country yet: every type
    client.post(f"{status}documents/", {f"type-{scan.pk}": "PAN"})
    scan.refresh_from_db()
    assert scan.doc_type == "PAN" and not vendor.submissions.exists()
    html = client.get(status).content.decode()
    assert "Document types saved. Every check runs again once everything on your list is in." in html
    assert "What we're waiting for" in html and "Your details, on the onboarding form" in html


def test_finished_onboarding_shows_no_picker(client, unnamed_gst, status, capture):
    scan = doc(unnamed_gst, "scan001.pdf")
    with capture(execute=True):
        client.post(f"{status}documents/", {f"type-{scan.pk}": "GST"})
    html = client.get(status).content.decode()
    assert f"type-{scan.pk}" not in html and "Save document types" not in html
    client.post(f"{status}documents/", {f"type-{scan.pk}": "BANK"})
    scan.refresh_from_db()
    assert scan.doc_type == "GST"
    assert "documents can&#x27;t change now" in client.get(status).content.decode()


def test_only_a_status_link_opens_it(client, vendor):
    form = access.issue(vendor, access.Purpose.FORM)
    assert client.post(f"/v/status/{form.raw}/documents/", {}).status_code == 404
    assert client.get(f"{access.issue(vendor, access.Purpose.STATUS).path}documents/").status_code == 405
