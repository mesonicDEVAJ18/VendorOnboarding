"""Issue #89: small, realistic changes that used to get past a check.

One table: each row is an attack (or an honest input that must keep passing), the check that
catches it and the outcome expected, so each fix shows the attack it closes. Already covered
elsewhere: another branch's IFSC and made-up IFSCs (#88, test_reference_lists), a reused
document re-saved to change its hash (#86, test_document_checks).
"""

from dataclasses import dataclass
from typing import Callable

import pytest

from onboarding import samples
from onboarding.models import Vendor
from onboarding.rules.sanctions import Entry
from onboarding.vendor_forms import VendorForm

from .lists import OFAC, install_lists
from .test_risk import india, make_vendor, results

S = Vendor.Status

# Real SDN names (from the shipped list) for the rows that show the near match is word by word:
# whole-name Jaro-Winkler sent ordinary company names like these to review.
NEAR_NAMES = [
    Entry("306", "entity", "CUBA", "BANCO NACIONAL DE CUBA"),
    Entry("9101", "entity", "SDGT", "LORA ENTERPRISES LIMITED"),
    Entry("9102", "entity", "SDGT", "GLOBALTEC LLC"),
    Entry("9103", "individual", "SDGT", "AHMED, Ahmed"),
]


@dataclass(frozen=True)
class Attack:
    id: str
    attack: str  # what the vendor does
    catcher: str  # the check (or form field) that must catch it
    expected: str  # outcome: pass / fix / review, or error / accepted for the form
    run: Callable[[], str]  # → the outcome observed


# --- Builders -------------------------------------------------------------------------------


def check(code, *, ofac=None, **values):
    """The outcome of ``code`` for one vendor with ``values`` (a clean Indian company by default).
    ``ofac``: extra SDN entries installed with the test list first."""
    def run():
        if ofac:
            install_lists(ofac=[*OFAC, *ofac])
        return str(results(make_vendor(**samples.india_company(**values)))[code].outcome)
    return run


def check_generic(code, **values):
    """As ``check``, for a company under the generic pack (IBAN + SWIFT)."""
    def run():
        return str(results(make_vendor(**samples.german_gmbh(**values)))[code].outcome)
    return run


def shared(code, victim: dict, attacker: dict, *, victim_email=None, attacker_email=None):
    """The outcome of ``code`` for an attacker onboarding after an approved victim."""
    def run():
        make_vendor(S.APPROVED, email=victim_email, **india(1, **victim))
        return str(results(make_vendor(email=attacker_email, **india(2, **attacker)))[code].outcome)
    return run


def form(field, value):
    """'error' when the vendor form refuses ``value`` for ``field``, else 'accepted'."""
    def run():
        bound = VendorForm(data={"country": "IN", "bank_country": "IN", field: value})
        bound.is_valid()
        return "error" if field in bound.errors else "accepted"
    return run


def iban(country: str, bban: str) -> str:
    """An IBAN with correct mod-97 check digits, whatever the length."""
    digits = "".join(str(int(ch, 36)) for ch in bban + country + "00")
    return f"{country}{98 - int(digits) % 97:02d}{bban}"


def with_account(number):
    return {"account_number": number, "account_number_confirm": number}


def entity(entity_type, *, initial="F", n=5, **overrides):
    """An Indian vendor with ``entity_type`` and a PAN made for it (its 4th letter from
    samples.PAN_LETTER, ``initial`` as its 5th)."""
    return {**india(n, entity_type=entity_type, **samples.india_ids(n, initial=initial, entity_type=entity_type)),
            **overrides}


def with_pan_letter(values, letter):
    """``values`` with the PAN's 4th letter replaced (only the PAN: CROSS_PAN_ENTITY reads it)."""
    pan = next(t["value"] for t in values["tax_ids"] if t["type"] == "PAN")
    pan = pan[:3] + letter + pan[4:]
    return {**values, "tax_ids": [{"type": "PAN", "value": pan}]}


# --- The table ------------------------------------------------------------------------------

