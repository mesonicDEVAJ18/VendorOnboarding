"""The vendor onboarding form (issue 2.3, design.pdf §5). Every label is translatable.

The form checks only what a browser form must (choices, lengths, dates), plus the script of
the legal name, trade name and account holder (A–Z only, #89: a name in another script could
never be matched or screened). Whether a required field is missing, or a PAN or IFSC is
malformed, is decided by the pipeline's named checks (stages 1–2), so every outcome traces to
a check and the vendor gets one ordered fix list.

Identifiers are entered in English letters, as bank and tax records are; the
form only trims and upper-cases them.
"""

import re

from django import forms
from django.utils.translation import gettext_lazy as _
from django_countries import countries

from .models import ResubmissionRequest, Submission
from .rules.packs import GSTIN, INDIA, PAN, TAX_ID, tax_value

IDENTIFIER_HELP = _("Use English letters and digits, exactly as on your tax and bank records.")

# Legal name, trade name and account holder (#89): English letters A–Z, digits, spaces and the
# punctuation business names use. No accents or other scripts: a name in Devanagari or Tamil
# normalises to nothing, so it could never be matched or screened. Blank is allowed (stage 1 asks).
ENGLISH_NAME_RE = re.compile(r"[A-Za-z0-9 .,&'()/@+:-]*")
ENGLISH_NAME_ERROR = _("Use English letters A–Z only (no accents or other scripts), as on your bank and tax records.")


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
    # Names the checks match and screen: A–Z only (#89), or they would normalise to nothing.
    ENGLISH_NAMES = ("legal_name", "trade_name", "account_holder_name")
    ID_FIELDS = ("pan", "gstin", "tax_id", "account_number", "account_number_confirm", "bank_id_value")

    def __init__(self, *args, names_checked=None, **kwargs):
        """``names_checked``: the names held to A–Z (default all three); a correction checks only
        the ones it unlocks, so a locked value the vendor can't see never blocks it."""
        super().__init__(*args, **kwargs)
        self.names_checked = [n for n in self.ENGLISH_NAMES if names_checked is None or n in names_checked]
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
        for name in self.names_checked:
            if not ENGLISH_NAME_RE.fullmatch(data.get(name) or ""):
                self.add_error(name, ENGLISH_NAME_ERROR)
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


# --- Corrections (issue 3.2) -------------------------------------------------------------

# Form fields whose value is copied straight from the Submission column of the same name.
PLAIN_FIELDS = (
    "legal_name", "trade_name", "entity_type", "country", "address", "postal_code", "registration_number",
    "contact_name", "phone", "bank_country", "account_holder_name", "currency", "account_number",
    "account_number_confirm", "bank_id_type", "bank_id_value", "insurance_expiry", "trc_expiry",
)

GST_FIELDS = ["gstin", "not_gst_registered", "gst_declaration"]

# The Submission columns each form field writes (see VendorForm.submission_fields).
_WRITES = {
    "pan": ["tax_ids"], "tax_id": ["tax_ids"],
    "gstin": ["tax_ids", "gst_registered", "gst_declaration"],
    "not_gst_registered": ["tax_ids", "gst_registered", "gst_declaration"],
    "gst_declaration": ["tax_ids", "gst_registered", "gst_declaration"],
    "state_in": ["state_region"], "state_region": ["state_region"],
}


def initial_from(submission) -> dict:
    """A submission as form data: the inverse of ``VendorForm.submission_fields``."""
    india = submission.country == INDIA.code
    data = {}
    for name in PLAIN_FIELDS:
        value = getattr(submission, name)
        data[name] = value.isoformat() if hasattr(value, "isoformat") else (value or "")
    data.update({
        "pan": tax_value(submission, PAN),
        "gstin": tax_value(submission, GSTIN),
        "tax_id": tax_value(submission, TAX_ID),
        "state_in": submission.state_region if india else "",
        "state_region": "" if india else submission.state_region,
        "not_gst_registered": india and not submission.gst_registered,
        "gst_declaration": submission.gst_declaration,
    })
    return data


