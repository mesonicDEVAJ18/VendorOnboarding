"""Issue 11.5: documents first, the form pre-filled from what the documents say."""

import re

import pytest
from django.urls import reverse

from onboarding import access, intake, prefill, samples
from onboarding.models import CheckResult, Submission, Vendor
from onboarding.vendor_forms import initial_from

VALUES = samples.india_company()


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = "https://onboarding.example"
    return fake_gmail


def send(fake_gmail, vendor, files):
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}", attachments=files)
    intake.poll(throttle=False)
    vendor.refresh_from_db()


def form_data(html: str) -> dict:
    """What the browser would post: every input, select and textarea as rendered."""
    data = {}
    for name, value in re.findall(r'<input[^>]*name="([^"]+)"[^>]*value="([^"]*)"', html):
        data[name] = value
    for name, body in re.findall(r'<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>', html, re.S):
        chosen = re.search(r'<option value="([^"]*)"[^>]*selected', body)
        data[name] = chosen.group(1) if chosen else ""
    for name, value in re.findall(r'<textarea[^>]*name="([^"]+)"[^>]*>(.*?)</textarea>', html, re.S):
        data[name] = value.strip()
    return {k: v.replace("&amp;", "&").replace("&#x27;", "'") for k, v in data.items()}


def complete(data: dict) -> dict:
    """Fill what documents never give: contact, registration number, currency."""
    return {**data, "contact_name": "Riya Mehta", "phone": "+91 98765 43210", "currency": "INR",
            "registration_number": VALUES["registration_number"]}


def test_documents_first_prefills_the_form_and_records_each_source(client, vendor, fake_gmail):
    link = access.issue(vendor, access.Purpose.FORM)
    send(fake_gmail, vendor, samples.document_files(VALUES, samples.INDIA_DOCUMENTS))
    assert vendor.status == Vendor.Status.INVITED  # documents alone never start a run
    html = client.get(link.path).content.decode()
    assert "From your GST certificate" in html and "From your bank document" in html
    assert 'value="Acme Technologies Pvt Ltd"' in html and f'value="{samples.ACME_GSTIN}"' in html
    shown = form_data(html)
    assert shown["pan"] == samples.ACME_PAN and shown["state_in"] == "Maharashtra"
    assert shown["account_number"] == shown["account_number_confirm"] == VALUES["account_number"]
    assert shown["bank_id_value"] == "HDFC0001234" and shown["entity_type"] == "company"

    response = client.post(link.path, complete(shown))
    assert response.status_code == 200
    vendor.refresh_from_db()
    submission = vendor.submissions.get()
    sources = submission.field_sources
    assert sources["legal_name"] == {"source": "document", "document": "GST"}
    assert sources["tax_ids.PAN"] == {"source": "document", "document": "GST"}
    assert sources["account_number"] == {"source": "document", "document": "BANK"}
    assert sources["contact_name"] == {"source": "typed"}
    assert vendor.status == Vendor.Status.APPROVED  # the form completed the expected list: one run
    ids = CheckResult.objects.get(submission=submission, code="DOC_IDS_MATCH")
    assert {r["prefilled"] for r in ids.evidence["matches"] if r["field"] == "tax_ids.PAN"} == {"GST"}
    assert "prove nothing on their own" in ids.internal_note


def test_form_first_and_documents_first_reach_the_same_run(db, client, fake_gmail):
    outcomes = []
    for n, order in enumerate(("form_first", "documents_first"), start=1):
        vendor = Vendor.objects.create(name="Acme", invited_email=f"{order}@acme.example")
        link = access.issue(vendor, access.Purpose.FORM)
        mine = samples.india_company(**samples.india_ids(n))  # each its own IDs: no duplicates
        files = samples.document_files(mine, samples.INDIA_DOCUMENTS, tag=order)
        values = {**initial_from(Submission(**{k: v for k, v in mine.items() if k != "contact_email"})),
                  "contact_name": VALUES["contact_name"]}
        if order == "documents_first":
            send(fake_gmail, vendor, files)
            client.post(link.path, values)
        else:
            client.post(link.path, values)
            send(fake_gmail, vendor, files)
        vendor.refresh_from_db()
        run = vendor.submissions.get()
        outcomes.append((vendor.status, run.version,
                         sorted(CheckResult.objects.filter(submission=run).values_list("code", "outcome"))))
    assert outcomes[0][0] == Vendor.Status.APPROVED
    assert outcomes[0] == outcomes[1]


