"""Stage 2 · Format: tax IDs, bank identifier, account number, email and phone.

A blank value is n/a here ("nothing to check"): stage 1 already asks for it, and
the vendor gets one fix item per problem, not two.
"""

from django.utils.translation import gettext as _
from django_countries import countries

from ...models import ReferenceList, Stage
from .. import validators as v
from ..engine import check, fix, na, passed
from ..packs import GSTIN, IBAN_COUNTRIES, INDIA, PAN, TAX_ID


def _not_applicable(why):
    return na(f"Not applicable: {why}.")


@check("FORMAT_PAN", Stage.FORMAT, title="PAN format",
       rule="The PAN is 5 letters, 4 digits and 1 letter (AAAAA9999A); otherwise → fix.",
       authority="Income Tax Department (PAN structure)", kind="Structure",
       outcomes=("pass", "na", "fix"), packs=("IN",),
       reads=("tax_ids.PAN",))
def format_pan(ctx):
    if ctx.pack is not INDIA:
        return _not_applicable("PAN is for the India pack")
    pan = ctx.tax(PAN)
    if not pan:
        return na("No PAN to check (stage 1 asks for it).")
    if not v.is_pan(pan):
        return fix(
            _("Your PAN should be 10 characters: 5 letters, 4 digits, 1 letter (like ABCDE1234F)."),
            f"PAN {pan!r} fails AAAAA9999A.", fields=["tax_ids.PAN"], value=pan,
        )
    return passed(f"PAN {pan} matches AAAAA9999A.", value=pan)


@check("FORMAT_GSTIN", Stage.FORMAT, title="GSTIN format and check digit",
       rule="The GSTIN is 15 characters in the GSTIN pattern with a valid mod-36 check digit; otherwise → fix.",
       authority="GSTN / CBIC (GSTIN structure)", kind="Structure",
       outcomes=("pass", "na", "fix"), packs=("IN",),
       reads=("tax_ids.GSTIN", "gst_registered"))
def format_gstin(ctx):
    if ctx.pack is not INDIA:
        return _not_applicable("GSTIN is for the India pack")
    gstin = ctx.tax(GSTIN)
    if not gstin:
        return na("No GSTIN to check" + ("" if ctx.submission.gst_registered else " (not GST-registered)") + ".")
    if not v.gstin_pattern_ok(gstin):
        return fix(
            _("Your GSTIN should be 15 characters, like 27ABCDE1234F1Z5."),
            f"GSTIN {gstin!r} fails the pattern.", fields=["tax_ids.GSTIN"], value=gstin,
        )
    expected = v.gstin_check_char(gstin[:14])
    if gstin[14] != expected:
        return fix(
            _("Your GSTIN's last character doesn't match the rest. Check it against your GST certificate."),
            f"GSTIN check digit is {gstin[14]}, expected {expected}.", fields=["tax_ids.GSTIN"],
            value=gstin, expected_check=expected,
        )
    return passed(f"GSTIN {gstin}: pattern and check digit valid.", value=gstin)


@check("FORMAT_TAX_ID", Stage.FORMAT, title="National tax ID format",
       rule="The national tax ID is 4–30 English letters, digits and . / -; otherwise → fix.",
       authority="The country's tax authority (generic pattern)", kind="Structure",
       outcomes=("pass", "na", "fix"), packs=("GENERIC",),
       reads=("tax_ids.TAX_ID",))
def format_tax_id(ctx):
    if ctx.pack is INDIA:
        return _not_applicable("India uses PAN and GSTIN")
    value = ctx.tax(TAX_ID)
    if not value:
        return na("No tax ID to check (stage 1 asks for it).")
    if not v.is_tax_id(value):
        return fix(
            _("Your tax ID should use English letters and digits only (4 to 30 characters)."),
            f"Tax ID {value!r} has characters outside A–Z, 0–9, ./-.", fields=["tax_ids.TAX_ID"], value=value,
        )
    return passed(f"Tax ID {value} uses allowed characters.", value=value)


