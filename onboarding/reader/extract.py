"""What a document says, as identifier tokens (issue 11.2) and labelled fields (11.4).

Extraction is type-agnostic: every pattern runs on every text, so a document re-typed
later needs no new read. Only these tokens and fields are kept, never the text.

Identifiers are stored as "TYPE:VALUE" strings (``DocumentReading.identifiers``), which
stage 5 compares across vendors. ``numbers`` keeps every 9–18 digit run, so a bank
document's unlabelled account number (a cheque's MICR band) can still match; it is never
compared across vendors.
"""

import re

from ..rules import validators

# Text is upper-cased first; OCR confusions are not corrected (a mismatch is review, never reject).
# OCR sometimes splits a token with a space ("AAACA1 234F"), so PAN, GSTIN and IFSC allow a single
# space between characters, removed afterwards.
PAN_RE = re.compile(r"\b[A-Z](?: ?[A-Z]){4}(?: ?[0-9]){4} ?[A-Z]\b")
GSTIN_RE = re.compile(r"\b[0-9] ?[0-9](?: ?[A-Z]){5}(?: ?[0-9]){4} ?[A-Z] ?[1-9A-Z] ?Z ?[0-9A-Z]\b")
IFSC_RE = re.compile(r"\b[A-Z](?: ?[A-Z]){3} ?0(?: ?[A-Z0-9]){6}\b")
UDYAM_RE = re.compile(r"\bUDYAM-[A-Z]{2}-[0-9]{2}-[0-9]{7}\b")
MICR_RE = re.compile(r"\bMICR(?:\s*CODE)?\s*(?:NO\.?|NUMBER)?\s*[:\-]?\s*([0-9]{9})\b")
ACCOUNT_RE = re.compile(
    r"\b(?:A/C|ACCOUNT|ACCT)\.?\s*(?:NO|NUMBER|NUM|#)?\.?\s*[:\-]?\s*([0-9][0-9 \-]{6,26}[0-9])\b"
)
IBAN_LABEL_RE = re.compile(r"\bIBAN\s*(?:NO\.?|NUMBER)?\s*[:\-]?\s*([A-Z]{2}[0-9]{2}[A-Z0-9 ]{10,40})")
IBAN_RE = re.compile(r"\b[A-Z]{2}[0-9]{2}[A-Z0-9]{10,30}\b")
SWIFT_RE = re.compile(r"\b(?:SWIFT|BIC)(?:\s*CODE)?\s*(?:/\s*BIC)?\s*[:\-]?\s*([A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)\b")
DIGITS_RE = re.compile(r"(?<![0-9])[0-9]{9,18}(?![0-9])")


def _unique(values) -> list[str]:
    return list(dict.fromkeys(v for v in values if v))


def _compact(values) -> list[str]:
    return [v.replace(" ", "") for v in values]


def _digits(value: str) -> str:
    return re.sub(r"[^0-9]", "", value)


def identifiers(text: str) -> dict[str, list[str]]:
    """Every identifier in ``text`` by kind: PAN, GSTIN, IFSC, MICR, ACCOUNT, IBAN, SWIFT, UDYAM.

    PAN lists only PANs standing alone (a GSTIN's embedded PAN is not repeated); GSTINs and
    IBANs must pass their check digits, so a misread one isn't kept as an identifier.
    """
    upper = (text or "").upper()
    ibans = [re.sub(r"\s+", "", m) for m in IBAN_LABEL_RE.findall(upper)]
    ibans += IBAN_RE.findall(upper)
    accounts = [_digits(m) for m in ACCOUNT_RE.findall(upper)]
    return {
        "PAN": _unique(_compact(PAN_RE.findall(upper))),
        "GSTIN": _unique(g for g in _compact(GSTIN_RE.findall(upper)) if validators.is_gstin(g)),
        "IFSC": _unique(_compact(IFSC_RE.findall(upper))),
        "MICR": _unique(MICR_RE.findall(upper)),
        "ACCOUNT": _unique(a for a in accounts if 6 <= len(a) <= 20),
        "IBAN": _unique(i for i in ibans if validators.is_iban(i)),
        "SWIFT": _unique(SWIFT_RE.findall(upper)),
        "UDYAM": _unique(UDYAM_RE.findall(upper)),
    }


def numbers(text: str) -> list[str]:
    """Every run of 9–18 digits (spaces inside a number are not joined)."""
    return _unique(DIGITS_RE.findall(text or ""))


def flatten(found: dict[str, list[str]]) -> list[str]:
    """{"PAN": ["X"]} → ["PAN:X"], the form stored for cross-vendor lookups."""
    return [f"{kind}:{value}" for kind, values in found.items() for value in values]
