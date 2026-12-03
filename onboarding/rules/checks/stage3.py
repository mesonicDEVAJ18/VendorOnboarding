"""Stage 3 · Cross-field: do the fields agree with each other?

Each check compares only well-formed values; a malformed one is stage 2's fix, and with
nothing to compare the check is n/a.
"""

from django.utils import translation
from django.utils.translation import gettext as _
from django_countries import countries

from ...models import ReferenceList, Stage, Submission
from .. import gst_registry
from .. import validators as v
from ..engine import check, fix, na, passed, review
from ..names import canonical, names_match, normalise
from ..packs import GSTIN, IBAN_COUNTRIES, INDIA, INDIA_STATES, PAN

E = Submission.EntityType

# The PAN's 4th character names the holder's type (Income Tax Department, PAN structure; #89 adds
# every holder type the department issues, so only "Other" has no fixed letter).
PAN_ENTITY_LETTER = {
    E.COMPANY: "C",
    E.INDIVIDUAL: "P",
    E.SOLE_PROPRIETOR: "P",  # a proprietorship uses the proprietor's own PAN
    E.LLP_PARTNERSHIP: "F",
    E.TRUST: "T",
    E.HUF: "H",
    E.AOP: "A",
    E.BOI: "B",
    E.GOVERNMENT: "G",
    E.LOCAL_AUTHORITY: "L",
    E.AJP: "J",
}


@check("CROSS_PAN_GSTIN", Stage.CROSS_FIELD, title="PAN inside the GSTIN matches the PAN",
       rule="Characters 3–12 of the GSTIN equal the declared PAN; otherwise → review.",
       authority="GSTN (the GSTIN embeds the PAN)", kind="Structure",
       outcomes=("pass", "na", "review"), packs=("IN",),
       reads=("tax_ids.PAN", "tax_ids.GSTIN"))
def cross_pan_gstin(ctx):
    """Edge case 1: both pass format, but characters 3–12 of the GSTIN are not the declared PAN."""
    if ctx.pack is not INDIA:
        return na("Not applicable: no PAN/GSTIN outside India.")
    pan, gstin = ctx.tax(PAN), ctx.tax(GSTIN)
    if not (v.is_pan(pan) and v.gstin_pattern_ok(gstin)):
        return na("Nothing to compare: PAN or GSTIN missing or malformed (stages 1–2 flag it).")
    embedded = gstin[2:12]
    if embedded != pan:
        return review(
            f"GSTIN {gstin} carries PAN {embedded}, but the declared PAN is {pan}.",
            fields=["tax_ids.PAN", "tax_ids.GSTIN"], pan=pan, pan_in_gstin=embedded, gstin=gstin,
        )
    return passed(f"GSTIN carries the declared PAN {pan}.", pan=pan, gstin=gstin)


@check("CROSS_GSTIN_STATE", Stage.CROSS_FIELD, title="GSTIN state code matches the address state",
       rule="The GSTIN's first 2 digits are the GST code of the address state; otherwise → fix.",
       authority="GSTN state codes", kind="Structure",
       outcomes=("pass", "na", "fix"), packs=("IN",),
       reads=("tax_ids.GSTIN", "state_region"))
def cross_gstin_state(ctx):
    if ctx.pack is not INDIA:
        return na("Not applicable outside India.")
    gstin, state = ctx.tax(GSTIN), ctx.submission.state_region
    code = INDIA_STATES.get(state)
    if not v.gstin_pattern_ok(gstin) or code is None:
        return na("Nothing to compare: GSTIN or state missing or malformed.")
    if gstin[:2] != code:
        gst_state = next((name for name, c in INDIA_STATES.items() if c == gstin[:2]), gstin[:2])
        return fix(
            _("Your GSTIN is registered in %(gst_state)s (code %(gst_code)s), but your address is in %(state)s "
              "(code %(code)s). Check the GSTIN and the state.")
            % {"gst_state": gst_state, "gst_code": gstin[:2], "state": state, "code": code},
            f"GSTIN state {gstin[:2]} ≠ address state {state} ({code}).",
            fields=["tax_ids.GSTIN", "state_region"], gstin_state=gstin[:2], address_state=code,
        )
    return passed(f"GSTIN state code {code} matches {state}.")


