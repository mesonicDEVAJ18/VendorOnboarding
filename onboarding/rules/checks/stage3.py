"""Stage 3 · Cross-field: do the fields agree with each other?

Each check compares only well-formed values; a malformed one is stage 2's fix.
"""

from django.utils.translation import gettext as _

from ...models import Stage, Submission
from .. import validators as v
from ..engine import check, fix, passed, review
from ..names import names_match, normalise
from ..packs import GSTIN, INDIA, INDIA_STATES, PAN

E = Submission.EntityType

# The PAN's 4th character names the holder's type.
PAN_ENTITY_LETTER = {
    E.COMPANY: "C",
    E.INDIVIDUAL: "P",
    E.SOLE_PROPRIETOR: "P",  # a proprietorship uses the proprietor's own PAN
    E.LLP_PARTNERSHIP: "F",
}


@check("CROSS_PAN_GSTIN", Stage.CROSS_FIELD, title="PAN inside the GSTIN matches the PAN")
def cross_pan_gstin(ctx):
    """Edge case 1: both pass format, but characters 3–12 of the GSTIN are not the declared PAN."""
    if ctx.pack is not INDIA:
        return passed("Not applicable: no PAN/GSTIN outside India.")
    pan, gstin = ctx.tax(PAN), ctx.tax(GSTIN)
    if not (v.is_pan(pan) and v.gstin_pattern_ok(gstin)):
        return passed("Nothing to compare: PAN or GSTIN missing or malformed (stages 1–2 flag it).")
    embedded = gstin[2:12]
    if embedded != pan:
        return review(
            f"GSTIN {gstin} carries PAN {embedded}, but the declared PAN is {pan}.",
            fields=["tax_ids.PAN", "tax_ids.GSTIN"], pan=pan, pan_in_gstin=embedded, gstin=gstin,
        )
    return passed(f"GSTIN carries the declared PAN {pan}.", pan=pan, gstin=gstin)


@check("CROSS_GSTIN_STATE", Stage.CROSS_FIELD, title="GSTIN state code matches the address state")
def cross_gstin_state(ctx):
    if ctx.pack is not INDIA:
        return passed("Not applicable outside India.")
    gstin, state = ctx.tax(GSTIN), ctx.submission.state_region
    code = INDIA_STATES.get(state)
    if not v.gstin_pattern_ok(gstin) or code is None:
        return passed("Nothing to compare: GSTIN or state missing or malformed.")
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


@check("CROSS_PAN_ENTITY", Stage.CROSS_FIELD, title="PAN 4th letter matches the entity type")
def cross_pan_entity(ctx):
    if ctx.pack is not INDIA:
        return passed("Not applicable outside India.")
    pan, entity = ctx.tax(PAN), ctx.submission.entity_type
    expected = PAN_ENTITY_LETTER.get(entity)
    if not v.is_pan(pan) or expected is None:
        return passed("Nothing to compare: PAN malformed, or entity type has no fixed PAN letter.")
    if pan[3] != expected:
        return fix(
            _("The 4th letter of a PAN for a %(entity)s is %(expected)s, but yours is %(actual)s. "
              "Check the PAN and the entity type.")
            % {"entity": ctx.submission.get_entity_type_display().lower(), "expected": expected, "actual": pan[3]},
            f"PAN 4th letter {pan[3]}, entity {entity} expects {expected}.",
            fields=["tax_ids.PAN", "entity_type"], pan_letter=pan[3], expected=expected, entity=entity,
        )
    return passed(f"PAN letter {expected} fits {entity}.")


@check("CROSS_HOLDER_NAME", Stage.CROSS_FIELD, title="Account holder matches the legal or trade name")
def cross_holder_name(ctx):
    """Edge case 2: suffix and case differences pass; a different holder goes to review."""
    sub = ctx.submission
    holder = sub.account_holder_name
    if not holder or not sub.legal_name:
        return passed("Nothing to compare (stage 1 asks for the names).")
    if names_match(holder, sub.legal_name) or (sub.trade_name and names_match(holder, sub.trade_name)):
        return passed(f"Holder {holder!r} matches after normalising ({normalise(holder)!r}).",
                      holder=holder, normalised=normalise(holder))
    return review(
        f"Account held by {holder!r}, not {sub.legal_name!r}" + (f" or {sub.trade_name!r}" if sub.trade_name else "") + ".",
        fields=["account_holder_name"], holder=holder, legal_name=sub.legal_name, trade_name=sub.trade_name,
        holder_normalised=normalise(holder), legal_normalised=normalise(sub.legal_name),
    )


# Entity types whose PAN carries the entity's own name: its 5th character is the name's first letter.
# (An individual's or proprietor's PAN carries their surname, which the form doesn't ask for.)
PAN_NAMED_ENTITIES = (E.COMPANY, E.LLP_PARTNERSHIP)


@check("CROSS_PAN_NAME", Stage.CROSS_FIELD, title="PAN 5th letter matches the name")
def cross_pan_name(ctx):
    """A company's or firm's PAN has the first letter of its name as the 5th character.

    Both values pass their own checks; only together do they show a PAN borrowed from
    another entity (issue 4.7). Review: the vendor isn't told which check fired.
    """
    sub = ctx.submission
    if ctx.pack is not INDIA:
        return passed("Not applicable: no PAN outside India.")
    if sub.entity_type not in PAN_NAMED_ENTITIES:
        return passed("Not applicable: an individual's or proprietor's PAN carries the surname.")
    pan, name = ctx.tax(PAN), normalise(sub.legal_name)
    if not v.is_pan(pan) or not name or not name[0].isalpha():
        return passed("Nothing to compare: PAN malformed or legal name blank or not starting with a letter.")
    pan_letter, name_letter = pan[4], name[0].upper()
    if pan_letter != name_letter:
        return review(
            f"PAN {pan} has {pan_letter} as its 5th letter, but the legal name {sub.legal_name!r} starts with "
            f"{name_letter}: the PAN may belong to another entity.",
            fields=["tax_ids.PAN", "legal_name"],
            pan=pan, pan_letter=pan_letter, name_letter=name_letter, legal_name=sub.legal_name,
        )
    return passed(f"PAN {pan} carries {pan_letter}, the first letter of {sub.legal_name!r}.")
