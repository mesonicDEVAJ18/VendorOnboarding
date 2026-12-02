"""What a document says next to what the vendor declared (issues 11.2, 11.4).

One place compares, so the checks and the archive summary (11.6) agree. Each comparison
is a dict: ``doc_type``, ``field``, ``label``, ``declared``, ``read`` (list), ``result``:

- ``match``: the declared value is among the values read;
- ``mismatch``: values of that kind were read, none is the declared one;
- ``not_found``: nothing of that kind was read.

A blank declared value isn't compared (stage 1 asks for it).
"""

from ..rules.packs import GSTIN, PAN, tax_value

MATCH, MISMATCH, NOT_FOUND = "match", "mismatch", "not_found"

LABELS = {"PAN": "PAN card", "GST": "GST certificate", "BANK": "Bank proof", "MSME": "MSME certificate",
          "INSURANCE": "Insurance certificate", "TRC": "Tax residency certificate"}


def _account(value: str) -> str:
    """Account numbers compare without spaces, dashes or leading zeros; IBANs upper-cased."""
    return "".join(ch for ch in (value or "").upper() if ch.isalnum()).lstrip("0")


def _row(doc_type, field, name, declared, read, result) -> dict:
    return {"doc_type": doc_type, "field": field, "label": f"{LABELS.get(doc_type, doc_type)} · {name}",
            "declared": declared, "read": read, "result": result}


def _exact(doc_type, field, name, declared, read) -> dict | None:
    if not declared:
        return None
    result = MATCH if declared in read else (MISMATCH if read else NOT_FOUND)
    return _row(doc_type, field, name, declared, read, result)


def identifiers(doc_type: str, reading, submission) -> list[dict]:
    """DOC_IDS_MATCH's comparisons for one read document."""
    rows = []
    if doc_type == "PAN":
        rows.append(_exact("PAN", "tax_ids.PAN", "PAN", tax_value(submission, PAN), reading.ids("PAN")))
    elif doc_type == "GST" and submission.gst_registered:
        rows.append(_exact("GST", "tax_ids.GSTIN", "GSTIN", tax_value(submission, GSTIN), reading.ids("GSTIN")))
    elif doc_type == "BANK":
        rows += bank(reading, submission)
    return [row for row in rows if row]


def bank(reading, submission) -> list[dict]:
    rows = []
    declared = _account(submission.account_number)
    if declared:
        labelled = [*reading.ids("ACCOUNT"), *reading.ids("IBAN")]
        candidates = {_account(v) for v in [*labelled, *(reading.fields or {}).get("numbers", [])]}
        result = MATCH if declared in candidates else (MISMATCH if labelled else NOT_FOUND)
        rows.append(_row("BANK", "account_number", "Account number", submission.account_number,
                         labelled, result))
    bank_id = (submission.bank_id_value or "").upper()
    if bank_id and submission.bank_id_type in ("ifsc", "swift"):
        kind = "IFSC" if submission.bank_id_type == "ifsc" else "SWIFT"
        read = reading.ids(kind)
        # SWIFT: an 8-character code is the 11-character one's head office ("XXX" branch).
        found = bank_id in read or (kind == "SWIFT" and any(r[:8] == bank_id[:8] for r in read))
        rows.append(_row("BANK", "bank_id_value", kind, bank_id, read,
                         MATCH if found else (MISMATCH if read else NOT_FOUND)))
    return rows