@check("CROSS_GSTIN_REGISTRY", Stage.CROSS_FIELD, title="GSTIN on the GST registry",
       rule="The GSTIN is on the GST registry in use, Active, under the declared legal or trade name; not on the "
            "registry → fix; cancelled or suspended, or registered to another name → review.",
       authority="GSTN (simulated registry: a CSV in the repo)", kind="List",
       outcomes=("pass", "na", "fix", "review"), packs=("IN",),
       reads=("tax_ids.GSTIN", "legal_name", "trade_name"), lists=("gst",))
def cross_gstin_registry(ctx):
    """Issue #99: GSTN has no open API, so a CSV stands in for its register (rules.gst_registry)."""
    if ctx.pack is not INDIA:
        return na("Not applicable: no GSTIN outside India.")
    gstin = ctx.tax(GSTIN)
    if not gstin:
        return na("No GSTIN to look up" + ("." if ctx.submission.gst_registered else " (not GST-registered)."))
    if not (v.gstin_pattern_ok(gstin) and gstin[14] == v.gstin_check_char(gstin[:14])):
        return na("Nothing to look up: the GSTIN is malformed (FORMAT_GSTIN flags it).")
    listed = ctx.lists.label(ReferenceList.Kind.GST)
    if listed is None:
        return passed(f"GSTIN {gstin} not looked up: no GST registry imported.", gstin=gstin, gst_registry=None)
    entry = ctx.lists.gstin(gstin)
    if entry is None:
        return fix(
            _("We couldn't find GSTIN %(gstin)s on the GST register. Check it against your GST certificate.")
            % {"gstin": gstin},
            f"GSTIN {gstin} is not on the {listed}.", fields=["tax_ids.GSTIN"], gstin=gstin, gst_registry=listed,
        )
    found = {"gstin": gstin, "gst_registry": listed, "registry_status": entry.status,
             "registry_legal_name": entry.legal_name, "registry_trade_name": entry.trade_name,
             "registry_state": entry.state,
             "registered_on": entry.registered_on.isoformat() if entry.registered_on else None}
    if entry.status != gst_registry.ACTIVE:
        return review(f"GSTIN {gstin} is {entry.status.lower()} on the {listed} ({entry.legal_name}).",
                      fields=["tax_ids.GSTIN"], **found)
    sub = ctx.submission
    declared = [n for n in (sub.legal_name, sub.trade_name) if n]
    registered = [n for n in (entry.legal_name, entry.trade_name) if n]
    if declared and not any(names_match(d, r) for d in declared for r in registered):
        return review(
            f"GSTIN {gstin} is registered to {entry.legal_name}"
            + (f" (trade name {entry.trade_name})" if entry.trade_name else "")
            + f", not {sub.legal_name}.",
            fields=["tax_ids.GSTIN", "legal_name"], legal_name=sub.legal_name, **found,
        )
    return passed(f"GSTIN {gstin} is active on the {listed}, registered to {entry.legal_name}.", **found)


@check("CROSS_PAN_ENTITY", Stage.CROSS_FIELD, title="PAN 4th letter matches the entity type",
       rule="The PAN's 4th letter fits the entity type (C company, P individual or proprietor, F firm or LLP, T trust, H HUF, A AOP, B BOI, G government, L local authority, J artificial juridical person); otherwise → fix.",
       authority="Income Tax Department (PAN structure)", kind="Structure",
       outcomes=("pass", "na", "fix"), packs=("IN",),
       reads=("tax_ids.PAN", "entity_type"))
def cross_pan_entity(ctx):
    if ctx.pack is not INDIA:
        return na("Not applicable outside India.")
    pan, entity = ctx.tax(PAN), ctx.submission.entity_type
    expected = PAN_ENTITY_LETTER.get(entity)
    if not v.is_pan(pan) or expected is None:
        return na("Nothing to compare: PAN malformed, or entity type has no fixed PAN letter.")
    if pan[3] != expected:
        return fix(
            _("For the entity type “%(entity)s”, the 4th letter of the PAN is %(expected)s, but yours is "
              "%(actual)s. Check the PAN and the entity type.")
            % {"entity": ctx.submission.get_entity_type_display(), "expected": expected, "actual": pan[3]},
            f"PAN 4th letter {pan[3]}, entity {entity} expects {expected}.",
            fields=["tax_ids.PAN", "entity_type"], pan_letter=pan[3], expected=expected, entity=entity,
        )
    return passed(f"PAN letter {expected} fits {entity}.")


