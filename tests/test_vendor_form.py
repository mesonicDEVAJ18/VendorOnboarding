"""Issue 2.3: the vendor onboarding form."""

import re
from datetime import date

import pytest

from onboarding import access
from onboarding.models import AccessToken, AuditEvent, EmailLog, Submission, Vendor

SITE = "https://onboarding.example"

INDIA = {
    "legal_name": "Acme Technologies Private Limited",
    "trade_name": "Acme",
    "entity_type": "company",
    "registration_number": "u72900mh2015ptc123456",
    "country": "IN",
    "state_in": "Maharashtra",
    "state_region": "ignored for India",
    "address": "12 Lake Road\nPowai, Mumbai",
    "postal_code": "400076",
    "contact_name": "Riya Mehta",
    "phone": "+91 98765 43210",
    "contact_email": "attacker@evil.example",
    "pan": "abcde 1234 c",
    "gstin": "27abcde1234c1z5",
    "tax_id": "ignored",
    "bank_country": "IN",
    "account_holder_name": "ACME TECHNOLOGIES PRIVATE LIMITED",
    "currency": "inr",
    "account_number": "50100123456789",
    "account_number_confirm": "50100123456789",
    "bank_id_type": "ifsc",
    "bank_id_value": "hdfc0001234",
    "insurance_expiry": "2027-03-31",
    "trc_expiry": "2027-01-01",
}


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


@pytest.fixture
def form_link(vendor):
    return access.issue(vendor, access.Purpose.FORM)


def test_form_shows_the_invited_email_locked(client, vendor, form_link):
    response = client.get(form_link.path)
    assert response.status_code == 200
    html = response.content.decode()
    assert f'value="{vendor.invited_email}" readonly' in html
    assert vendor.reference in html and "English letters" in html
    assert response["Referrer-Policy"] == "same-origin" and "no-cache" in response["Cache-Control"]


def test_submit_stores_version_1_and_spends_the_link(client, vendor, form_link, site):
    response = client.post(form_link.path, INDIA)
    assert response.status_code == 200
    html = response.content.decode()
    assert "Details received" in html and "PAN_acme.pdf" in html

    submission = Submission.objects.get()
    assert (submission.version, submission.kind) == (1, Submission.Kind.INITIAL)
    assert submission.contact_email == vendor.invited_email  # never the posted one
    assert submission.tax_ids == [{"type": "PAN", "value": "ABCDE1234C"}, {"type": "GSTIN", "value": "27ABCDE1234C1Z5"}]
    assert submission.state_region == "Maharashtra"
    assert submission.bank_id_value == "HDFC0001234" and submission.currency == "INR"
    assert submission.registration_number == "U72900MH2015PTC123456"
    assert submission.insurance_expiry == date(2027, 3, 31) and submission.trc_expiry is None
    assert "legal_name" in submission.changed_fields and "trade_name" in submission.changed_fields

    vendor.refresh_from_db()
    assert vendor.status == Vendor.Status.SUBMITTED
    assert AccessToken.objects.get(pk=form_link.token.pk).used_at is not None
    actions = set(AuditEvent.objects.filter(vendor=vendor).values_list("action", flat=True))
    assert {"submission.created", "access_token.used", "vendor.status_changed"} <= actions
    assert AuditEvent.objects.get(action="submission.created").actor_type == "vendor"


def test_confirmation_lists_documents_and_carries_the_status_link(client, vendor, form_link, site):
    html = client.post(form_link.path, INDIA).content.decode()
    [message] = site.outbox()
    assert message.to == [vendor.invited_email]
    assert message.subject == f"{vendor.reference} · Details received: now send your documents"
    for prefix in ["PAN", "GST", "BANK", "MSME", "INSURANCE"]:
        assert f"- {prefix}:" in message.text
    status_path = re.search(re.escape(SITE) + r"(/v/status/[^\s]+/)", message.text).group(1)
    assert f'href="{status_path}"' in html
    assert access.resolve(status_path.split("/")[3], access.Purpose.STATUS).vendor == vendor
    assert EmailLog.objects.get(kind=EmailLog.Kind.FORM_RECEIVED).status == EmailLog.Status.SENT


