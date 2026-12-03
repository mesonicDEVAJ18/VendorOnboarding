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


# --- Labelled fields and the type read (issue 11.4) -----------------------------------------

MONTHS = {m: i for i, m in enumerate(
    ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), start=1)}
DATE_RES = (
    (re.compile(r"\b([0-3]?[0-9])[/.\-]([01]?[0-9])[/.\-]((?:19|20)[0-9]{2})\b"), "dmy"),
    (re.compile(r"\b((?:19|20)[0-9]{2})-([01][0-9])-([0-3][0-9])\b"), "ymd"),
    (re.compile(r"\b([0-3]?[0-9])(?:ST|ND|RD|TH)?\s+(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\.?,?\s+"
                r"((?:19|20)[0-9]{2})\b"), "dMy"),
)
NUMBERING_RE = re.compile(r"^\s*(?:[0-9]{1,2}|[A-Z])[.)]\s+")
POSTAL_RE = re.compile(r"\b[1-9][0-9]{2}\s?[0-9]{3}\b")


def dates(value: str) -> list:
    """Every date in ``value``, in the order written (dd/mm/yyyy, yyyy-mm-dd, 31 March 2027)."""
    from datetime import date  # noqa: PLC0415

    found = []
    upper = (value or "").upper()
    for pattern, order in DATE_RES:
        for match in pattern.finditer(upper):
            try:
                if order == "dmy":
                    d, m, y = (int(g) for g in match.groups())
                elif order == "ymd":
                    y, m, d = (int(g) for g in match.groups())
                else:
                    d, m, y = int(match.group(1)), MONTHS[match.group(2)], int(match.group(3))
                found.append((match.start(), date(y, m, d)))
            except ValueError:
                continue
    return [d for _, d in sorted(found, key=lambda pair: pair[0])]


def _label_table():
    from ..rules.packs import FIELD_LABELS  # noqa: PLC0415

    pairs = [(label, key) for key, labels in FIELD_LABELS.items() for label in labels]
    return sorted(pairs, key=lambda pair: -len(pair[0]))


def labelled(text: str) -> dict[str, str]:
    """{"legal_name": "…", "holder": "…", …} from "Label: value" lines (or the value on the next line).

    The first value found for each field wins; values are trimmed to 300 characters."""
    table = _label_table()
    lines = [NUMBERING_RE.sub("", line).strip() for line in (text or "").splitlines()]
    lines = [line for line in lines if line]
    fields = {}
    for index, line in enumerate(lines):
        upper = line.upper()
        for label, key in table:
            if not upper.startswith(label):
                continue
            rest = line[len(label):]
            if rest and rest[0].isalnum():
                continue  # "NAMES…" isn't the label "NAME"
            value = rest.lstrip(" :.-–\t").strip()
            if not value and index + 1 < len(lines) and not _starts_with_label(lines[index + 1], table):
                value = lines[index + 1]
            if value and key not in fields:
                fields[key] = value[:300]
            break
    return fields


def _starts_with_label(line: str, table) -> bool:
    upper = line.upper()
    return any(upper.startswith(label) and not upper[len(label):len(label) + 1].isalnum() for label, _ in table)


def derived(fields: dict[str, str], ids: dict[str, list[str]]) -> dict[str, str]:
    """What the checks compare, worked out from the labelled fields: the address's state and
    postal code, the end of cover, the validity date, the PAN card's date of incorporation, the Udyam
    state (ISO dates as strings)."""
    from ..rules.packs import INDIA_STATES, UDYAM_STATES  # noqa: PLC0415

    out = {}
    address = fields.get("address", "")
    if address:
        upper = address.upper()
        states = [s for s in INDIA_STATES if re.search(rf"\b{re.escape(s.upper())}\b", upper)]
        if states:
            out["address_state"] = max(states, key=len)
        postal = POSTAL_RE.findall(address)
        if postal:
            out["postal_code"] = postal[-1].replace(" ", "")
    period = dates(fields.get("period", ""))
    if period:
        out["cover_to"] = period[-1].isoformat()
    valid = dates(fields.get("valid_until", ""))
    if valid:
        out["valid_until"] = valid[-1].isoformat()
    incorporated = dates(fields.get("incorporated", ""))
    if incorporated:
        out["incorporated_on"] = incorporated[0].isoformat()
    udyam = ids.get("UDYAM", [])
    if udyam:
        out["udyam_state"] = UDYAM_STATES.get(udyam[0].split("-")[1], "")
    return {k: v for k, v in out.items() if v}


def type_read(text: str) -> tuple[str, dict[str, int]]:
    """(the document type the text reads as, or "", {type: markers found})."""
    from ..rules.packs import DOCUMENT_MARKERS  # noqa: PLC0415

    upper = _ascii_upper(text)
    scores = {}
    for doc_type, markers in DOCUMENT_MARKERS.items():
        found = sum(1 for m in markers if re.search(rf"(?<![A-Z0-9]){re.escape(m)}(?![A-Z0-9])", upper))
        if found:
            scores[str(doc_type)] = found
    if not scores:
        return "", scores
    best = max(scores.values())
    leaders = [t for t, s in scores.items() if s == best]
    return (leaders[0] if len(leaders) == 1 else ""), scores


def _ascii_upper(text: str) -> str:
    """Upper case with German umlauts folded (ANSÄSSIGKEITSBESCHEINIGUNG → ANSASSIGKEIT…)."""
    import unicodedata  # noqa: PLC0415

    folded = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in folded if not unicodedata.combining(ch)).upper()