def test_documents_that_disagree_leave_the_field_blank(vendor, fake_gmail):
    other = samples.india_company(tax_ids=[{"type": "PAN", "value": samples.OTHER_PAN}])
    send(fake_gmail, vendor, samples.document_files(other, ["PAN_a.pdf"])
         | samples.document_files(VALUES, ["GST_a.pdf", "BANK_a.pdf"]))
    found = prefill.suggestions(vendor)
    assert "pan" not in found  # the PAN card and the GSTIN disagree
    assert found["gstin"] == (samples.ACME_GSTIN, "GST") and found["legal_name"][0] == "Acme Technologies Pvt Ltd"


def test_only_values_that_pass_their_format_check(vendor, fake_gmail):
    files = {"BANK_a.pdf": samples.pdf_document(["IFSC: HDFC0001234", "A/C No: 12", "Account Holder: ACME"])}
    send(fake_gmail, vendor, files)
    found = prefill.suggestions(vendor)
    assert "account_number" not in found and found["bank_id_value"] == ("HDFC0001234", "BANK")


def test_an_edited_prefill_is_recorded_and_shown_to_the_reviewer(client, reviewer_client, vendor, fake_gmail):
    link = access.issue(vendor, access.Purpose.FORM)
    send(fake_gmail, vendor, samples.document_files(VALUES, samples.INDIA_DOCUMENTS))
    shown = form_data(client.get(link.path).content.decode())
    client.post(link.path, complete({**shown, "account_holder_name": "Rahul Sharma"}))
    vendor.refresh_from_db()
    submission = vendor.submissions.get()
    assert submission.field_sources["account_holder_name"] == {
        "source": "edited", "document": "BANK", "read": "ACME TECHNOLOGIES PRIVATE LIMITED"}
    assert vendor.status == Vendor.Status.UNDER_REVIEW  # the holder now differs from the company and the cheque
    html = reviewer_client.get(reverse("review_detail", args=[vendor.reference])).content.decode()
    assert "1 pre-filled value the vendor changed" in html
    assert "ACME TECHNOLOGIES PRIVATE LIMITED" in html and "Rahul Sharma" in html


def test_a_forged_prefill_token_counts_for_nothing(client, vendor, fake_gmail):
    link = access.issue(vendor, access.Purpose.FORM)
    data = complete(initial_from(Submission(**{k: v for k, v in VALUES.items() if k != "contact_email"})))
    client.post(link.path, {**data, "prefill": "forged"})
    sources = vendor.submissions.get().field_sources
    assert sources["legal_name"] == {"source": "typed"}


def test_corrections_mark_changed_fields_typed(vendor):
    from onboarding import pipeline

    values = {**VALUES, "contact_email": vendor.invited_email}
    first = pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor",
                                 sources={"legal_name": {"source": "document", "document": "GST"},
                                          "tax_ids.PAN": {"source": "document", "document": "GST"}})
    later = pipeline.new_version(vendor, kind=Submission.Kind.CORRECTION, actor="vendor", values={
        **values, "tax_ids": [{"type": "PAN", "value": samples.OTHER_PAN}, {"type": "GSTIN", "value": samples.ACME_GSTIN}]})
    assert later.field_sources["legal_name"] == first.field_sources["legal_name"]
    assert later.field_sources["tax_ids.PAN"] == {"source": "typed"}


def test_form_page_suggests_documents_first(client, vendor):
    html = client.get(access.issue(vendor, access.Purpose.FORM).path).content.decode()
    assert "We suggest you reply with your documents first" in html


def test_status_page_counts_the_fields_waiting(client, vendor, fake_gmail):
    status = access.issue(vendor, access.Purpose.STATUS)
    send(fake_gmail, vendor, samples.document_files(VALUES, samples.INDIA_DOCUMENTS))
    html = client.get(status.path).content.decode()
    assert re.search(r"\d+ form fields are filled in from your documents and waiting", html)


def test_invite_suggests_documents_first(db, fake_gmail):
    from onboarding import invites

    vendor, _ = invites.invite(name="Docs First", email="first@docs.example", language="en", actor=None)
    sent = fake_gmail.outbox(to="first@docs.example")[-1]
    assert "We suggest you reply with your documents first" in sent.text