@check("FORMAT_BANK_ID", Stage.FORMAT, title="Bank identifier format",
       rule="The bank identifier is a type the pack accepts and well formed (IFSC pattern, SWIFT 8 or 11 characters, ABA routing checksum, sort code); an IFSC must be a branch on the RBI IFSC list in use; otherwise → fix.",
       authority="RBI (IFSC list); SWIFT (ISO 9362); ABA; Pay.UK", kind="List / Structure",
       outcomes=("pass", "na", "fix"),
       reads=("bank_id_type", "bank_id_value"), lists=("ifsc",))
def format_bank_id(ctx):
    sub = ctx.submission
    kind, value = sub.bank_id_type, sub.bank_id_value
    if not kind or not value:
        return na("No bank identifier to check (stage 1 asks for it).")
    if kind not in ctx.pack.bank_id_types:
        allowed = ", ".join(t.upper() for t in ctx.pack.bank_id_types)
        return fix(
            _("For this country, give your bank's %(allowed)s.") % {"allowed": allowed},
            f"Bank ID type {kind} not accepted by the {ctx.pack.name} pack (allowed: {allowed}).",
            fields=["bank_id_type", "bank_id_value"], type=kind, allowed=list(ctx.pack.bank_id_types),
        )
    valid = v.BANK_ID_VALIDATORS.get(kind, lambda _: bool(value))(value)
    if not valid:
        examples = {"ifsc": "HDFC0001234", "swift": "DEUTDEFF or DEUTDEFF500", "routing": "021000021",
                    "sort_code": "12-34-56"}
        return fix(
            _("Your %(type)s doesn't look right. It should look like %(example)s.")
            % {"type": sub.get_bank_id_type_display(), "example": examples.get(kind, "")},
            f"{kind.upper()} {value!r} fails its format.", fields=["bank_id_value"], type=kind, value=value,
        )
    if kind == "ifsc":
        return _ifsc_in_list(ctx, value)
    return passed(f"{kind.upper()} {value} is well formed.", type=kind, value=value)


def _ifsc_in_list(ctx, value):
    """A well-formed IFSC must also be a branch on the RBI list in use (issue #88)."""
    listed = ctx.lists.label(ReferenceList.Kind.IFSC)
    if listed is None:
        return passed(f"IFSC {value} is well formed. Not checked against the RBI IFSC list: no list imported.",
                      type="ifsc", value=value, ifsc_list=None)
    branch = ctx.lists.ifsc(value)
    if branch is None:
        return fix(
            _("We couldn't find IFSC %(value)s in the RBI's list of bank branches. Check it on your cheque "
              "or bank letter.") % {"value": value},
            f"IFSC {value} is not on the {listed} list.", fields=["bank_id_value"],
            type="ifsc", value=value, ifsc_list=listed,
        )
    place = ", ".join(p for p in (branch.branch, branch.city) if p)
    return passed(f"IFSC {value} is {branch.bank}, {place} on the {listed} list.", type="ifsc", value=value,
                  ifsc_list=listed, bank=branch.bank, branch=branch.branch, city=branch.city, state=branch.state,
                  micr=branch.micr)


@check("FORMAT_ACCOUNT_NUMBER", Stage.FORMAT, title="Account number or IBAN format",
       rule="An Indian account number is 9–18 digits; in an IBAN country it is a valid IBAN (mod-97) with its country's length; elsewhere English letters and digits; otherwise → fix.",
       authority="Indian bank practice; ISO 13616 / SWIFT IBAN registry", kind="Structure",
       outcomes=("pass", "na", "fix"),
       reads=("account_number", "bank_country"))