@check("CROSS_HOLDER_NAME", Stage.CROSS_FIELD, title="Account holder matches the legal or trade name",
       rule="The bank account holder is the legal or trade name after normalising (case, punctuation, M/s, legal suffixes and a fixed abbreviation list such as Tech, Intl, Mfg ignored; never fuzzy); otherwise → review.",
       authority="The vendor's bank (as declared)", kind="Own records",
       outcomes=("pass", "na", "review"),
       reads=("account_holder_name", "legal_name", "trade_name"))
def cross_holder_name(ctx):
    """Edge case 2: suffix, case and abbreviation differences pass (#89); a different holder goes
    to review."""
    sub = ctx.submission
    holder = sub.account_holder_name
    if not holder or not sub.legal_name:
        return na("Nothing to compare (stage 1 asks for the names).")
    if names_match(holder, sub.legal_name) or (sub.trade_name and names_match(holder, sub.trade_name)):
        return passed(f"Holder {holder!r} matches after normalising ({canonical(holder)!r}).",
                      holder=holder, normalised=canonical(holder))
    return review(
        f"Account held by {holder!r}, not {sub.legal_name!r}" + (f" or {sub.trade_name!r}" if sub.trade_name else "") + ".",
        fields=["account_holder_name"], holder=holder, legal_name=sub.legal_name, trade_name=sub.trade_name,
        holder_normalised=canonical(holder), legal_normalised=canonical(sub.legal_name),
    )


# Entity types whose PAN carries the entity's own name: its 5th character is the name's first letter
# (every holder type but a person's). An individual's or proprietor's PAN carries their surname,
# which the form doesn't ask for.
PAN_NAMED_ENTITIES = (E.COMPANY, E.LLP_PARTNERSHIP, E.TRUST, E.HUF, E.AOP, E.BOI, E.GOVERNMENT,
                      E.LOCAL_AUTHORITY, E.AJP)


@check("CROSS_PAN_NAME", Stage.CROSS_FIELD, title="PAN 5th letter matches the name",
       rule="A PAN held by anyone but a person (company, firm, trust, HUF, AOP, BOI, government, local authority, artificial juridical person) has the first letter of its legal name as the 5th character; otherwise → review.",
       authority="Income Tax Department (PAN structure)", kind="Structure",
       outcomes=("pass", "na", "review"), packs=("IN",),
       reads=("tax_ids.PAN", "entity_type", "legal_name"))
def cross_pan_name(ctx):
    """A company's or firm's PAN has the first letter of its name as the 5th character.

    Both values pass their own checks; only together do they show a PAN borrowed from
    another entity (issue 4.7). Review: the vendor isn't told which check fired.
    """
    sub = ctx.submission
    if ctx.pack is not INDIA:
        return na("Not applicable: no PAN outside India.")
    if sub.entity_type not in PAN_NAMED_ENTITIES:
        return na("Not applicable: an individual's or proprietor's PAN carries the surname.")
    pan, name = ctx.tax(PAN), normalise(sub.legal_name)
    if not v.is_pan(pan) or not name or not name[0].isalpha():
        return na("Nothing to compare: PAN malformed or legal name blank or not starting with a letter.")
    pan_letter, name_letter = pan[4], name[0].upper()
    if pan_letter != name_letter:
        return review(
            f"PAN {pan} has {pan_letter} as its 5th letter, but the legal name {sub.legal_name!r} starts with "
            f"{name_letter}: the PAN may belong to another entity.",
            fields=["tax_ids.PAN", "legal_name"],
            pan=pan, pan_letter=pan_letter, name_letter=name_letter, legal_name=sub.legal_name,
        )
    return passed(f"PAN {pan} carries {pan_letter}, the first letter of {sub.legal_name!r}.")


