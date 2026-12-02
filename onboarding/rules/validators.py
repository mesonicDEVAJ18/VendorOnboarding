"""Identifier formats (stage 2). Pure functions: value in, bool out. Values are upper-case,
without spaces (the form normalises them); validators also tolerate stray spaces/hyphens
where real-world formats use them (sort codes, phone numbers, IBANs)."""

import re

from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from .packs import IBAN_LENGTHS

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
SWIFT_RE = re.compile(r"^[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?$")
IBAN_RE = re.compile(r"^[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}$")
INDIA_ACCOUNT_RE = re.compile(r"^[0-9]{9,18}$")
ACCOUNT_RE = re.compile(r"^[A-Z0-9]{4,34}$")
TAX_ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9./-]{3,29}$")
PHONE_RE = re.compile(r"^\+[1-9][0-9]{7,14}$")

BASE36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def compact(value: str, drop=" -") -> str:
    return "".join(ch for ch in (value or "").upper() if ch not in drop)


def is_pan(value: str) -> bool:
    return bool(PAN_RE.match(value or ""))


def gstin_check_char(first14: str) -> str:
    """The GSTIN's 15th character: a mod-36 checksum of the first 14, weights alternating 1, 2."""
    total = 0
    for i, ch in enumerate(first14):
        product = BASE36.index(ch) * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    return BASE36[(36 - total % 36) % 36]


def gstin_pattern_ok(value: str) -> bool:
    return bool(GSTIN_RE.match(value or ""))


def is_gstin(value: str) -> bool:
    """Pattern and check digit."""
    return gstin_pattern_ok(value) and gstin_check_char(value[:14]) == value[14]


def is_ifsc(value: str) -> bool:
    return bool(IFSC_RE.match(value or ""))


def is_swift(value: str) -> bool:
    """SWIFT/BIC: 8 or 11 characters (bank, country, location, optional branch)."""
    return bool(SWIFT_RE.match(value or ""))


def is_routing(value: str) -> bool:
    """US ABA routing number: 9 digits, weighted 3-7-1 checksum."""
    digits = compact(value)
    if not re.fullmatch(r"[0-9]{9}", digits):
        return False
    weights = (3, 7, 1) * 3
    return sum(int(d) * w for d, w in zip(digits, weights)) % 10 == 0


def is_sort_code(value: str) -> bool:
    """UK sort code: 6 digits, often written 12-34-56."""
    return bool(re.fullmatch(r"[0-9]{6}", compact(value)))


def is_iban(value: str) -> bool:
    """ISO 13616: pattern, then mod-97 of the rearranged number equals 1."""
    iban = compact(value)
    if not IBAN_RE.match(iban):
        return False
    rearranged = iban[4:] + iban[:4]
    number = "".join(str(BASE36.index(ch)) for ch in rearranged)
    return int(number) % 97 == 1


def iban_length(value: str) -> tuple[int, int | None]:
    """(the IBAN's length, the length its country prefix needs, None for a country with no IBAN)."""
    iban = compact(value)
    return len(iban), IBAN_LENGTHS.get(iban[:2])


def is_india_account(value: str) -> bool:
    return bool(INDIA_ACCOUNT_RE.match(value or ""))


def is_account(value: str) -> bool:
    return bool(ACCOUNT_RE.match(compact(value)))


def is_tax_id(value: str) -> bool:
    return bool(TAX_ID_RE.match(value or ""))


def is_phone(value: str) -> bool:
    """International (E.164) format: +, country code, number; spaces, hyphens and brackets allowed."""
    return bool(PHONE_RE.match(compact(value, drop=" -()")))


def is_email(value: str) -> bool:
    try:
        validate_email(value or "")
    except ValidationError:
        return False
    return True


BANK_ID_VALIDATORS = {
    "ifsc": is_ifsc,
    "swift": is_swift,
    "routing": is_routing,
    "sort_code": is_sort_code,
}
