"""Issue 2.9: valid and invalid examples for every format validator and name normalisation."""

import pytest

from onboarding.rules import validators as v
from onboarding.rules.names import names_match, normalise


@pytest.mark.parametrize("value, ok", [
    ("ABCDE1234F", True), ("AAACA1234F", True),
    ("ABCDE1234", False), ("ABCD12345F", False), ("abcde1234f", False), ("ABCDE 1234F", False),
    ("ABCDE12345", False), ("", False), ("ABCDEＦ234F", False),
])
def test_pan(value, ok):
    assert v.is_pan(value) is ok


@pytest.mark.parametrize("value, ok", [
    ("27AAPFU0939F1ZV", True),   # published example, Maharashtra
    ("29AAGCB7383J1Z4", True),   # published example, Karnataka
    ("27AAACA1234F1ZA", True),   # fixture
    ("27AAPFU0939F1ZW", False),  # wrong check digit
    ("27AAPFU0939F1Z", False),   # 14 characters
    ("27AAPFU0939F0ZV", False),  # entity digit 0 not allowed
    ("27AAPFU0939F1XV", False),  # 14th must be Z
    ("AAAAPFU0939F1ZV", False),  # state code must be digits
    ("", False),
])
def test_gstin(value, ok):
    assert v.is_gstin(value) is ok


def test_gstin_check_digit_is_reported_separately_from_the_pattern():
    assert v.gstin_pattern_ok("27AAPFU0939F1ZW") and not v.is_gstin("27AAPFU0939F1ZW")
    assert v.gstin_check_char("27AAPFU0939F1Z") == "V"


@pytest.mark.parametrize("value, ok", [
    ("HDFC0001234", True), ("SBIN0000300", True), ("ICIC0ABC123", True),
    ("HDFC1001234", False), ("HDF0001234", False), ("HDFC00012345", False), ("hdfc0001234", False),
])
def test_ifsc(value, ok):
    assert v.is_ifsc(value) is ok


@pytest.mark.parametrize("value, ok", [
    ("DEUTDEFF", True), ("DEUTDEFF500", True), ("HDFCINBB", True), ("NWBKGB2L", True),
    ("DEUTDEF", False), ("DEUTDEFF50", False), ("DEUT1EFF", False), ("DEUTDEFF5000", False),
])
def test_swift(value, ok):
    assert v.is_swift(value) is ok


@pytest.mark.parametrize("value, ok", [
    ("DE89370400440532013000", True), ("GB82WEST12345698765432", True), ("GB82 WEST 1234 5698 7654 32", True),
    ("FR1420041010050500013M02606", True),
    ("DE89370400440532013001", False), ("GB82WEST1234569876543", False), ("DE8937040044", False),
    ("1234567890", False), ("", False),
])
def test_iban(value, ok):
    assert v.is_iban(value) is ok


@pytest.mark.parametrize("value, ok", [
    ("021000021", True), ("011000015", True), ("021000022", False), ("02100002", False), ("ABCDEFGHI", False),
])
def test_routing(value, ok):
    assert v.is_routing(value) is ok


@pytest.mark.parametrize("value, ok", [("12-34-56", True), ("123456", True), ("12345", False), ("12-34-5A", False)])
def test_sort_code(value, ok):
    assert v.is_sort_code(value) is ok


@pytest.mark.parametrize("value, ok", [
    ("123456789", True), ("50100123456789", True), ("123456789012345678", True),
    ("12345678", False), ("1234567890123456789", False), ("50100A23456789", False),
])
def test_india_account(value, ok):
    assert v.is_india_account(value) is ok


@pytest.mark.parametrize("value, ok", [
    ("+91 98765 43210", True), ("+1 (415) 555-0100", True), ("+442071838750", True),
    ("98765 43210", False), ("+0 1234 5678", False), ("+91 98765", False), ("+91 98765 43210 12345", False),
])
def test_phone(value, ok):
    assert v.is_phone(value) is ok


@pytest.mark.parametrize("value, ok", [("ops@acme.example", True), ("ops@", False), ("ops acme.example", False)])
def test_email(value, ok):
    assert v.is_email(value) is ok


@pytest.mark.parametrize("value, ok", [("DE123456789", True), ("12-3456789", True), ("ÄBC123", False), ("AB", False)])
def test_tax_id(value, ok):
    assert v.is_tax_id(value) is ok


# --- Name normalisation (edge case 2) -----------------------------------------------------------


@pytest.mark.parametrize("raw, expected", [
    ("ACME TECHNOLOGIES PRIVATE LIMITED", "acme technologies"),
    ("Acme Technologies Pvt Ltd", "acme technologies"),
    ("M/s. Acme Technologies Pvt. Ltd.", "acme technologies"),
    ("Acme Technologies (P) Ltd", "acme technologies p"),
    ("Smith & Sons LLP", "smith and sons"),
    ("Beispiel Software GmbH", "beispiel software"),
    ("Rahul Sharma", "rahul sharma"),
    ("", ""),
])
def test_normalise(raw, expected):
    assert normalise(raw) == expected


@pytest.mark.parametrize("a, b, match", [
    ("ACME TECHNOLOGIES PRIVATE LIMITED", "Acme Technologies Pvt Ltd", True),
    ("Acme Technologies Ltd.", "acme technologies", True),
    ("Rahul Sharma", "Acme Technologies Pvt Ltd", False),
    ("Acme Tech Pvt Ltd", "Acme Technologies Pvt Ltd", True),  # abbreviations written out (#89)
    ("Acme Intl Mfg", "ACME INTERNATIONAL MANUFACTURING", True),
    ("Acme Techno Pvt Ltd", "Acme Technologies Pvt Ltd", False),  # not on the list: never fuzzy
    ("Private Limited", "Ltd", False),  # nothing left to compare is never a match
])
def test_names_match(a, b, match):
    assert names_match(a, b) is match
