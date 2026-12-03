"""Issues 4.12 and #88: names screened against the OFAC SDN list (RISK_SANCTIONS), read from the
reference list version in Postgres."""

import pytest
from django.core.management import call_command

from onboarding import samples
from onboarding.models import Outcome, ReferenceList, Vendor
from onboarding.reference import sources
from onboarding.rules import sanctions

from .lists import clear_lists
from .test_risk import make_vendor, results

S = Vendor.Status


def screen(**values):
    vendor = make_vendor(**samples.india_company(**values))
    return vendor, results(vendor)["RISK_SANCTIONS"]


@pytest.mark.parametrize("field, name, matched", [
    ("legal_name", "Zephyr Northwind Trading Company Limited", "ZEPHYR NORTHWIND TRADING CO., LTD."),  # suffixes
    ("trade_name", "M/s Zephyr Traders", "ZEPHYR TRADERS"),  # an alias
    ("account_holder_name", "Dmitri Arkadyevich Kovalenko", "KOVALENKO, Dmitri Arkadyevich"),  # word order
])
def test_a_name_on_the_ofac_list_goes_to_review(db, field, name, matched):
    vendor, result = screen(**{field: name})
    assert result.outcome == Outcome.REVIEW and result.vendor_message == ""
    assert result.fields == [field]
    assert result.evidence[f"{field}_matched"] == matched and result.evidence["list_date"] == "2026-11-30"
    assert result.evidence[f"{field}_list"] == "OFAC SDN list"
    assert "on the OFAC SDN list of 2026-11-30" in result.internal_note
    assert vendor.status == S.UNDER_REVIEW


def test_unlisted_and_too_short_names_pass(db):
    _, result = screen()  # Acme Technologies: "acme technologies" is not "acme"
    assert result.outcome == Outcome.PASS and "No match" in result.internal_note
    assert "OFAC SDN list of 2026-11-30 (4 names and aliases)" in result.internal_note
    assert result.evidence["lists"] == {"OFAC SDN 2026-11-30": "2026-11-30"}
    _, result = screen(legal_name="Acme", trade_name="", account_holder_name="Acme")
    assert result.outcome == Outcome.PASS  # "ACME" is under 5 letters: never screened


@pytest.mark.parametrize("name, how, score", [
    ("Zephyr Northwind Trading Exports", "all words", 1.0),  # a word added (#89)
    ("Zephyr Northwind Tradimg Co Ltd", "similar", 0.943),  # one letter changed: tradimg ~ trading
])
def test_a_near_match_goes_to_review_with_how_and_score(db, name, how, score):
    vendor, result = screen(legal_name=name)
    assert result.outcome == Outcome.REVIEW and result.vendor_message == ""
    assert result.evidence["legal_name_match"] == how and result.evidence["legal_name_score"] == score
    assert result.evidence["legal_name_matched"] == "ZEPHYR NORTHWIND TRADING CO., LTD."
    assert "nearly matches" in result.internal_note
    assert vendor.status == S.UNDER_REVIEW


def test_an_exact_match_says_so(db):
    _, result = screen(legal_name="Zephyr Northwind Trading Co Ltd")
    assert result.evidence["legal_name_match"] == "exact" and result.evidence["legal_name_score"] == 1.0


def test_a_near_name_is_not_a_hit(db):
    _, result = screen(legal_name="Zephyr Northwind Logistics Pvt Ltd")
    assert result.outcome == Outcome.PASS


def test_with_no_sanctions_list_the_names_pass_noted(db):
    """As a well-formed IFSC without the IFSC list: a pass whose note says nothing was screened."""
    clear_lists(ReferenceList.Kind.OFAC)
    _, result = screen(legal_name="Zephyr Northwind Trading Co Ltd")
    assert result.outcome == Outcome.PASS and result.evidence["lists"] == {}
    assert result.internal_note == "Not screened against the OFAC SDN list: no list imported."


def test_the_shipped_file_reads():
    entries, dated = sanctions.read()
    assert len(entries) > 10_000 and dated
    assert "BANCO NACIONAL DE CUBA" in {e.name for e in entries}


def test_update_command_writes_the_fallback_file(tmp_path, monkeypatch, capsys):
    sdn = ('36,"AEROCARIBBEAN AIRLINES",-0- ,"CUBA",-0- ,-0- \n'
           '2674,"ABBAS, Abu","individual","SDGT",-0- ,-0- \n'
           '15,"SEA STAR","vessel","CUBA",-0- ,-0- \n\x1a').encode()
    alt = b'36,12,"aka","AERO-CARIBBEAN",-0- \n15,13,"aka","STAR",-0- \n'
    monkeypatch.setattr(sources, "fetch", lambda url: sdn if url == sources.SDN_URL else alt)
    monkeypatch.setattr(sanctions, "DATA_FILE", tmp_path / "ofac_sdn.csv")
    call_command("update_sanctions")
    assert "2 names and 1 alias written" in capsys.readouterr().out
    written, dated = sanctions.read(tmp_path / "ofac_sdn.csv")
    assert {(e.name, e.type, e.alias) for e in written} == {
        ("AEROCARIBBEAN AIRLINES", "entity", False), ("AERO-CARIBBEAN", "entity", True),
        ("ABBAS, Abu", "individual", False),
    }
    assert dated
