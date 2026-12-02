"""Issue 8.3 (#94): what each check read, stored with its result, and evidence with readable labels."""

import pytest
from django.urls import reverse

from onboarding import fixture_vendors, runs, samples
from onboarding.models import CheckResult, Submission
from onboarding.rules import engine, evidence
from onboarding.rules.evidence import resolve
from tests.test_checks import run
from tests.test_document_checks import IN_DOCS, india
from tests.test_document_checks import run as run_with_intake

TAX_TYPES = {"PAN", "GSTIN", "TAX_ID"}
SUBMISSION_FIELDS = {f.name for f in Submission._meta.get_fields()}


def valid_name(name: str) -> bool:
    if name.startswith("tax_ids."):
        return name.removeprefix("tax_ids.") in TAX_TYPES
    if name.startswith("vendor."):
        return name.removeprefix("vendor.") in {"invited_email", "reference"}
    return name == "holds" or name in SUBMISSION_FIELDS


def test_every_check_declares_what_it_reads():
    for c in engine.REGISTRY:
        assert c.reads or c.documents or c.database, c.code
        if not callable(c.reads):
            assert all(valid_name(n) for n in c.reads), c.code
        assert c.documents == "*" or set(c.documents) <= {"PAN", "GST", "BANK", "MSME", "INSURANCE", "TRC"}, c.code
        assert set(c.lists) <= {"ifsc", "ofac"}, c.code
    assert engine.get_check("RISK_DUPLICATE_BANK").database and engine.get_check("RISK_SANCTIONS").lists == ("ofac",)


def test_inputs_are_stored_with_each_result(vendor):
    results = run(vendor, samples.india_company())
    assert results["FORMAT_PAN"].inputs == {"fields": {"tax_ids.PAN": samples.ACME_PAN}}
    complete = results["COMPLETE_FIELDS"].inputs["fields"]
    assert complete["legal_name"] == "Acme Technologies Pvt Ltd" and complete["tax_ids.GSTIN"] == samples.ACME_GSTIN
    assert {"gst_registered", "gst_declaration"} <= set(complete)
    bank = results["FORMAT_BANK_ID"].inputs
    assert bank["fields"]["bank_id_type"] == "ifsc" and bank["lists"]["ifsc"].startswith("RBI IFSC")
    assert results["RISK_SANCTIONS"].inputs["lists"]["ofac"].startswith("OFAC SDN")
    assert results["DOC_IDS_MATCH"].inputs["lists"]["ifsc"]  # the MICR comparison's list version
    assert results["RISK_DUPLICATE_BANK"].inputs["database"].startswith("The latest version of every other")
    sender = results["INTAKE_SENDER"].inputs
    assert sender["fields"]["vendor.invited_email"] == vendor.invited_email and sender["fields"]["holds"] == []
    assert {d["type"] for d in sender["documents"]} == {"PAN", "GST", "BANK"}


def test_inputs_record_how_each_document_was_read(vendor, fake_gmail):
    results = run_with_intake(vendor, fake_gmail, india(), samples.document_files(india(), IN_DOCS))
    documents = results["DOC_IDS_MATCH"].inputs["documents"]
    assert [d["type"] for d in documents] == ["PAN", "GST", "BANK"]
    pan = documents[0]
    assert pan["filename"] == "PAN_a.pdf" and len(pan["sha256"]) == 64 and pan["format"] == "pdf"
    assert pan["reading"]["status"] == "read" and pan["reading"]["source"] == "text_layer"
    assert pan["reading"]["engine"].startswith("pypdf")
    line = runs.document_line(pan)
    assert line.startswith("PAN_a.pdf · read from the PDF text layer (pypdf") and "sha256 " in line


@pytest.fixture
def loaded(db, settings, fake_gmail, django_capture_on_commit_callbacks):
    settings.SITE_URL = "https://onboarding.example"
    with django_capture_on_commit_callbacks(execute=True):
        fixture_vendors.load()


def test_every_evidence_key_has_a_readable_label(loaded):
    unlabelled = set()
    for result in CheckResult.objects.all():
        for key in result.evidence:
            if not resolve(key)[1]:
                unlabelled.add(f"{result.code}.{key}")
        for name in result.inputs.get("fields", {}):
            if not resolve(name)[1]:
                unlabelled.add(f"{result.code} reads {name}")
    assert not unlabelled, f"add labels to onboarding/rules/evidence.py: {sorted(unlabelled)}"


def test_labels_and_patterns():
    assert evidence.label("pan_in_gstin") == "PAN inside the GSTIN"
    assert evidence.label("bank_account_before") == "Bank account (earlier runs)"
    assert evidence.label("pan_other_vendors") == "PAN: other vendors"
    assert evidence.label("legal_name_matched") == "Legal name: SDN entry matched"
    assert evidence.label("tax_ids.GSTIN") == "GSTIN" and evidence.label("INSURANCE") == "Insurance certificate"
    assert evidence.label("GST_acme.pdf") == "GST_acme.pdf"
    assert resolve("something_new") == ("Something new", False)
    assert evidence.shown({"PAN": "OCR not available", "OFAC SDN 2026-11-30": "x"}) == \
        "PAN card: OCR not available; OFAC SDN 2026-11-30: x"


def test_the_step_through_shows_what_each_check_read(vendor, reviewer_client):
    run(vendor, samples.india_company())
    html = reviewer_client.get(reverse("step_through", args=[vendor.reference, 1]) + "?stage=2").content.decode()
    assert '<summary class="label">What it read · 1</summary>' in html  # FORMAT_PAN reads the PAN
    assert f"<dt>PAN</dt><dd class=\"mono\">{samples.ACME_PAN}</dd>" in html
    assert "<dt>RBI IFSC list</dt>" in html
    assert "Compared with" in html  # stage 5's database comparisons
