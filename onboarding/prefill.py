"""Documents first: the onboarding form pre-filled from what the documents say (issue 11.5).

When documents arrive before the form, ``suggestions(vendor)`` turns what intake read from
them into form values. Only values read cleanly and passing their format check are used;
if two documents disagree on a field it stays blank. Nothing is submitted for the vendor:
the form opens filled in, every field editable, and the run starts as before (form + documents).

Each submission records where each value came from (``Submission.field_sources``):
``{"field": {"source": "document", "document": "GST"}}`` (pre-filled and left as read),
``{"source": "edited", "document": "GST", "read": "…"}`` (pre-filled, then changed) or
``{"source": "typed"}``. A pre-filled value left unchanged proves nothing when a check later
finds it on the document; the document checks say so.
"""

from django.core import signing
from django.utils.translation import gettext_lazy as _

from .models import DocumentType
from .reader.compare import _country_code
from .rules import validators
from .rules.engine import reading_of
from .rules.names import normalise
from .rules.packs import CONSTITUTION_ENTITY

SALT = "onboarding.prefill"

# Shown beside a pre-filled field's label.
SOURCE_LABELS = {
    DocumentType.GST: _("From your GST certificate"),
    DocumentType.PAN: _("From your PAN card"),
    DocumentType.BANK: _("From your bank document"),
    DocumentType.TRC: _("From your tax residency certificate"),
    DocumentType.INSURANCE: _("From your insurance certificate"),
}

# Form field → Submission field (for field_sources); the rest keep their name.
SUBMISSION_FIELD = {"pan": "tax_ids.PAN", "gstin": "tax_ids.GSTIN", "tax_id": "tax_ids.TAX_ID",
                    "state_in": "state_region", "state_region": "state_region"}


def _english(value: str) -> bool:
    """Names are entered in English letters (invariant 11): only use a name read in them."""
    return bool(value) and all(ord(ch) < 128 for ch in value) and any(ch.isalpha() for ch in value)


def _documents(vendor) -> dict:
    """The latest usable, read document of each type that reads as its own type."""
    latest = {}
    for document in vendor.documents.filter(held=False).select_related("reading").order_by("-created_at", "-pk"):
        if document.doc_type in latest or document.doc_type == DocumentType.UNKNOWN:
            continue
        reading = reading_of(document)
        if reading is not None and reading.is_read and reading.markers(document.doc_type):
            latest[document.doc_type] = reading
    return latest


def _one(values) -> str:
    """The value when exactly one distinct value was read, else ""."""
    distinct = list(dict.fromkeys(v for v in values if v))
    return distinct[0] if len(distinct) == 1 else ""


