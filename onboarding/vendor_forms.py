"""The vendor onboarding form (issue 2.3, design.pdf §5). Every label is translatable.

The form checks only what a browser form must (choices, lengths, dates). Whether
a required field is missing, or a PAN or IFSC is malformed, is decided by the
pipeline's named checks (stages 1–2), so every outcome traces to a check and the
vendor gets one ordered fix list.

Identifiers are entered in English letters, as bank and tax records are; the
form only trims and upper-cases them.
"""

from django import forms
from django.utils.translation import gettext_lazy as _
from django_countries import countries

from .models import Submission
from .rules.packs import GSTIN, INDIA, PAN, TAX_ID

IDENTIFIER_HELP = _("Use English letters and digits, exactly as on your tax and bank records.")


def _blank(label):
    return [("", label)]


def _upper_id(value: str) -> str:
    """Trim, drop inner spaces and upper-case an identifier."""
    return "".join((value or "").split()).upper()


class VendorForm(forms.Form):
    # --- Company ---------------------------------------------------------------------
    legal_name = forms.CharField(label=_("Legal name"), max_length=255, required=False,
                                 help_text=_("As registered. Use English letters."))
    trade_name = forms.CharField(label=_("Trade name"), max_length=255, required=False)
    entity_type = forms.ChoiceField(label=_("Entity type"), required=False,
                                    choices=_blank(_("Choose…")) + list(Submission.EntityType.choices))
    country = forms.ChoiceField(label=_("Country of registration"), required=False, initial="IN")
    state_in = forms.ChoiceField(label=_("State"), required=False,
                                 choices=_blank(_("Choose…")) + [(s, s) for s in INDIA.states])
    state_region = forms.CharField(label=_("State or region"), max_length=100, required=False)
    address = forms.CharField(label=_("Registered address"), required=False,
                              widget=forms.Textarea(attrs={"rows": 3}))
    postal_code = forms.CharField(label=_("Postal code"), max_length=20, required=False)
    registration_number = forms.CharField(
        label=_("Company registration number"), max_length=64, required=False,
        help_text=_("CIN or LLPIN in India. Required for companies and LLPs."),
    )

    # --- Contact ---------------------------------------------------------------------
    contact_name = forms.CharField(label=_("Contact name"), max_length=255, required=False)
    phone = forms.CharField(label=_("Phone"), max_length=32, required=False,
                            help_text=_("International format, for example +91 98765 43210."))

    # --- Tax -------------------------------------------------------------------------
    pan = forms.CharField(label=_("PAN"), max_length=20, required=False, help_text=IDENTIFIER_HELP)
    gstin = forms.CharField(label=_("GSTIN"), max_length=30, required=False, help_text=IDENTIFIER_HELP)
    not_gst_registered = forms.BooleanField(label=_("Not registered for GST"), required=False)
    gst_declaration = forms.BooleanField(
        label=_("I declare that this business is not registered for GST, and will send the signed "
                "declaration as the GST document."),
        required=False,
    )
    tax_id = forms.CharField(label=_("National tax ID"), max_length=64, required=False, help_text=IDENTIFIER_HELP)

    # --- Bank ------------------------------------------------------------------------
    bank_country = forms.ChoiceField(label=_("Bank country"), required=False, initial="IN")
    account_holder_name = forms.CharField(label=_("Account holder name"), max_length=255, required=False,
                                          help_text=_("Exactly as the bank shows it."))
    currency = forms.CharField(label=_("Currency"), max_length=3, required=False, initial="INR",
                               help_text=_("3-letter code, for example INR, USD, EUR."))
    account_number = forms.CharField(label=_("Account number or IBAN"), max_length=64, required=False,
                                     widget=forms.TextInput(attrs={"autocomplete": "off", "class": "mono"}))
    account_number_confirm = forms.CharField(
        label=_("Account number again"), max_length=64, required=False,
        widget=forms.TextInput(attrs={"autocomplete": "off", "class": "mono"}),
        help_text=_("Type it again rather than pasting, so a typo shows up."),
    )
    bank_id_type = forms.ChoiceField(label=_("Bank identifier type"), required=False,
                                     choices=_blank(_("Choose…")) + list(Submission.BankIdType.choices),
                                     initial=Submission.BankIdType.IFSC)
    bank_id_value = forms.CharField(label=_("Bank identifier"), max_length=64, required=False,
                                    help_text=_("IFSC in India; SWIFT/BIC, routing number or sort code elsewhere."),
                                    widget=forms.TextInput(attrs={"class": "mono"}))

    # --- Documents (files arrive by email; only expiry dates are entered here) --------
    insurance_expiry = forms.DateField(label=_("Insurance certificate expires on"), required=False,
                                       widget=forms.DateInput(attrs={"type": "date"}))
    trc_expiry = forms.DateField(label=_("Tax residency certificate expires on"), required=False,
                                 widget=forms.DateInput(attrs={"type": "date"}))

    OPTIONAL = frozenset({"trade_name"})
    ID_FIELDS = ("pan", "gstin", "tax_id", "account_number", "account_number_confirm", "bank_id_value")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        country_choices = _blank(_("Choose…")) + list(countries)
        self.fields["country"].choices = country_choices
        self.fields["bank_country"].choices = country_choices
        for name in ("pan", "gstin", "tax_id"):
            self.fields[name].widget.attrs.update({"class": "mono", "autocapitalize": "characters",
                                                   "spellcheck": "false"})

    def clean(self):
        data = super().clean()
        for name in self.ID_FIELDS:
            data[name] = _upper_id(data.get(name, ""))
        data["currency"] = (data.get("currency") or "").strip().upper()
        for name in ("legal_name", "trade_name", "contact_name", "account_holder_name", "phone",
                     "postal_code", "registration_number", "state_region"):
            data[name] = " ".join((data.get(name) or "").split())
        data["registration_number"] = data["registration_number"].upper()
        return data

    def submission_fields(self, *, contact_email: str) -> dict:
        """The cleaned values as ``Submission`` field values. The contact email is
        always the invited address, whatever was posted."""
        data = self.cleaned_data
        india = data["country"] == INDIA.code
        if india:
            tax_ids = [{"type": PAN, "value": data["pan"]}]
            if not data["not_gst_registered"]:
                tax_ids.append({"type": GSTIN, "value": data["gstin"]})
        else:
            tax_ids = [{"type": TAX_ID, "value": data["tax_id"]}]
        tax_ids = [item for item in tax_ids if item["value"]]
        return {
            "legal_name": data["legal_name"],
            "trade_name": data["trade_name"],
            "entity_type": data["entity_type"],
            "country": data["country"],
            "state_region": data["state_in"] if india else data["state_region"],
            "address": data["address"].strip(),
            "postal_code": data["postal_code"],
            "registration_number": data["registration_number"],
            "contact_name": data["contact_name"],
            "phone": data["phone"],
            "contact_email": contact_email,
            "tax_ids": tax_ids,
            "gst_registered": not (india and data["not_gst_registered"]),
            "gst_declaration": bool(india and data["not_gst_registered"] and data["gst_declaration"]),
            "bank_country": data["bank_country"],
            "account_holder_name": data["account_holder_name"],
            "currency": data["currency"],
            "account_number": data["account_number"],
            "account_number_confirm": data["account_number_confirm"],
            "bank_id_type": data["bank_id_type"],
            "bank_id_value": data["bank_id_value"],
            "insurance_expiry": data["insurance_expiry"] if india else None,
            "trc_expiry": None if india else data["trc_expiry"],
        }
