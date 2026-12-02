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


def micr(reading, submission, lists) -> list[dict]:
    """The MICR printed on a cheque is the declared IFSC branch's MICR (the RBI list in use, #88; 11.4)."""
    if submission.bank_id_type != "ifsc" or not submission.bank_id_value:
        return []
    branch = lists.ifsc(submission.bank_id_value.upper())
    expected = getattr(branch, "micr", "") if branch else ""
    if not expected:
        return []
    read = reading.ids("MICR")
    result = MATCH if expected in read else (MISMATCH if read else NOT_FOUND)
    return [{"doc_type": "BANK", "field": "micr", "label": "Bank proof · MICR (the IFSC branch's)",
             "declared": expected, "read": read, "result": result}]


# --- Details and dates (issue 11.4) ------------------------------------------------------------


def _name(doc_type, field, name, read, submission, *declared_fields) -> dict | None:
    """A name read against the declared one(s); legal suffixes and punctuation ignored."""
    from ..rules.names import names_match  # noqa: PLC0415

    declared = [getattr(submission, f, "") for f in declared_fields if getattr(submission, f, "")]
    if not declared:
        return None
    if not read:
        return _row(doc_type, declared_fields[0], name, declared[0], [], NOT_FOUND)
    result = MATCH if any(names_match(read, d) for d in declared) else MISMATCH
    return _row(doc_type, declared_fields[0], name, " / ".join(declared), [read], result)


def _same(doc_type, field, name, declared, read) -> dict | None:
    if not declared:
        return None
    if not read:
        return _row(doc_type, field, name, declared, [], NOT_FOUND)
    same = _plain(declared) == _plain(read)
    return _row(doc_type, field, name, declared, [read], MATCH if same else MISMATCH)


def _plain(value) -> str:
    return "".join(ch for ch in str(value).upper() if ch.isalnum())


def _country_code(name: str) -> str:
    from django_countries import countries  # noqa: PLC0415

    wanted = _plain(name)
    for code, label in countries:
        if _plain(label) == wanted or code == wanted:
            return code
    aliases = {"DEUTSCHLAND": "DE", "UNITEDKINGDOM": "GB", "UK": "GB", "USA": "US", "UNITEDSTATESOFAMERICA": "US"}
    return aliases.get(wanted, "")


def details(doc_type: str, reading, submission) -> list[dict]:
    """DOC_DETAILS_MATCH's comparisons: names, business type, address state, TRC country and tax ID."""
    from ..rules.packs import CONSTITUTION_ENTITY, TAX_ID  # noqa: PLC0415

    label = reading.label
    rows = []
    if doc_type == "PAN":
        rows.append(_name("PAN", "legal_name", "Name", label("name"), submission, "legal_name", "trade_name"))
    elif doc_type == "GST":
        rows.append(_name("GST", "legal_name", "Legal name", label("legal_name"), submission, "legal_name"))
        if label("trade_name") and submission.trade_name:
            rows.append(_name("GST", "trade_name", "Trade name", label("trade_name"), submission, "trade_name"))
        constitution = label("constitution").upper().strip()
        if constitution and submission.entity_type:
            fits = CONSTITUTION_ENTITY.get(constitution)
            if fits is not None:
                rows.append(_row("GST", "entity_type", "Constitution of business", submission.entity_type,
                                 [label("constitution")], MATCH if submission.entity_type in fits else MISMATCH))
        if label("address"):
            rows.append(_same("GST", "state_region", "Address state", submission.state_region, label("address_state")))
    elif doc_type == "BANK":
        rows.append(_name("BANK", "account_holder_name", "Account holder", label("holder"), submission,
                          "account_holder_name"))
    elif doc_type == "MSME":
        rows.append(_name("MSME", "legal_name", "Enterprise name", label("enterprise_name"), submission,
                          "legal_name", "trade_name"))
        if label("udyam_state"):
            rows.append(_same("MSME", "state_region", "Udyam state", submission.state_region, label("udyam_state")))
    elif doc_type == "INSURANCE":
        rows.append(_name("INSURANCE", "legal_name", "Insured", label("insured"), submission, "legal_name", "trade_name"))
    elif doc_type == "TRC":
        rows.append(_name("TRC", "legal_name", "Name", label("name"), submission, "legal_name", "trade_name"))
        if label("country"):
            read_code = _country_code(label("country"))
            rows.append(_row("TRC", "country", "Country", submission.country, [label("country")],
                             MATCH if read_code and read_code == submission.country else MISMATCH))
        rows.append(_same("TRC", "tax_ids.TAX_ID", "Tax ID", tax_value(submission, TAX_ID), label("tax_id")))
    return [row for row in rows if row]


def expiry(doc_type: str, reading, submission) -> list[dict]:
    """DOC_EXPIRY_MATCH's comparisons: the expiry read against the date typed on the form."""
    field, key, name = {"INSURANCE": ("insurance_expiry", "cover_to", "End of cover"),
                        "TRC": ("trc_expiry", "valid_until", "Valid until")}.get(doc_type, (None, None, None))
    if field is None:
        return []
    declared = getattr(submission, field, None)
    read = reading.label(key)
    if declared is None and not read:
        return []
    declared_text = declared.isoformat() if declared else ""
    if not declared_text:
        return []  # DOC_EXPIRY asks for the date
    return [_row(doc_type, field, name, declared_text, [read] if read else [],
                 (MATCH if read == declared_text else MISMATCH) if read else NOT_FOUND)]