def _candidates(readings) -> dict[str, list[tuple[str, str]]]:
    """{form field: [(value, document type), …]} from every document that gives the field."""
    found: dict[str, list[tuple[str, str]]] = {}

    def add(name, value, doc_type):
        if value:
            found.setdefault(name, []).append((value, doc_type))

    gst = readings.get(DocumentType.GST)
    if gst:
        gstin = _one(g for g in gst.ids("GSTIN") if validators.is_gstin(g))
        add("gstin", gstin, "GST")
        add("pan", gstin[2:12] if gstin else "", "GST")
        add("country", "IN" if gstin else "", "GST")
        if _english(gst.label("legal_name")):
            add("legal_name", gst.label("legal_name"), "GST")
        if _english(gst.label("trade_name")):
            add("trade_name", gst.label("trade_name"), "GST")
        fits = CONSTITUTION_ENTITY.get(gst.label("constitution").upper().strip(), set())
        if len(fits) == 1:
            add("entity_type", next(iter(fits)), "GST")
        add("address", gst.label("address") if _english(gst.label("address")) else "", "GST")
        add("state_in", gst.label("address_state"), "GST")
        add("postal_code", gst.label("postal_code"), "GST")
    pan = readings.get(DocumentType.PAN)
    if pan:
        add("pan", _one(p for p in pan.ids("PAN") if validators.is_pan(p)), "PAN")
        if not (gst and gst.label("legal_name")) and _english(pan.label("name")):
            add("legal_name", pan.label("name"), "PAN")  # only when the GST certificate didn't give it
    bank = readings.get(DocumentType.BANK)
    if bank:
        iban = _one(i for i in bank.ids("IBAN") if validators.is_iban(i))
        account = iban or _one(a for a in bank.ids("ACCOUNT") if validators.is_account(a))
        add("account_number", account, "BANK")
        add("account_number_confirm", account, "BANK")
        ifsc = _one(i for i in bank.ids("IFSC") if validators.is_ifsc(i))
        swift = _one(s for s in bank.ids("SWIFT") if validators.is_swift(s))
        if ifsc:
            add("bank_id_type", "ifsc", "BANK")
            add("bank_id_value", ifsc, "BANK")
            add("bank_country", "IN", "BANK")
        elif swift:
            add("bank_id_type", "swift", "BANK")
            add("bank_id_value", swift, "BANK")
            add("bank_country", swift[4:6], "BANK")
        if iban and not ifsc:
            add("bank_country", iban[:2], "BANK")
        if _english(bank.label("holder")):
            add("account_holder_name", bank.label("holder"), "BANK")
    trc = readings.get(DocumentType.TRC)
    if trc:
        add("country", _country_code(trc.label("country")) if trc.label("country") else "", "TRC")
        tax_id = validators.compact(trc.label("tax_id")).upper()
        add("tax_id", tax_id if validators.is_tax_id(tax_id) else "", "TRC")
    insurance = readings.get(DocumentType.INSURANCE)
    if insurance:
        add("insurance_expiry", insurance.label("cover_to"), "INSURANCE")
    return found


def _same(a: str, b: str, name: str) -> bool:
    if name in ("legal_name", "trade_name", "account_holder_name"):
        return normalise(a) == normalise(b)
    return validators.compact(str(a)).upper() == validators.compact(str(b)).upper()


def suggestions(vendor) -> dict[str, tuple[str, str]]:
    """{form field: (value, document type)}: every field the documents agree on."""
    out = {}
    for name, values in _candidates(_documents(vendor)).items():
        first, doc_type = values[0]
        if all(_same(first, other, name) for other, _t in values[1:]):
            out[name] = (first, doc_type)
    return out


def sign(shown: dict[str, tuple[str, str]]) -> str:
    """The pre-fill shown on the form, signed into a hidden field (so a POST can't claim one)."""
    return signing.dumps({name: list(pair) for name, pair in shown.items()}, salt=SALT, compress=True)


def unsign(token: str) -> dict[str, tuple[str, str]]:
    try:
        data = signing.loads(token or "", salt=SALT)
    except signing.BadSignature:
        return {}
    return {name: (str(pair[0]), str(pair[1])) for name, pair in data.items() if isinstance(pair, list | tuple)}


def sources(form_data: dict, shown: dict[str, tuple[str, str]], values: dict) -> dict:
    """``Submission.field_sources`` for a submitted form: each Submission field with a value, keyed
    by its Submission name (tax IDs as ``tax_ids.<TYPE>``)."""
    out = {}
    for name, value in form_data.items():
        if name in ("not_gst_registered", "gst_declaration", "bank_id_type") or value in ("", None, False):
            continue
        key = SUBMISSION_FIELD.get(name, name)
        if key not in values and not key.startswith("tax_ids."):
            continue
        text = value.isoformat() if hasattr(value, "isoformat") else str(value)
        if name in shown:
            read, doc_type = shown[name]
            if _same(read, text, name):
                out[key] = {"source": "document", "document": doc_type}
            else:
                out[key] = {"source": "edited", "document": doc_type, "read": read}
        else:
            out[key] = {"source": "typed"}
    return out


def waiting(vendor) -> int:
    """How many form fields the documents in so far would pre-fill (status page, reminder)."""
    return len({SUBMISSION_FIELD.get(name, name) for name in suggestions(vendor)})
