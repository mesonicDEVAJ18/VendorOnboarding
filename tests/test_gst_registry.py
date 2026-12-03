"""Issue #99: GSTINs checked against a simulated GST registry (a CSV in the repo, imported as the
reference list ``gst``). Each outcome of CROSS_GSTIN_REGISTRY, the source, the seed, and the
committed file covering every GSTIN the fixtures and the sample data produce."""

from io import StringIO

import pytest
from django.core.management import call_command

from onboarding import fixture_vendors, reference, runs, sample_pack, samples
from onboarding.models import GstinEntry, Outcome, ReferenceList
from onboarding.reference import sources
from onboarding.rules import gst_registry

from .lists import clear_lists, gst_entry, install_gst
from .test_risk import india, make_vendor, results

K = ReferenceList.Kind
CODE = "CROSS_GSTIN_REGISTRY"
pytestmark = pytest.mark.django_db


def check(**values):
    return results(make_vendor(**india(40, **values)))[CODE]


def registered(**kwargs):
    return install_gst([gst_entry(india(40), **kwargs)])


def test_no_registry_imported_passes_with_a_note():
    result = check()
    assert result.outcome == Outcome.PASS
    assert "no GST registry imported" in result.internal_note and result.evidence["gst_registry"] is None


def test_an_active_gstin_under_the_declared_name_passes():
    version = registered()
    result = check()
    assert result.outcome == Outcome.PASS, result.internal_note
    assert result.evidence["gst_registry"] == version.label
    assert result.evidence["registry_status"] == "Active" and result.evidence["registry_legal_name"] == "Firm 40 Pvt Ltd"
    assert result.inputs["lists"] == {"gst": version.label}


def test_a_gstin_not_on_the_registry_is_a_fix_for_the_vendor():
    install_gst([gst_entry(india(41))])
    result = check()
    assert result.outcome == Outcome.FIX
    assert result.fields == ["tax_ids.GSTIN"]
    assert "couldn't find GSTIN" in result.vendor_message and "GST register" in result.vendor_message


@pytest.mark.parametrize("status", [gst_registry.CANCELLED, gst_registry.SUSPENDED])
def test_a_cancelled_or_suspended_gstin_goes_to_review(status):
    registered(status=status)
    result = check()
    assert result.outcome == Outcome.REVIEW
    assert status.lower() in result.internal_note and not result.vendor_message
    assert result.evidence["registry_status"] == status


def test_a_gstin_registered_to_another_name_goes_to_review_side_by_side():
    registered(legal_name="Nimbus Holdings Pvt Ltd", trade_name="Nimbus")
    result = check()
    assert result.outcome == Outcome.REVIEW and not result.vendor_message
    assert "registered to Nimbus Holdings Pvt Ltd" in result.internal_note
    view = runs.check_view(result)
    assert {"label": "Legal name", "left": "Firm 40 Pvt Ltd", "right": "Nimbus Holdings Pvt Ltd"} in view["comparisons"]
    assert (view["left_heading"], view["right_heading"]) == ("Declared", "GST registry")


@pytest.mark.parametrize("legal, trade", [
    ("FIRM 40 PRIVATE LIMITED", ""),  # suffixes normalised
    ("Firm Forty Holdings Ltd", "Firm 40"),  # the declared legal name matches the registry's trade name
])
def test_names_match_after_normalising_or_through_the_trade_name(legal, trade):
    registered(legal_name=legal, trade_name=trade)
    assert check().outcome == Outcome.PASS


def test_not_applicable_without_a_gstin_or_outside_india():
    registered()
    assert check(gst_registered=False, gst_declaration=True,
                 tax_ids=[india(40)["tax_ids"][0]]).outcome == Outcome.NA
    assert check(tax_ids=[india(40)["tax_ids"][0], {"type": "GSTIN", "value": "27AAACF1040A1Z0"}]).outcome == Outcome.NA
    german = results(make_vendor(**samples.german_gmbh()))[CODE]
    assert german.outcome == Outcome.NA


# --- The list: source, seed, the committed file ------------------------------------------

REPO_GST = sources.gst  # the shipped source, taken before conftest stubs it for each test


@pytest.fixture
def repo_source(monkeypatch):
    monkeypatch.setattr(sources, "gst", REPO_GST)


def test_the_source_reads_the_repo_file_and_is_unchanged_until_it_changes():
    release = REPO_GST(None)
    assert release.source == "repo: onboarding/rules/data/gst_registry.csv"
    assert release.published_on == gst_registry.COMPILED
    assert REPO_GST(ReferenceList(kind=K.GST, source_version=release.source_version)) is None
    assert REPO_GST(ReferenceList(kind=K.GST, source_version="older")) is not None


def test_seed_imports_the_registry_once_and_the_lookup_reads_it(repo_source):
    clear_lists(K.GST)
    result = reference.seed()
    assert result.done[K.GST].startswith("imported GST registry (simulated) 2026-12-03"), result.done
    version = reference.current(K.GST)
    assert version.rows == GstinEntry.objects.filter(list=version).count() > 17_000
    assert reference.seed().done[K.GST].startswith("kept")
    assert reference.refresh(K.GST).startswith("unchanged")
    entry = reference.snapshot().gstin(samples.ACME_GSTIN)
    assert (entry.legal_name, entry.status, entry.state) == ("Acme Technologies Pvt Ltd", "Active", "Maharashtra")


def test_without_the_file_imported_refresh_reports_nothing_to_import():
    clear_lists(K.GST)
    assert reference.refresh(K.GST) == "not imported (the source has nothing)"


def test_the_committed_file_is_what_the_command_writes(tmp_path, monkeypatch):
    target = tmp_path / "gst_registry.csv"
    monkeypatch.setattr(gst_registry, "DATA_FILE", target)
    out = StringIO()
    call_command("gst_registry", stdout=out)
    shipped = (gst_registry.DATA_DIR / "gst_registry.csv").read_text(encoding="utf-8")
    assert target.read_text(encoding="utf-8") == shipped, "Run manage.py gst_registry and commit the file."
    assert "demo Cancelled" in out.getvalue() and "demo Suspended" in out.getvalue()


def test_the_file_covers_every_fixture_and_sample_gstin():
    entries, dated = gst_registry.read()
    listed = {e.gstin: e for e in entries}
    assert dated == gst_registry.COMPILED.isoformat()
    wanted = [f.values for f in fixture_vendors.fixtures() if f.values and f.values["country"] == "IN"]
    wanted += [values for n in (sample_pack.FIRST_N, sample_pack.LAST_N)
               for _f, _t, _e, values in sample_pack.scenarios(n)]
    for values in wanted:
        gstin = next(t["value"] for t in values["tax_ids"] if t["type"] == "GSTIN")
        assert listed[gstin].legal_name == values["legal_name"] and listed[gstin].status == "Active"
    assert {e.status for e in entries} == set(gst_registry.STATUSES)