def format_account_number(ctx):
    sub = ctx.submission
    number = sub.account_number
    if not number:
        return na("No account number to check (stage 1 asks for it).")
    if sub.bank_country in IBAN_COUNTRIES:
        if not v.is_iban(number):
            return fix(
                _("Accounts in this country use an IBAN. Check yours: it starts with the country code and "
                  "2 check digits."),
                f"{number!r} is not a valid IBAN (pattern or mod-97).", fields=["account_number", "account_number_confirm"],
                value=number, bank_country=sub.bank_country,
            )
        length, expected = v.iban_length(number)
        if length != expected:  # mod-97 passes at any length (#89); None: a prefix with no IBAN
            prefix = v.compact(number)[:2]
            return fix(
                _("An IBAN from %(country)s has %(expected)s characters, but yours has %(length)s. Check it on "
                  "your bank statement.") % {"country": str(countries.name(prefix) or prefix), "expected": expected,
                                             "length": length}
                if expected else
                _("%(prefix)s is not a country that uses IBANs. Check the first 2 letters of your IBAN.")
                % {"prefix": prefix},
                f"IBAN {number!r} has {length} characters; {prefix} IBANs have "
                f"{expected if expected else 'no registered length (not an IBAN country)'}.",
                fields=["account_number", "account_number_confirm"],
                value=number, bank_country=sub.bank_country, length=length, expected_length=expected,
            )
        return passed(f"IBAN passes mod-97 and has the {length} characters of a {v.compact(number)[:2]} IBAN.",
                      bank_country=sub.bank_country, length=length)
    if sub.bank_country == "IN":
        if not v.is_india_account(number):
            return fix(
                _("Indian account numbers are 9 to 18 digits."),
                f"{number!r} is not 9–18 digits.", fields=["account_number", "account_number_confirm"], value=number,
            )
        return passed("Indian account number: 9–18 digits.")
    if not v.is_account(number):
        return fix(
            _("Your account number should use English letters and digits only."),
            f"{number!r} has characters outside A–Z, 0–9.", fields=["account_number", "account_number_confirm"],
        )
    return passed(f"Account number uses allowed characters ({sub.bank_country or 'no country'}).")


@check("FORMAT_ACCOUNT_MATCH", Stage.FORMAT, title="Account number entered twice the same",
       rule="Both account number entries are the same; otherwise → fix.",
       authority="The vendor (typed twice)", kind="Own records",
       outcomes=("pass", "na", "fix"),
       reads=("account_number", "account_number_confirm"))
def format_account_match(ctx):
    sub = ctx.submission
    if not sub.account_number or not sub.account_number_confirm:
        return na("Nothing to compare (stage 1 asks for both entries).")
    if v.compact(sub.account_number) != v.compact(sub.account_number_confirm):
        return fix(
            _("The two account number entries don't match. Type it again in both boxes."),
            "Account number entries differ.", fields=["account_number", "account_number_confirm"],
        )
    return passed("Both account number entries match.")


@check("FORMAT_EMAIL", Stage.FORMAT, title="Contact email format",
       rule="The contact email is a valid address; otherwise → fix.",
       authority="RFC 5322", kind="Structure",
       outcomes=("pass", "na", "fix"),
       reads=("contact_email",))
def format_email(ctx):
    email = ctx.submission.contact_email
    if not email:
        return na("No email to check (stage 1 asks for it).")
    if not v.is_email(email):
        return fix(_("The contact email isn't a valid address."), f"{email!r} is not an email address.",
                   fields=["contact_email"])
    return passed(f"{email} is a valid address.")


@check("FORMAT_PHONE", Stage.FORMAT, title="Phone in international format",
       rule="The phone is in international format, + and the country code (E.164); otherwise → fix.",
       authority="ITU-T E.164", kind="Structure",
       outcomes=("pass", "na", "fix"),
       reads=("phone",))
def format_phone(ctx):
    phone = ctx.submission.phone
    if not phone:
        return na("No phone to check (stage 1 asks for it).")
    if not v.is_phone(phone):
        return fix(
            _("Give the phone number in international format, starting with + and the country code "
              "(like +91 98765 43210)."),
            f"{phone!r} is not E.164.", fields=["phone"], value=phone,
        )
    return passed(f"{phone} is in international format.")
