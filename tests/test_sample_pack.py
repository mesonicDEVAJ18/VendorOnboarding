"""The home page's sample data: the zip downloads, and each scenario ends as its README says."""

import io
import re
import zipfile

import pytest
from django.urls import reverse

from onboarding import sample_pack
from onboarding.models import CheckResult, Outcome, Vendor

from .lists import install_gst, registry_entries

SITE = "https://onboarding.example"


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


def link(message, kind):
    match = re.search(re.escape(SITE) + rf"(/v/{kind}/[^\s\"<]+/)", message.text)
    assert match, message.text
    return match.group(1)


def form_post(values):
    tax = {t["type"]: t["value"] for t in values["tax_ids"]}
    return {
        "legal_name": values["legal_name"], "trade_name": values["trade_name"], "entity_type": "company",
        "registration_number": values["registration_number"], "country": "IN", "state_in": values["state_region"],
        "address": values["address"], "postal_code": values["postal_code"], "contact_name": values["contact_name"],
        "phone": values["phone"], "pan": tax["PAN"], "gstin": tax["GSTIN"], "bank_country": "IN",
        "account_holder_name": values["account_holder_name"], "currency": values["currency"],
        "account_number": values["account_number"], "account_number_confirm": values["account_number"],
        "bank_id_type": "ifsc", "bank_id_value": values["bank_id_value"],
    }


def test_home_links_the_sample_data_and_its_steps(client, db):
    html = client.get("/").content.decode()
    assert f'href="{reverse("sample_data")}"' in html and "Download sample data" in html
    assert "Review queue" in html and "edge1_pan_mismatch/" in html  # the steps, for visitors too


def test_home_puts_the_sample_data_at_the_top(reviewer_client, db):
    from django.test import Client

    html = Client().get("/").content.decode()  # signed out
    hero = html.split('id="try-it"')[0]  # everything above the Try it section
    assert f'href="{reverse("sample_data")}"' in hero and 'href="#try-it"' in hero  # the art card + hero link
    html = reviewer_client.get("/").content.decode()
    assert 'href="#try-it">Try it with sample data' in html.split('id="try-it"')[0]


def test_download_is_a_zip_with_new_ids_each_time(client, db):
    response = client.get(reverse("sample_data"))
    assert response.status_code == 200 and response["Content-Type"] == "application/zip"
    assert response["Content-Disposition"].startswith('attachment; filename="vendor-sample-data-')
    assert response["Cache-Control"] == "no-store"
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert names == ["README.txt", *(f"{folder}/{prefix}_{who}.pdf" for folder, who in
                                     (("happy", "SampleTraders"), ("edge1_pan_mismatch", "Kestrel"))
                                     for prefix in ("PAN_card", "GST_certificate", "BANK_cancelled_cheque"))]
    assert client.post(reverse("sample_data")).status_code == 405
    # Two downloads, two vendors' worth of IDs.
    assert sample_pack.readme(100) != sample_pack.readme(101)


def test_readme_lists_every_value_to_type():
    text = sample_pack.readme(100)
    for _folder, _title, _expected, values in sample_pack.scenarios(100):
        for value in (values["legal_name"], values["account_number"], values["bank_id_value"], values["phone"],
                      *(t["value"] for t in values["tax_ids"])):
            assert value in text


@pytest.mark.parametrize("folder, status", [
    ("happy", Vendor.Status.APPROVED),
    ("edge1_pan_mismatch", Vendor.Status.UNDER_REVIEW),
])
def test_each_scenario_ends_as_the_readme_says(folder, status, client, team_admin, site,
                                               django_capture_on_commit_callbacks):
    name, data = sample_pack.build(n=500)
    archive = zipfile.ZipFile(io.BytesIO(data))
    values = next(v for f, _t, _e, v in sample_pack.scenarios(500) if f == folder)
    install_gst(registry_entries([values]))  # the committed registry lists every sample GSTIN (#99)
    files = {n.split("/", 1)[1]: archive.read(n) for n in archive.namelist() if n.startswith(f"{folder}/")}

    with django_capture_on_commit_callbacks(execute=True):
        client.force_login(team_admin)
        client.post(reverse("invite_vendor"), {"name": values["legal_name"], "email": "try@vendor.example",
                                               "language": "en"})
    [invite] = site.outbox()
    vendor = Vendor.objects.get()
    with django_capture_on_commit_callbacks(execute=True):
        client.post(link(invite, "form"), form_post(values))
    site.deliver(sender="try@vendor.example", subject=f"Re: {invite.subject}", attachments=files)
    with django_capture_on_commit_callbacks(execute=True):
        client.post(link(invite, "status"))
    vendor.refresh_from_db()
    assert vendor.status == status
    registry = CheckResult.objects.get(submission__vendor=vendor, code="CROSS_GSTIN_REGISTRY")
    assert registry.outcome == Outcome.PASS and registry.evidence["registry_status"] == "Active"


@pytest.mark.parametrize("folder", ["happy", "edge1_pan_mismatch"])
def test_styled_documents_read_like_the_plain_ones(folder):
    """The PAN card, GST certificate and cheque look real, but read exactly as samples.document_lines."""
    from onboarding import sample_docs, samples
    from onboarding.intake import classify
    from onboarding.reader import read

    values = next(v for f, _t, _e, v in sample_pack.scenarios(500) if f == folder)
    styled = sample_docs.files(values, tag=f"sample-500-{folder}")
    plain = samples.document_files(values, ("PAN_x.pdf", "GST_x.pdf", "BANK_x.pdf"))
    assert [classify(name) for name in styled] == ["PAN", "GST", "BANK"]
    for (name, data), expected in zip(styled.items(), plain.values(), strict=True):
        got, want = read.read(data, "pdf"), read.read(expected, "pdf")
        assert got.is_read and got.type_read == want.type_read == classify(name)
        assert got.fields["labels"] == want.fields["labels"]
        assert got.fields["derived"] == want.fields["derived"]
        assert sorted(got.identifiers) == sorted(want.identifiers)
        assert got.metadata["producer"] == sample_docs.PRODUCER  # no editor name: DOC_METADATA stays quiet


def test_styled_documents_are_unique_per_download():
    values = sample_pack.scenarios(500)[0][3]
    from onboarding import sample_docs

    first, second = sample_docs.files(values, tag="a"), sample_docs.files(values, tag="b")
    assert all(first[name] != second[name] for name in first)
