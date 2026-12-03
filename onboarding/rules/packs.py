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


# Countries whose bank accounts are IBANs, with each country's IBAN length in characters (#89): an
# IBAN must pass mod-97 and have its country's length. Source: SWIFT IBAN Registry (ISO 13616),
# checked 2026-12.
IBAN_LENGTHS = {
    "AD": 24, "AE": 23, "AL": 28, "AT": 20, "AZ": 28, "BA": 20, "BE": 16, "BG": 22, "BH": 22, "BR": 29,
    "BY": 28, "CH": 21, "CR": 22, "CY": 28, "CZ": 24, "DE": 22, "DK": 18, "DO": 28, "EE": 20, "EG": 29,
    "ES": 24, "FI": 18, "FO": 18, "FR": 27, "GB": 22, "GE": 22, "GI": 23, "GL": 18, "GR": 27, "GT": 28,
    "HR": 21, "HU": 28, "IE": 22, "IL": 23, "IQ": 23, "IS": 26, "IT": 27, "JO": 30, "KW": 30, "KZ": 20,
    "LB": 28, "LC": 32, "LI": 21, "LT": 20, "LU": 20, "LV": 21, "MC": 27, "MD": 24, "ME": 22, "MK": 19,
    "MR": 27, "MT": 31, "MU": 30, "NL": 18, "NO": 15, "PK": 24, "PL": 28, "PS": 29, "PT": 25, "QA": 29,
    "RO": 24, "RS": 22, "SA": 24, "SC": 31, "SE": 24, "SI": 19, "SK": 24, "SM": 27, "ST": 25, "SV": 28,
    "TL": 23, "TN": 24, "TR": 26, "UA": 29, "VA": 22, "VG": 24, "XK": 20,
}
IBAN_COUNTRIES = frozenset(IBAN_LENGTHS)


# --- Contact details (RISK_SHARED_CONTACT, #89) -------------------------------------------------
# Address abbreviations written out before two addresses are compared, so "12 Lake Rd" is
# "12 Lake Road". Source: India Post addressing guidelines and common usage, checked 2026-12.
ADDRESS_ABBREVIATIONS = {
    "rd": "road", "st": "street", "ave": "avenue", "flr": "floor", "opp": "opposite", "nr": "near",
    "bldg": "building",
}
# Gmail ignores dots in the local part, and googlemail.com is the same mailbox (Google's Gmail
# help, checked 2026-12). Every provider's "+tag" is dropped.
GMAIL_DOMAINS = frozenset({"gmail.com", "googlemail.com"})


def tax_value(submission, tax_type: str) -> str:
    """The declared value for ``tax_type`` ("" if none)."""
    for item in submission.tax_ids or []:
        if isinstance(item, dict) and item.get("type") == tax_type:
            return str(item.get("value") or "")
    return ""


# --- Reading documents (issue 11.4) ------------------------------------------------------------
# What each document type prints, as found on the issuers' own formats (checked 2026-12): the
# Income Tax Department's PAN card, GSTN's Form GST REG-06, a bank's cheque or letter, the
# Ministry of MSME's Udyam certificate, an insurer's certificate, a foreign tax authority's TRC.
# Markers are whole words or phrases, any case; a document's type read is the type with the most
# markers found (a tie reads as no type).
DOCUMENT_MARKERS = {
    DocumentType.PAN: ("INCOME TAX DEPARTMENT", "PERMANENT ACCOUNT NUMBER"),
    DocumentType.GST: ("GST REG-06", "GOODS AND SERVICES TAX", "CONSTITUTION OF BUSINESS",
                       "PRINCIPAL PLACE OF BUSINESS"),
    DocumentType.BANK: ("IFSC", "MICR", "A/C NO", "ACCOUNT NO", "ACCOUNT HOLDER", "IBAN", "SWIFT", "CHEQUE",
                        "BANK CONFIRMATION", "BANK STATEMENT"),
    DocumentType.MSME: ("UDYAM", "MICRO, SMALL AND MEDIUM ENTERPRISES", "TYPE OF ENTERPRISE"),
    DocumentType.INSURANCE: ("CERTIFICATE OF INSURANCE", "INSURANCE CERTIFICATE", "POLICY NO", "POLICY NUMBER",
                             "INSURED", "PERIOD OF INSURANCE"),
    DocumentType.TRC: ("TAX RESIDENCY", "CERTIFICATE OF RESIDENCE", "RESIDENCE FOR TAX PURPOSES",
                       "ANSASSIGKEITSBESCHEINIGUNG"),
}