# Where a bank identifier type places the bank (SWIFT carries its country in characters 5–6).
BANK_ID_COUNTRY = {"ifsc": "IN", "routing": "US", "sort_code": "GB"}


def _country(code: str) -> str:
    """The country's name in the vendor's language (checks run under it), for vendor messages."""
    return str(countries.name(code) or code)


def _country_en(code: str) -> str:
    """The country's name in English, for internal notes (the team UI is always English)."""
    with translation.override("en"):
        return _country(code)


def _bank_points_to(sub) -> list[tuple[str, str, str]]:
    """(country, what says so, flagged field) for each bank detail that names a country."""
    found = []
    number = v.compact(sub.account_number or "").upper()
    if sub.bank_country in IBAN_COUNTRIES and number[:2].isalpha():
        found.append((number[:2], f"IBAN {number[:2]}…", "account_number"))
    kind, value = sub.bank_id_type, v.compact(sub.bank_id_value or "").upper()
    if kind in BANK_ID_COUNTRY and value:
        found.append((BANK_ID_COUNTRY[kind], f"{kind.upper()} {value}", "bank_id_value"))
    elif kind == "swift" and v.is_swift(value):
        found.append((value[4:6], f"SWIFT {value}", "bank_id_value"))
    return found


@check("CROSS_BANK_COUNTRY", Stage.CROSS_FIELD, title="Bank details match the bank country",
       rule="The IBAN prefix and the bank identifier (IFSC → India, SWIFT letters 5–6, routing → US, sort code → UK) point to the declared bank country; otherwise → fix.",
       authority="ISO 13616, ISO 9362, RBI", kind="Structure",
       outcomes=("pass", "na", "fix"),
       reads=("bank_country", "account_number", "bank_id_type", "bank_id_value"))
def cross_bank_country(ctx):
    """The IBAN prefix and the bank identifier must point to the declared bank country (issue 4.8)."""
    sub = ctx.submission
    if not sub.bank_country:
        return na("Nothing to compare: no bank country (stage 1 asks for it).")
    wrong = [(c, what, f) for c, what, f in _bank_points_to(sub) if c != sub.bank_country]
    if wrong:
        country, what, _field = wrong[0]
        return fix(
            _("Your bank details point to %(found)s, but you chose %(declared)s as the bank's country. Check both.")
            % {"found": _country(country), "declared": _country(sub.bank_country)},
            f"{', '.join(w for _, w, _ in wrong)} point(s) to {', '.join(sorted({c for c, _, _ in wrong}))}, "
            f"but the bank country is {sub.bank_country}.",
            fields=["bank_country", *dict.fromkeys(f for _, _, f in wrong)],
            bank_country=sub.bank_country, points_to=sorted({c for c, _, _ in wrong}),
            details=[w for _, w, _ in wrong],
        )
    named = _bank_points_to(sub)
    if not named:
        return na(f"Nothing to compare: bank country {sub.bank_country}, but no bank detail names a country.")
    return passed(f"{', '.join(w for _, w, _ in named)} match bank country {sub.bank_country}.")


@check("CROSS_BANK_ABROAD", Stage.CROSS_FIELD, title="Bank account in the country of registration",
       rule="The bank account is in the country of registration; an account abroad → review.",
       authority="Buyer's risk policy", kind="Policy",
       outcomes=("pass", "na", "review"),
       reads=("bank_country", "country"))
def cross_bank_abroad(ctx):
    """An account abroad is a classic way to redirect payments: a person looks (issue 4.8)."""
    sub = ctx.submission
    if not sub.bank_country or not sub.country:
        return na("Nothing to compare: country of registration or bank country missing.")
    if sub.bank_country != sub.country:
        return review(
            f"Bank account in {sub.bank_country} ({_country_en(sub.bank_country)}) for a company registered in "
            f"{sub.country} ({_country_en(sub.country)}).",
            fields=["bank_country"], bank_country=sub.bank_country, registered_in=sub.country,
        )
    return passed(f"Bank account and registration are both in {sub.country}.")