def form_fields_for(flag: str, country: str) -> list[str]:
    """The form fields that answer one flagged name (``CheckResult.fields``).

    Documents arrive by email and the contact email is the invited address, so
    neither has a form field.
    """
    if flag.startswith("documents") or flag == "contact_email":
        return []
    if flag == "state_region":
        return ["state_in"] if country == INDIA.code else ["state_region"]
    if flag == "tax_ids.PAN":
        return ["pan"]
    if flag == "tax_ids.TAX_ID":
        return ["tax_id"]
    if flag in ("tax_ids.GSTIN", "gst_declaration"):
        return list(GST_FIELDS)  # a GSTIN, or the not-registered declaration instead
    return [flag] if flag in PLAIN_FIELDS else []


def unlocked_fields(flags, country: str) -> list[str]:
    """The form fields a correction may change, in form order."""
    wanted = {name for flag in flags for name in form_fields_for(flag, country)}
    return [name for name in VendorForm.base_fields if name in wanted]


def correction_values(submission, post, unlocked, *, contact_email):
    """Bind a correction: every field keeps ``submission``'s value except the unlocked ones.

    Returns ``(form, values)``; ``values`` is None while the form has errors. Locked
    fields are never read from ``post``, so a forged field changes nothing.
    """
    data = initial_from(submission)
    for name in unlocked:
        data[name] = post.get(name)  # an unticked checkbox is absent: False
    form = VendorForm(data, names_checked=unlocked)
    if not form.is_valid():
        return form, None
    posted = form.submission_fields(contact_email=contact_email)
    writes = {column for name in unlocked for column in _WRITES.get(name, [name])}
    from .pipeline import SUBMISSION_FIELDS  # pipeline imports the engine; keep forms light

    values = {name: getattr(submission, name) for name in SUBMISSION_FIELDS}
    values.update({column: posted[column] for column in writes})
    return form, values


# --- Resubmission requests (issue 3.3) ---------------------------------------------------

SECTION_LABELS = {
    ResubmissionRequest.Section.COMPANY: _("Company details"),
    ResubmissionRequest.Section.CONTACT: _("Contact"),
    ResubmissionRequest.Section.TAX: _("Tax IDs"),
    ResubmissionRequest.Section.BANK: _("Bank account"),
    ResubmissionRequest.Section.DOCUMENTS: _("Document dates"),
}


class ResubmissionRequestForm(forms.Form):
    """What the vendor wants to change outside the fix list, and why. Granted automatically."""

    sections = forms.MultipleChoiceField(
        label=_("What do you need to change?"), choices=list(SECTION_LABELS.items()),
        widget=forms.CheckboxSelectMultiple,
        error_messages={"required": _("Choose at least one section.")},
    )
    reason = forms.CharField(
        label=_("Why?"), max_length=1000, widget=forms.Textarea(attrs={"rows": 4}),
        help_text=_("One or two sentences, for example: we moved our account to another bank."),
        error_messages={"required": _("Tell us why, in a sentence or two.")},
    )

    def clean_reason(self):
        reason = " ".join(self.cleaned_data["reason"].split())
        if not reason:
            raise forms.ValidationError(_("Tell us why, in a sentence or two."))
        return reason


class RenewalForm(forms.Form):
    """The renewal link's form (issue 5.4): one new expiry date per document up for renewal.

    ``rows`` is [(Renewal, label)]. A new date must be after today and after the date on record.
    """

    def __init__(self, *args, rows, today, **kwargs):
        super().__init__(*args, **kwargs)
        self.rows, self.today = rows, today
        for renewal, label in rows:
            self.fields[f"expiry_{renewal.doc_type}"] = forms.DateField(
                label=_("New expiry date of your %(doc)s") % {"doc": label},
                widget=forms.DateInput(attrs={"type": "date"}),
                error_messages={"required": _("Enter the new expiry date."), "invalid": _("Enter a valid date.")},
            )

    def clean(self):
        data = super().clean()
        for renewal, _label in self.rows:
            name = f"expiry_{renewal.doc_type}"
            value = data.get(name)
            if value is None:
                continue
            if value <= self.today or value <= renewal.expires_on:
                self.add_error(name, _("Enter a date after the current expiry date and after today."))
        return data

    def dates(self) -> dict:
        """{doc type: new expiry date}."""
        return {renewal.doc_type: self.cleaned_data[f"expiry_{renewal.doc_type}"] for renewal, _label in self.rows}