ATTACKS = [
    # Sanctions near-matches (RISK_SANCTIONS; tests/lists.py has "ZEPHYR NORTHWIND TRADING CO., LTD.",
    # its alias "ZEPHYR TRADERS" and "KOVALENKO, Dmitri Arkadyevich").
    Attack("sanctions-one-letter", "One letter changed in a listed name", "RISK_SANCTIONS", "review",
           check("RISK_SANCTIONS", legal_name="Zephyr Northwind Tradimg Co Ltd")),
    Attack("sanctions-added-word", "A word added to a listed name", "RISK_SANCTIONS", "review",
           check("RISK_SANCTIONS", trade_name="Zephyr Northwind Trading Exports")),
    Attack("sanctions-added-word-alias", "A word added to a listed alias", "RISK_SANCTIONS", "review",
           check("RISK_SANCTIONS", trade_name="Zephyr Traders International")),
    Attack("sanctions-person-reordered", "A listed person, reordered, with a word added", "RISK_SANCTIONS", "review",
           check("RISK_SANCTIONS", account_holder_name="Dmitri Kovalenko Arkadyevich and Sons")),
    Attack("sanctions-first-letter", "The first letter of a short listed word changed (Kuba)", "RISK_SANCTIONS",
           "review", check("RISK_SANCTIONS", ofac=NEAR_NAMES, legal_name="Banco Nacional de Kuba")),
    Attack("sanctions-honest", "Honest: an unlisted company", "RISK_SANCTIONS", "pass",
           check("RISK_SANCTIONS")),
    Attack("sanctions-honest-shared-word", "Honest: only a common word like a listed name's",
           "RISK_SANCTIONS", "pass", check("RISK_SANCTIONS", ofac=NEAR_NAMES, legal_name="Royal Enterprises Pvt Ltd",
                                           trade_name="", account_holder_name="Royal Enterprises Pvt Ltd")),
    Attack("sanctions-honest-one-word", "Honest: a word close to a one-word listed name", "RISK_SANCTIONS", "pass",
           check("RISK_SANCTIONS", ofac=NEAR_NAMES, legal_name="Global Exports Pvt Ltd", trade_name="",
                 account_holder_name="Global Exports Pvt Ltd")),
    Attack("sanctions-honest-repeated-word", "Honest: one 'Ahmed' doesn't match 'AHMED, Ahmed'", "RISK_SANCTIONS",
           "pass", check("RISK_SANCTIONS", ofac=NEAR_NAMES, legal_name="Ahmed Khan Traders", trade_name="",
                         account_holder_name="Ahmed Khan Traders")),
    Attack("sanctions-honest-short", "Honest: a listed name under 5 letters inside a longer name", "RISK_SANCTIONS",
           "pass", check("RISK_SANCTIONS", legal_name="Acme Robotics Pvt Ltd", trade_name="",
                         account_holder_name="Acme Robotics Pvt Ltd")),

    # Non-Latin names: never screened or matched, so the form refuses them.
    Attack("names-devanagari", "Legal name typed in Devanagari", "VendorForm.legal_name", "error",
           form("legal_name", "एक्मे टेक्नोलॉजीज")),
    Attack("names-tamil", "Trade name typed in Tamil", "VendorForm.trade_name", "error",
           form("trade_name", "அக்மே")),
    Attack("names-mixed", "Account holder with one Devanagari letter", "VendorForm.account_holder_name", "error",
           form("account_holder_name", "Acme Technologीes")),
    Attack("names-accent", "Account holder with an accented letter", "VendorForm.account_holder_name", "error",
           form("account_holder_name", "Müller Software GmbH")),
    Attack("names-honest", "Honest: punctuation, digits and '&'", "VendorForm.legal_name", "accepted",
           form("legal_name", "M/s. Acme-1 Technologies (India) Pvt. Ltd. & Co's")),

    # Contact normalising (RISK_SHARED_CONTACT): the same contact written another way.
    Attack("phone-national", "Victim's phone in national format (098…)", "RISK_SHARED_CONTACT", "review",
           shared("RISK_SHARED_CONTACT", {}, {"phone": "098765 40001"})),
    Attack("phone-idd", "Victim's phone with the 0091 dialling prefix", "RISK_SHARED_CONTACT", "review",
           shared("RISK_SHARED_CONTACT", {}, {"phone": "0091 98765 40001"})),
    Attack("email-tag", "Victim's email with a +tag", "RISK_SHARED_CONTACT", "review",
           shared("RISK_SHARED_CONTACT", {}, {}, victim_email="ravi.kumar@example.com",
                  attacker_email="Ravi.Kumar+vendor2@example.com")),
    Attack("email-gmail-dots", "Victim's Gmail address with dots moved, on googlemail.com", "RISK_SHARED_CONTACT",
           "review", shared("RISK_SHARED_CONTACT", {}, {}, victim_email="ravikumar@gmail.com",
                            attacker_email="r.avi.kumar@googlemail.com")),
    Attack("email-honest-dots", "Honest: dots matter outside Gmail", "RISK_SHARED_CONTACT", "pass",
           shared("RISK_SHARED_CONTACT", {}, {}, victim_email="ravikumar@example.com",
                  attacker_email="ravi.kumar@example.com")),
    Attack("address-abbreviated", "Victim's address with Rd for Road", "RISK_SHARED_CONTACT", "review",
           shared("RISK_SHARED_CONTACT", {}, {"address": "1 Lake Rd, Powai, Mumbai"})),
    Attack("address-expanded", "Victim's abbreviations written out", "RISK_SHARED_CONTACT", "review",
           shared("RISK_SHARED_CONTACT", {"address": "Opp. Bldg 4, Flr 2, Nr Station Ave, MG St"},
                  {"address": "Opposite Building 4, Floor 2, Near Station Avenue, MG Street"})),

    # Holder name abbreviations (CROSS_HOLDER_NAME): honest vendors no longer go to review.
    Attack("holder-tech", "Honest: bank shows 'Acme Tech'", "CROSS_HOLDER_NAME", "pass",
           check("CROSS_HOLDER_NAME", trade_name="", account_holder_name="ACME TECH PVT LTD")),
    Attack("holder-intl-mfg", "Honest: bank shows 'Intl' and 'Mfg'", "CROSS_HOLDER_NAME", "pass",
           check("CROSS_HOLDER_NAME", legal_name="Acme International Manufacturing Pvt Ltd", trade_name="",
                 account_holder_name="Acme Intl Mfg Pvt Ltd")),
    Attack("holder-engg-ind", "Honest: bank shows 'Engg' and 'Inds'", "CROSS_HOLDER_NAME", "pass",
           check("CROSS_HOLDER_NAME", legal_name="Acme Engineering Industries Ltd", trade_name="",
                 account_holder_name="ACME ENGG INDS LTD")),
    Attack("holder-person", "An individual's account (edge case 2b)", "CROSS_HOLDER_NAME", "review",
           check("CROSS_HOLDER_NAME", account_holder_name="Rahul Sharma")),
    Attack("holder-not-fuzzy", "A near name is not the holder (never fuzzy)", "CROSS_HOLDER_NAME", "review",
           check("CROSS_HOLDER_NAME", trade_name="", account_holder_name="Acne Technologies Pvt Ltd")),

    # PAN holder letters (CROSS_PAN_ENTITY): a company PAN declared as another holder type.
    *[Attack(f"pan-entity-{kind}", f"A company PAN (4th letter C) declared as {kind}", "CROSS_PAN_ENTITY", "fix",
             check("CROSS_PAN_ENTITY", **with_pan_letter(entity(kind), "C")))
      for kind in ("trust", "huf", "aop", "boi", "government", "local_authority", "ajp")],
    *[Attack(f"pan-entity-{kind}-honest", f"Honest: a {kind} with its own PAN letter", "CROSS_PAN_ENTITY", "pass",
             check("CROSS_PAN_ENTITY", **entity(kind)))
      for kind in ("trust", "huf", "aop", "boi", "government", "local_authority", "ajp")],
    Attack("pan-name-trust", "A trust's PAN whose 5th letter isn't the name's", "CROSS_PAN_NAME", "review",
           check("CROSS_PAN_NAME", **entity("trust", initial="Z"))),

    # IBAN length (FORMAT_ACCOUNT_NUMBER): mod-97 passes at any length.
    Attack("iban-long-de", "A German IBAN one digit too long (mod-97 still passes)", "FORMAT_ACCOUNT_NUMBER", "fix",
           check_generic("FORMAT_ACCOUNT_NUMBER", **with_account(iban("DE", "3704004405320130001")))),
    Attack("iban-short-gb", "A UK IBAN one digit short", "FORMAT_ACCOUNT_NUMBER", "fix",
           check_generic("FORMAT_ACCOUNT_NUMBER", bank_country="GB",
                         **with_account(iban("GB", "NWBK6016133192681")))),
    Attack("iban-honest", "Honest: a valid German IBAN", "FORMAT_ACCOUNT_NUMBER", "pass",
           check_generic("FORMAT_ACCOUNT_NUMBER")),
]


def test_every_row_names_a_known_outcome():
    assert len({a.id for a in ATTACKS}) == len(ATTACKS)
    assert {a.expected for a in ATTACKS} <= {"pass", "fix", "review", "error", "accepted"}


@pytest.mark.parametrize("attack", ATTACKS, ids=[a.id for a in ATTACKS])
def test_attack_is_caught(db, attack):
    assert attack.run() == attack.expected, f"{attack.attack}: {attack.catcher} should give {attack.expected}"
