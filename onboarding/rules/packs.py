"""Country rule packs (design.pdf §5).

One schema covers every vendor; the country of registration picks a pack that
says which identifiers and documents are required and how they are validated.
India is the first full pack; ``GENERIC`` covers every other country. A new
country is a new ``RulePack`` here, never a schema change.
"""

from dataclasses import dataclass, field

from django.utils.translation import gettext_lazy as _

from ..models import DocumentType, Submission

E = Submission.EntityType
B = Submission.BankIdType

PAN, GSTIN, TAX_ID = "PAN", "GSTIN", "TAX_ID"


@dataclass(frozen=True)
class TaxSlot:
    """One tax identifier the pack asks for. Stored in ``Submission.tax_ids`` as {"type", "value"}."""

    type: str
    label: str
    example: str = ""
    help: str = ""


@dataclass(frozen=True)
class DocumentRule:
    type: str
    label: str
    required: bool = True
    expiry_required: bool = False

    @property
    def expiry_field(self) -> str | None:
        return EXPIRY_FIELDS.get(self.type)


# Submission column that holds each document type's expiry date (entered on the form).
EXPIRY_FIELDS = {DocumentType.INSURANCE: "insurance_expiry", DocumentType.TRC: "trc_expiry"}

# Fields every pack requires. Packs add their own (tax slots, state, registration number…).
BASE_FIELDS = (
    "legal_name", "entity_type", "country", "address",
    "contact_name", "phone", "contact_email",
    "bank_country", "account_holder_name", "currency",
    "account_number", "account_number_confirm", "bank_id_type", "bank_id_value",
)


@dataclass(frozen=True)
class RulePack:
    code: str
    name: str
    tax_slots: tuple[TaxSlot, ...]
    documents: tuple[DocumentRule, ...]
    bank_id_types: tuple[str, ...]
    extra_fields: tuple[str, ...] = ()
    currency: str = ""
    # Entity types that must give a company registration number.
    registration_required_for: frozenset[str] = frozenset()
    # State name -> GST state code (India); empty means free-text state.
    states: dict[str, str] = field(default_factory=dict)

    def required_fields(self, submission) -> list[str]:
        fields = [*BASE_FIELDS, *self.extra_fields]
        if submission.entity_type in self.registration_required_for:
            fields.append("registration_number")
        return fields

    def required_tax_types(self, submission) -> list[str]:
        if self.code == "IN":
            return [PAN, GSTIN] if submission.gst_registered else [PAN]
        return [slot.type for slot in self.tax_slots]

    def document_rule(self, doc_type) -> DocumentRule | None:
        return next((rule for rule in self.documents if rule.type == doc_type), None)

    @property
    def required_documents(self) -> list[DocumentRule]:
        return [rule for rule in self.documents if rule.required]

    @property
    def document_types(self) -> list[str]:
        return [rule.type for rule in self.documents]


# GST state codes (first two digits of a GSTIN). 25 (Daman and Diu) merged into 26 in 2020.
INDIA_STATES = {
    "Jammu and Kashmir": "01", "Himachal Pradesh": "02", "Punjab": "03", "Chandigarh": "04",
    "Uttarakhand": "05", "Haryana": "06", "Delhi": "07", "Rajasthan": "08", "Uttar Pradesh": "09",
    "Bihar": "10", "Sikkim": "11", "Arunachal Pradesh": "12", "Nagaland": "13", "Manipur": "14",
    "Mizoram": "15", "Tripura": "16", "Meghalaya": "17", "Assam": "18", "West Bengal": "19",
    "Jharkhand": "20", "Odisha": "21", "Chhattisgarh": "22", "Madhya Pradesh": "23", "Gujarat": "24",
    "Dadra and Nagar Haveli and Daman and Diu": "26", "Maharashtra": "27", "Karnataka": "29",
    "Goa": "30", "Lakshadweep": "31", "Kerala": "32", "Tamil Nadu": "33", "Puducherry": "34",
    "Andaman and Nicobar Islands": "35", "Telangana": "36", "Andhra Pradesh": "37", "Ladakh": "38",
}

INDIA = RulePack(
    code="IN",
    name="India",
    tax_slots=(
        TaxSlot(PAN, _("PAN"), "ABCDE1234F", _("10 characters, as printed on the PAN card.")),
        TaxSlot(GSTIN, _("GSTIN"), "27ABCDE1234F1Z5", _("15 characters, from the GST certificate.")),
    ),
    documents=(
        DocumentRule(DocumentType.PAN, _("PAN card")),
        DocumentRule(DocumentType.GST, _("GST certificate, or the declaration if not registered")),
        DocumentRule(DocumentType.BANK, _("Cancelled cheque or bank letter")),
        DocumentRule(DocumentType.MSME, _("MSME certificate"), required=False),
        DocumentRule(DocumentType.INSURANCE, _("Insurance certificate"), required=False, expiry_required=True),
    ),
    bank_id_types=(B.IFSC,),
    extra_fields=("state_region", "postal_code"),
    currency="INR",
    registration_required_for=frozenset({E.COMPANY, E.LLP_PARTNERSHIP}),
    states=INDIA_STATES,
)

GENERIC = RulePack(
    code="GENERIC",
    name="Other countries",
    tax_slots=(TaxSlot(TAX_ID, _("National tax ID"), "", _("Your company's tax number where it is registered.")),),
    documents=(
        DocumentRule(DocumentType.TRC, _("Tax residency certificate"), expiry_required=True),
        DocumentRule(DocumentType.BANK, _("Bank letter or statement header")),
    ),
    bank_id_types=(B.SWIFT, B.ROUTING, B.SORT_CODE),
)

PACKS = {INDIA.code: INDIA}


def pack_for(country: str) -> RulePack:
    """The pack for an ISO 3166-1 alpha-2 country code; GENERIC for any other."""
    return PACKS.get((country or "").upper(), GENERIC)


# Countries whose bank accounts are IBANs (the account number must pass mod-97).
IBAN_COUNTRIES = frozenset(
    "AD AE AL AT AZ BA BE BG BH BR BY CH CR CY CZ DE DK DO EE EG ES FI FO FR GB GE GI GL GR GT HR HU "
    "IE IL IQ IS IT JO KW KZ LB LC LI LT LU LV MC MD ME MK MR MT MU NL NO PK PL PS PT QA RO RS SA SC "
    "SE SI SK SM ST SV TL TN TR UA VA VG XK".split()
)


def tax_value(submission, tax_type: str) -> str:
    """The declared value for ``tax_type`` ("" if none)."""
    for item in submission.tax_ids or []:
        if isinstance(item, dict) and item.get("type") == tax_type:
            return str(item.get("value") or "")
    return ""
