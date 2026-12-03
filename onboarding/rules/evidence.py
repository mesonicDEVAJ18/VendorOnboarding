"""Readable labels for check evidence and inputs (#94), for team pages and run exports.

Checks store evidence under short keys (``pan_in_gstin``); reviewers read "PAN inside the GSTIN".
Every key a check can write has an explicit label here, or follows one of the patterns below
(``<key>_before``, a file name, a document type). ``tests/test_check_inputs.py`` fails on a key
that would fall back to a humanised name: add its label when a check gains a new key.
Team pages are always English, so nothing here is translated.
"""

import re

from ..models import DocumentType
from .checks.labels import FIELD_LABELS

LABELS = {
    # Identifiers and fields
    "pan": "PAN",
    "gstin": "GSTIN",
    "tax_id": "National tax ID",
    "tax_ids": "Tax IDs",
    "pan_in_gstin": "PAN inside the GSTIN",
    "pan_letter": "PAN letter",
    "name_letter": "Name's first letter",
    "expected": "Expected PAN letter",
    "expected_check": "Expected check digit",
    "entity": "Entity type",
    "gstin_state": "GSTIN state code",
    "address_state": "Address state code",
    "legal_name": "Legal name",
    "trade_name": "Trade name",
    "legal_normalised": "Legal name (normalised)",
    "holder": "Account holder",
    "holder_normalised": "Holder (normalised)",
    "normalised": "Holder (normalised)",
    "account_holder_name": "Account holder",
    "phone": "Phone",
    "contact_email": "Contact email",
    "address": "Address",
    "registered_in": "Country of registration",
    "gst_registered": "GST-registered",
    "vendor.invited_email": "Invited address",
    "vendor.reference": "Reference",
    "holds": "Sender holds",
    "value": "Value checked",
    "type": "Identifier type",
    "allowed": "Types the rule pack accepts",
    # Bank
    "account_number": "Account number",
    "bank_account": "Bank account",
    "bank_identifier": "Bank identifier",
    "bank_country": "Bank country",
    "bank": "Bank",
    "branch": "Branch",
    "city": "City",
    "state": "State",
    "micr": "MICR",
    "points_to": "Countries the bank details point to",
    "details": "Bank details pointing elsewhere",
    "ifsc_list": "RBI IFSC list",
    # The simulated GST registry (#99)
    "gst_registry": "GST registry (simulated)",
    "registry_status": "Status on the GST registry",
    "registry_legal_name": "Legal name on the GST registry",
    "registry_trade_name": "Trade name on the GST registry",
    "registry_state": "State on the GST registry",
    "registered_on": "GST registration date",
    "length": "IBAN length",
    "expected_length": "IBAN length for its country",
    "other_bank_details": "Other vendors' bank details",
    "bank_rejected_details": "Rejected vendors' bank details",
    # Intake and documents
    "senders": "Sent from",
    "invited": "Invited address",
    "held": "Held files",
    "answer": "Invited address's answer",
    "files": "Files",
    "missing": "Missing",
    "received": "Received",
    "pack": "Rule pack",
    "matches": "Declared vs read",
    "not_read": "Not read",
    "identifiers": "Identifiers read",
    # Other vendors and lists
    "other_vendors": "Other vendors",
    "count": "Resubmissions",
    "versions": "Versions counted",
    "lists": "Lists screened",
    "list_date": "OFAC list date",
}

# <key><suffix>: the label of <key>, then what the suffix adds.
SUFFIXES = {
    "_before": "{} (earlier runs)",
    "_after": "{} (this run)",
    "_other_vendors": "{}: other vendors",
    "_rejected_vendors": "{}: rejected vendors",
    "_matched": "{}: SDN entry matched",
    "_match": "{}: how it matched (exact, all words, similar)",
    "_score": "{}: score (weakest word's Jaro-Winkler)",
    "_list": "{}: list",
    "_program": "{}: SDN program",
    "_ent_num": "{}: SDN entry number",
}

FILE_NAME = re.compile(r".+\.[A-Za-z0-9]{2,5}$")
DOCUMENT_TYPES = dict(DocumentType.choices)


def resolve(key: str) -> tuple[str, bool]:
    """(label, explicit). ``explicit`` is False only for the humanised fallback."""
    key = str(key)
    if key in LABELS:
        return LABELS[key], True
    if key in FIELD_LABELS:
        return str(FIELD_LABELS[key]), True
    for suffix, pattern in SUFFIXES.items():
        if key.endswith(suffix):
            base, explicit = resolve(key.removesuffix(suffix))
            return pattern.format(base), explicit
    if key in DOCUMENT_TYPES:
        return str(DOCUMENT_TYPES[key]), True
    if FILE_NAME.match(key):
        return key, True  # a file name: the evidence is about that file
    return key.replace("_", " ").capitalize(), False


def label(key: str) -> str:
    return resolve(key)[0]


def shown(value) -> str:
    """One value as text: lists joined, dicts as "key: value", blanks as an em dash."""
    if isinstance(value, dict):
        # Nested keys get a label only when one is known (a list's version label stays as it is).
        return "; ".join(f"{_key(k)}: {shown(v)}" for k, v in value.items()) or "—"
    if isinstance(value, (list, tuple)):
        return ", ".join(shown(v) for v in value) or "—"
    if value in (None, ""):
        return "—"
    return str(value)


def _key(key) -> str:
    text, explicit = resolve(key)
    return text if explicit else str(key)
