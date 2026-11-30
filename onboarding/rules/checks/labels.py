"""Vendor-facing names for submission fields, used in fix messages (translatable)."""

from django.utils.translation import gettext_lazy as _

FIELD_LABELS = {
    "legal_name": _("Legal name"),
    "trade_name": _("Trade name"),
    "entity_type": _("Entity type"),
    "country": _("Country of registration"),
    "state_region": _("State"),
    "address": _("Registered address"),
    "postal_code": _("Postal code"),
    "registration_number": _("Company registration number"),
    "contact_name": _("Contact name"),
    "phone": _("Phone"),
    "contact_email": _("Email"),
    "gst_declaration": _("GST declaration"),
    "bank_country": _("Bank country"),
    "account_holder_name": _("Account holder name"),
    "currency": _("Currency"),
    "account_number": _("Account number"),
    "account_number_confirm": _("Account number again"),
    "bank_id_type": _("Bank identifier type"),
    "bank_id_value": _("Bank identifier"),
    "insurance_expiry": _("Insurance expiry date"),
    "trc_expiry": _("Tax residency certificate expiry date"),
    "tax_ids.PAN": _("PAN"),
    "tax_ids.GSTIN": _("GSTIN"),
    "tax_ids.TAX_ID": _("National tax ID"),
}


def label(field: str) -> str:
    return str(FIELD_LABELS.get(field, field))


def labels(fields) -> str:
    return ", ".join(label(f) for f in fields)