# Labelled fields: "Label: value" (or the value on the next line). Longest label wins.
FIELD_LABELS = {
    "name": ("NAME",),
    "legal_name": ("LEGAL NAME", "LEGAL NAME OF BUSINESS"),
    "trade_name": ("TRADE NAME, IF ANY", "TRADE NAME"),
    "constitution": ("CONSTITUTION OF BUSINESS",),
    "address": ("ADDRESS OF PRINCIPAL PLACE OF BUSINESS", "ADDRESS"),
    "holder": ("ACCOUNT HOLDER", "ACCOUNT HOLDER NAME", "NAME OF ACCOUNT HOLDER", "A/C HOLDER", "ACCOUNT NAME"),
    "enterprise_name": ("NAME OF ENTERPRISE",),
    "enterprise_type": ("TYPE OF ENTERPRISE",),
    "insured": ("INSURED", "NAME OF THE INSURED", "INSURED NAME"),
    "policy": ("POLICY NO", "POLICY NUMBER"),
    "period": ("PERIOD OF INSURANCE", "PERIOD OF COVER", "POLICY PERIOD"),
    "country": ("COUNTRY OF RESIDENCE", "COUNTRY"),
    "tax_id": ("TAX ID", "TAX IDENTIFICATION NUMBER", "TIN", "TAX NUMBER", "STEUERNUMMER"),
    "valid_until": ("VALID UNTIL", "VALID TO", "VALID TILL", "VALIDITY"),
    # The PAN card of a company, firm or trust (decided with the user: read, not compared).
    "incorporated": ("DATE OF INCORPORATION/FORMATION", "DATE OF INCORPORATION", "DATE OF FORMATION"),
}

# GST REG-06 "Constitution of Business" → the entity types it fits.
CONSTITUTION_ENTITY = {
    "PRIVATE LIMITED COMPANY": {E.COMPANY}, "PUBLIC LIMITED COMPANY": {E.COMPANY},
    "PUBLIC SECTOR UNDERTAKING": {E.COMPANY}, "UNLIMITED COMPANY": {E.COMPANY},
    "FOREIGN COMPANY": {E.COMPANY}, "LIMITED LIABILITY PARTNERSHIP": {E.LLP_PARTNERSHIP},
    "PARTNERSHIP": {E.LLP_PARTNERSHIP}, "PROPRIETORSHIP": {E.SOLE_PROPRIETOR, E.INDIVIDUAL},
    # The other PAN holder types (#89).
    "HINDU UNDIVIDED FAMILY": {E.HUF}, "TRUST": {E.TRUST}, "SOCIETY/ CLUB/ TRUST/ AOP": {E.TRUST, E.AOP},
    "SOCIETY/CLUB/TRUST/AOP": {E.TRUST, E.AOP}, "GOVERNMENT DEPARTMENT": {E.GOVERNMENT},
    "LOCAL AUTHORITY": {E.LOCAL_AUTHORITY}, "STATUTORY BODY": {E.GOVERNMENT, E.AJP},
}

# Udyam numbers carry a two-letter state code (UDYAM-MH-27-…): the vehicle registration letters.
UDYAM_STATES = {
    "JK": "Jammu and Kashmir", "HP": "Himachal Pradesh", "PB": "Punjab", "CH": "Chandigarh", "UK": "Uttarakhand",
    "HR": "Haryana", "DL": "Delhi", "RJ": "Rajasthan", "UP": "Uttar Pradesh", "BR": "Bihar", "SK": "Sikkim",
    "AR": "Arunachal Pradesh", "NL": "Nagaland", "MN": "Manipur", "MZ": "Mizoram", "TR": "Tripura",
    "ML": "Meghalaya", "AS": "Assam", "WB": "West Bengal", "JH": "Jharkhand", "OD": "Odisha",
    "CG": "Chhattisgarh", "MP": "Madhya Pradesh", "GJ": "Gujarat",
    "DD": "Dadra and Nagar Haveli and Daman and Diu", "DN": "Dadra and Nagar Haveli and Daman and Diu",
    "MH": "Maharashtra", "KA": "Karnataka", "GA": "Goa", "LD": "Lakshadweep", "KL": "Kerala",
    "TN": "Tamil Nadu", "PY": "Puducherry", "AN": "Andaman and Nicobar Islands", "TS": "Telangana",
    "AP": "Andhra Pradesh", "LA": "Ladakh",
}

# Government certificates should come from the issuer's portal, not an editor (DOC_METADATA).
# Image editors and online PDF editors, matched as words in the PDF's Producer or Creator (2026-12).
CERTIFICATE_TYPES = (DocumentType.PAN, DocumentType.GST, DocumentType.MSME, DocumentType.TRC)
EDITORS = ("PHOTOSHOP", "GIMP", "CANVA", "ILOVEPDF", "SMALLPDF", "SEJDA", "PDFESCAPE", "PDF CANDY", "PDFFILLER",
           "DOCFLY", "PIXLR", "PAINT.NET", "MICROSOFT PAINT", "ONLINE2PDF", "PDF2GO", "SODA PDF", "AFFINITY PHOTO",
           "PHOTOPEA", "PDFELEMENT", "FOXIT PHANTOMPDF", "PDF-XCHANGE EDITOR", "INKSCAPE")