def test_generic_pack_stores_the_national_tax_id(client, vendor, form_link, site):
    data = {**INDIA, "country": "DE", "state_region": "Berlin", "tax_id": "de 123456789",
            "bank_country": "DE", "bank_id_type": "swift", "bank_id_value": "deutdeff"}
    client.post(form_link.path, data)
    submission = Submission.objects.get()
    assert submission.tax_ids == [{"type": "TAX_ID", "value": "DE123456789"}]
    assert submission.state_region == "Berlin"
    assert submission.trc_expiry == date(2027, 1, 1) and submission.insurance_expiry is None
    [message] = site.outbox()
    assert "- TRC:" in message.text and "- PAN:" not in message.text


def test_not_gst_registered_drops_the_gstin(client, vendor, form_link):
    client.post(form_link.path, {**INDIA, "not_gst_registered": "on", "gst_declaration": "on"})
    submission = Submission.objects.get()
    assert submission.tax_ids == [{"type": "PAN", "value": "ABCDE1234C"}]
    assert not submission.gst_registered and submission.gst_declaration


def test_incomplete_form_is_still_accepted(client, vendor, form_link):
    """Completeness is a stage-1 check, so a blank form is stored and judged by the pipeline."""
    response = client.post(form_link.path, {"country": "IN"})
    assert response.status_code == 200
    submission = Submission.objects.get()
    assert submission.legal_name == "" and submission.tax_ids == []


def test_bad_date_is_shown_back(client, vendor, form_link):
    response = client.post(form_link.path, {**INDIA, "insurance_expiry": "31/31/2027"})
    assert response.status_code == 200
    assert "Some answers need another look" in response.content.decode()
    assert not Submission.objects.exists()


def test_link_works_once(client, vendor, form_link):
    client.post(form_link.path, INDIA)
    again = client.post(form_link.path, INDIA)
    assert again.status_code == 410
    assert "This link has done its job" in again.content.decode()
    assert Submission.objects.count() == 1


def test_second_form_link_cannot_add_another_initial_version(client, vendor, form_link):
    client.post(form_link.path, INDIA)
    Vendor.objects.filter(pk=vendor.pk).update(status=Vendor.Status.INVITED)
    second = access.issue(vendor, access.Purpose.FORM)
    response = client.post(second.path, INDIA)
    assert response.status_code == 410
    assert Submission.objects.count() == 1


def test_failed_confirmation_is_reported(client, vendor, form_link, site):
    site.fail.add("send")
    html = client.post(form_link.path, INDIA).content.decode()
    assert "couldn" in html and "Reply to the invite email" in html
    assert Submission.objects.count() == 1


def test_status_link_cannot_open_the_form(client, vendor):
    status = access.issue(vendor, access.Purpose.STATUS)
    assert client.get(f"/v/form/{status.raw}/").status_code == 404


def test_a_browser_post_passes_csrf(vendor, form_link):
    """Like a browser: CSRF enforced and an Origin header sent.

    Under ``Referrer-Policy: no-referrer`` browsers send ``Origin: null`` on form posts and
    Django rejects them ("Origin checking failed - null does not match any trusted origins").
    The page's policy must let the real origin through.
    """
    from django.test import Client

    browser = Client(enforce_csrf_checks=True)
    page = browser.get(form_link.path)
    assert page["Referrer-Policy"] not in ("no-referrer", "")
    token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page.content.decode()).group(1)
    origin = "http://testserver"  # the page's own origin, which same-origin lets the browser send

    assert browser.post(form_link.path, {**INDIA, "csrfmiddlewaretoken": token},
                        HTTP_ORIGIN="null").status_code == 403  # what no-referrer made browsers send
    response = browser.post(form_link.path, {**INDIA, "csrfmiddlewaretoken": token}, HTTP_ORIGIN=origin)
    assert response.status_code == 200 and "Details received" in response.content.decode()
    assert Submission.objects.filter(vendor=vendor).count() == 1


@pytest.mark.parametrize("field", ["legal_name", "trade_name", "account_holder_name"])
def test_names_in_another_script_are_refused_in_the_vendors_language(client, vendor, form_link, field):
    """#89: a name in Devanagari normalises to nothing, so it could never be matched or screened."""
    vendor.language = "hi"
    vendor.save(update_fields=["language"])
    response = client.post(form_link.path, {**INDIA, field: "एक्मे टेक्नोलॉजीज"})
    assert response.status_code == 200
    assert "केवल अंग्रेज़ी अक्षर A–Z" in response.content.decode()
    assert not Submission.objects.filter(vendor=vendor).exists()
    assert AccessToken.objects.get(pk=form_link.token.pk).used_at is None
