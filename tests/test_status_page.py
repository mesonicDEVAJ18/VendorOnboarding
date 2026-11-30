"""Issue 2.8: the vendor status page: live from the invite, Refresh reads the inbox, no leaks."""

import pytest

from onboarding import access, pipeline, samples
from onboarding.models import Document, Submission, Vendor
from onboarding.rules import engine

PDF = b"%PDF status"


@pytest.fixture
def status_path(vendor, fake_gmail):
    return access.issue(vendor, access.Purpose.STATUS).path


def submit(vendor, **overrides):
    values = {**samples.india_company(**overrides), "contact_email": vendor.invited_email}
    submission = pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")
    engine.run(submission, trigger="form")
    return submission


def page(client, path):
    response = client.get(path)
    assert response.status_code == 200
    return response.content.decode()


def test_live_from_the_invite(client, vendor, status_path):
    html = page(client, status_path)
    assert "Waiting for your details and documents." in html
    assert html.count("Waiting for your form.") == 5  # every stage with checks; risk has none yet
    assert '<span class="rail__counter">1/6</span>' in html and '<span class="rail__name">Risk</span>' in html
    assert "rail__step--decision" in html and "Decided once your details and documents are in." in html
    assert "is-reached" not in html  # nothing has run yet: the line is empty
    assert "0 documents received" in html


def test_rail_fills_and_ends_in_the_decision_pill(client, vendor, status_path):
    for name in samples.INDIA_DOCUMENTS:
        Document.objects.create(vendor=vendor, doc_type=name.split("_")[0], filename=name,
                                gmail_message_id="m", gmail_attachment_id=name)
    submit(vendor)
    html = page(client, status_path)
    assert html.count("is-reached") == 7 and html.count("is-linked") == 6
    assert "rail__step--decided" in html and 'class="pill pill--approved"' in html
    assert "data-step-link" not in html and "<script" not in html  # static: no links, no script


def test_after_the_form_the_document_stages_wait(client, vendor, status_path):
    submit(vendor)
    html = page(client, status_path)
    assert "Details in. Waiting for your documents." in html
    assert "Runs when your documents arrive." in html
    assert "Verification run 1 · Form submitted" in html and "Passed." in html


def test_refresh_reads_this_vendors_mail_and_reruns(client, vendor, status_path, fake_gmail):
    submit(vendor)
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}",
                       attachments={n: PDF for n in samples.INDIA_DOCUMENTS})
    response = client.post(status_path)
    assert response.status_code == 302 and response["Location"] == status_path
    html = page(client, status_path)
    assert "New email received. Every stage ran again." in html
    assert "Approved. Every check passed." in html
    assert "3 documents received" in html and "BANK_acme_cheque.pdf" in html
    assert "Verification run 2 · Documents received" in html
    vendor.refresh_from_db()
    assert vendor.status == Vendor.Status.APPROVED


def test_refresh_is_throttled(client, vendor, status_path, fake_gmail):
    client.post(status_path)
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}", attachments={"PAN_a.pdf": PDF})
    client.post(status_path)
    assert not Document.objects.exists()  # second poll within 30 s was skipped


def test_refresh_survives_gmail_failure(client, vendor, status_path, fake_gmail):
    fake_gmail.fail.add("list")
    client.post(status_path)
    assert "check for new email just now" in page(client, status_path)


def test_fix_items_are_shown_with_their_reason(client, vendor, status_path):
    Document.objects.create(vendor=vendor, doc_type="PAN", filename="PAN_a.pdf", gmail_message_id="m",
                            gmail_attachment_id="a")
    submit(vendor, phone="98765")
    html = page(client, status_path)
    assert "A few things need fixing." in html and "2 items to fix." in html
    assert "international format" in html  # FORMAT_PHONE
    assert "Send by replying to our email" in html  # COMPLETE_DOCUMENTS


def test_review_reasons_stay_internal(client, vendor, status_path):
    for name in samples.INDIA_DOCUMENTS:
        Document.objects.create(vendor=vendor, doc_type=name.split("_")[0], filename=name,
                                gmail_message_id="m", gmail_attachment_id=name)
    submit(vendor, account_holder_name="Rahul Sharma")
    html = page(client, status_path)
    assert "Our team is checking a few details." in html and "Checked." in html
    assert "Rahul" not in html and "holder" not in html.lower() and "CROSS_" not in html
    assert "rail__step--review" not in html and "rail__step--checked" in html  # no red node names the stage


def test_rejected_vendor_sees_no_detail(client, vendor, status_path):
    submit(vendor, phone="98765")
    Vendor.objects.filter(pk=vendor.pk).update(status=Vendor.Status.REJECTED)
    html = page(client, status_path)
    assert "international format" not in html and "We can&#x27;t onboard this vendor" in html


def test_page_never_polls_and_has_no_team_links(client, vendor, status_path):
    html = page(client, status_path)
    assert "<script" not in html and "http-equiv=\"refresh\"" not in html.lower()
    assert "/admin/" not in html and "Tracker" not in html


def test_held_documents_are_not_listed(client, vendor, status_path):
    Document.objects.create(vendor=vendor, doc_type="PAN", filename="PAN_secret.pdf", gmail_message_id="m",
                            gmail_attachment_id="a", held=True)
    assert "PAN_secret.pdf" not in page(client, status_path)


def test_form_link_cannot_open_the_status_page(client, vendor):
    form = access.issue(vendor, access.Purpose.FORM)
    assert client.get(f"/v/status/{form.raw}/").status_code == 404
