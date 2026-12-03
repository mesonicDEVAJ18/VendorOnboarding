"""Stage 5 · Risk: checked against the database as it is now (the only stage that queries it).

- RISK_DUPLICATE_BANK, RISK_DUPLICATE_TAX_ID (issue 4.1): a bank account, PAN or GSTIN
  that belongs to another approved or in-progress vendor → reject, no review
  (AGENTS.md invariant 10). A bank account is the account number (leading zeros ignored)
  at the same bank, not branch (#88): IFSC characters 1–4, SWIFT 1–6, else the whole identifier.
- RISK_PREVIOUSLY_REJECTED (issue 4.11): a bank account, PAN, GSTIN or tax ID from a vendor
  rejected before this onboarding started → review.
- RISK_DOCUMENT_REUSED (issue 4.9): the same file as another vendor's → review.
- RISK_DOCUMENT_IDS_REUSED (issue 11.4): an identifier read from this vendor's documents also read
  from another vendor's → review.
- RISK_SHARED_CONTACT (issues 4.10, #89): the same phone (E.164), contact email (no +tags or
  Gmail dots) or address (abbreviations written out) as another approved or in-progress vendor → review.
- RISK_SANCTIONS (issues 4.12, #88, #89): legal name, trade name or account holder on the OFAC SDN
  list (the version in ``ctx.lists``), exactly or nearly → review.
- RISK_DETAILS_CHANGED (issue 3.3): any change to the bank account, bank identifier,
  PAN or GSTIN → review (invariant 4).
- RISK_RESUBMISSIONS (issue 4.1): more than 3 resubmissions → review.

Checks run in this order (registration order within the stage).
"""

import re

import phonenumbers
from django.db.models import Case, F, Func, Max, OuterRef, Subquery, Value, When
from django.db.models.functions import Substr

from ...models import Decision, Document, DocumentReading, ReferenceList, Stage, Submission, Vendor
from ..engine import check, na, passed, reject, review
from ..packs import ADDRESS_ABBREVIATIONS, GMAIL_DOMAINS, GSTIN, PAN, TAX_ID, tax_value

# Another vendor's details count for duplicates while approved or in progress.
# Rejected and auto-closed vendors are out; an invited vendor has no details yet.
ACTIVE_STATUSES = (
    Vendor.Status.SUBMITTED, Vendor.Status.ACTION_NEEDED, Vendor.Status.UNDER_REVIEW, Vendor.Status.APPROVED,
)
MAX_RESUBMISSIONS = 3
RESUBMISSION_KINDS = (Submission.Kind.CORRECTION, Submission.Kind.FULL_RESUBMISSION)


def _bank_id(submission) -> str:
    value = submission.bank_id_value or ""
    return f"{(submission.bank_id_type or '').upper()} {value}".strip() if value else ""


# Characters of the bank identifier that name the bank rather than the branch (#88).
BANK_PART = {"ifsc": 4, "swift": 6}


def bank_key(bank_id_type, bank_id_value) -> str:
    """The bank, not the branch: IFSC characters 1–4, SWIFT 1–6, else the whole identifier."""
    value = bank_id_value or ""
    size = BANK_PART.get(bank_id_type or "")
    return value[:size] if size else value


def account_key(account_number) -> str:
    """The account number with leading zeros ignored."""
    return (account_number or "").lstrip("0")


def _bank_label(s) -> str:
    """'HDFC (IFSC HDFC0001234)': the bank compared, and the identifier as given."""
    return f"{bank_key(s.bank_id_type, s.bank_id_value)} ({_bank_id(s)})" if s.bank_id_value else "the same bank"


def _others_latest(vendor):
    """The latest version of every other approved or in-progress vendor."""
    latest = Submission.objects.filter(vendor=OuterRef("vendor")).values("vendor") \
        .annotate(top=Max("version")).values("top")
    return Submission.objects.select_related("vendor").exclude(vendor=vendor) \
        .filter(vendor__status__in=ACTIVE_STATUSES, version=Subquery(latest))


def _who(submissions) -> list[str]:
    return sorted({f"{s.vendor.reference} ({s.vendor.get_status_display().lower()})" for s in submissions})


def _rejected_before(vendor):
    """Every version of each vendor already rejected when ``vendor`` was invited (issue 4.11).

    Only rejections that came first: a copycat rejected because of this vendor's details
    must not flag the original afterwards.
    """
    earlier = Decision.objects.filter(status=Decision.Status.REJECTED, created_at__lt=vendor.created_at)
    return Submission.objects.select_related("vendor").exclude(vendor=vendor)         .filter(vendor__status=Vendor.Status.REJECTED, vendor__in=earlier.values("vendor"))


def _bank_matches(pool, s) -> list[Submission]:
    """Versions in ``pool`` with the same account at the same bank: the account number with
    leading zeros ignored, the identifier type, and the bank part of the identifier, so quoting
    another branch of the same bank still matches (#88)."""
    if not account_key(s.account_number):
        return []
    bank_part = Case(*[When(bank_id_type=kind, then=Substr("bank_id_value", 1, size))
                       for kind, size in BANK_PART.items()], default=F("bank_id_value"))
    found = pool.annotate(account_key=Func(F("account_number"), Value("0"), function="LTRIM"), bank_key=bank_part)
    return list(found.filter(account_key=account_key(s.account_number), bank_id_type=s.bank_id_type,
                             bank_key=bank_key(s.bank_id_type, s.bank_id_value)))


def _identifiers(submissions) -> list[str]:
    """Each matched vendor with the bank identifier it gave: another branch shows here."""
    return sorted({f"{m.vendor.reference}: {_bank_id(m) or 'no bank identifier'}, account {m.account_number}"
                   for m in submissions})


def _tax_matches(pool, ctx) -> dict[str, tuple[str, list[Submission]]]:
    """{tax type: (value, versions in ``pool`` declaring it)} for PAN, GSTIN and a national tax ID.

    National tax IDs are only unique within a country, so TAX_ID also compares the country.
    """
    found = {}
    for tax_type in (PAN, GSTIN, TAX_ID):
        value = ctx.tax(tax_type)
        if not value:
            continue
        matches = pool.filter(tax_ids__contains=[{"type": tax_type, "value": value}])
        if tax_type == TAX_ID:
            matches = matches.filter(country=ctx.submission.country)
        matches = list(matches)
        if matches:
            found[tax_type] = (value, matches)
    return found


@check("RISK_DUPLICATE_BANK", Stage.RISK, title="Bank account not used by another vendor",
       rule="The bank account (the number at the same bank) belongs to no other submitted, pending or approved vendor; a duplicate → reject.",
       authority="Our own records; RBI (bank code)", kind="Own records",
       outcomes=("pass", "na", "reject"),
       reads=("account_number", "bank_id_type", "bank_id_value"), database="The latest version of every other submitted, action-needed, under-review or approved vendor")
def duplicate_bank(ctx):
    """The same account number at the same bank on another approved or in-progress vendor."""
    s = ctx.submission
    if not s.account_number:
        return na("Not applicable: no bank account declared yet.")
    matches = _bank_matches(_others_latest(ctx.vendor), s)
    if matches:
        who = _who(matches)
        return reject(
            f"Bank account {s.account_number} at {_bank_label(s)} already belongs to {', '.join(who)}.",
            fields=["account_number"],
            account_number=s.account_number, bank_identifier=_bank_id(s),
            bank=bank_key(s.bank_id_type, s.bank_id_value), other_vendors=who,
            other_bank_details=_identifiers(matches),
        )
    return passed(f"Bank account {s.account_number} belongs to no other approved or in-progress vendor.")


@check("RISK_DUPLICATE_TAX_ID", Stage.RISK, title="PAN and GSTIN not used by another vendor",
       rule="The PAN, GSTIN or national tax ID (same country) belongs to no other submitted, pending or approved vendor; a duplicate → reject.",
       authority="Our own records", kind="Own records",
       outcomes=("pass", "na", "reject"),
       reads=("tax_ids.PAN", "tax_ids.GSTIN", "tax_ids.TAX_ID", "country"), database="The latest version of every other submitted, action-needed, under-review or approved vendor")
def duplicate_tax_id(ctx):
    """PAN or GSTIN (or a national tax ID in the same country) on another approved or in-progress vendor."""
    found = _tax_matches(_others_latest(ctx.vendor), ctx)
    if found:
        evidence, notes = {}, []
        for tax_type, (value, matches) in found.items():
            who = _who(matches)
            evidence[tax_type.lower()] = value
            evidence[f"{tax_type.lower()}_other_vendors"] = who
            notes.append(f"{tax_type} {value} already belongs to {', '.join(who)}")
        return reject(f"{'; '.join(notes)}.", fields=[f"tax_ids.{t}" for t in found], **evidence)
    declared = [t for t in (PAN, GSTIN, TAX_ID) if ctx.tax(t)]
    if not declared:
        return na("Not applicable: no tax ID declared yet.")
    return passed(f"{' and '.join(declared)} belong to no other approved or in-progress vendor.")


@check("RISK_PREVIOUSLY_REJECTED", Stage.RISK, title="Details not from a rejected vendor",
       rule="The bank account, PAN, GSTIN or tax ID was not on a vendor rejected before this one was invited; otherwise → review.",
       authority="Our own records", kind="Own records",
       outcomes=("pass", "na", "review"),
       reads=("account_number", "bank_id_type", "bank_id_value", "tax_ids.PAN", "tax_ids.GSTIN", "tax_ids.TAX_ID", "country"), database="Every version of each vendor rejected before this vendor was invited")
def previously_rejected(ctx):
    """A bank account, PAN, GSTIN or tax ID from a vendor rejected before this onboarding
    started: someone re-applying under a new name (issue 4.11). Review, not reject: duplicates
    only reject against approved or in-progress vendors (invariant 10)."""
    s, pool = ctx.submission, _rejected_before(ctx.vendor)
    if not s.account_number and not any(ctx.tax(t) for t in (PAN, GSTIN, TAX_ID)):
        return na("Not applicable: no bank account or tax ID declared yet.")
    evidence, fields, notes = {}, [], []
    bank = _bank_matches(pool, s)
    if bank:
        who = _who(bank)
        evidence.update(account_number=s.account_number, bank_identifier=_bank_id(s),
                        bank=bank_key(s.bank_id_type, s.bank_id_value), bank_rejected_vendors=who,
                        bank_rejected_details=_identifiers(bank))
        fields.append("account_number")
        notes.append(f"bank account {s.account_number} at {_bank_label(s)} was on {', '.join(who)}")
    for tax_type, (value, matches) in _tax_matches(pool, ctx).items():
        who = _who(matches)
        evidence[tax_type.lower()] = value
        evidence[f"{tax_type.lower()}_rejected_vendors"] = who
        fields.append(f"tax_ids.{tax_type}")
        notes.append(f"{tax_type} {value} was on {', '.join(who)}")
    if notes:
        return review(f"Details from a rejected vendor: {'; '.join(notes)}.", fields=fields, **evidence)
    return passed("No bank account or tax ID from a previously rejected vendor.")


@check("RISK_DOCUMENT_REUSED", Stage.RISK, title="Documents not used by another vendor", needs_documents=True,
       rule="No document file (SHA-256) was already sent by another vendor; otherwise → review.",
       authority="Our own records (SHA-256)", kind="Own records",
       outcomes=("pass", "na", "review"),
       documents="*", database="Every other vendor's documents (not held), any status")
def document_reused(ctx):
    """The same file (SHA-256) already sent by another vendor, at any status: recycled or forged
    documents (issue 4.9). Held files on either side don't count."""
    mine = {d.sha256: d.filename for d in [*ctx.documents.values(), *ctx.unrecognised] if d.sha256}
    if not mine:
        return na("Not applicable: no document with a recorded hash.")
    theirs = Document.objects.filter(sha256__in=mine, held=False).exclude(vendor=ctx.vendor).select_related("vendor")
    found = {}
    for document in theirs:
        found.setdefault(mine[document.sha256], set()).add(
            f"{document.vendor.reference} ({document.vendor.get_status_display().lower()})")
    if found:
        notes = [f"{name} is also on {', '.join(sorted(who))}" for name, who in sorted(found.items())]
        return review(
            f"Same file as another vendor's: {'; '.join(notes)}.",
            files=sorted(found), other_vendors=sorted({w for who in found.values() for w in who}),
        )
    return passed(f"None of the {len(mine)} file(s) appears on another vendor.")


# Identifiers that name one business or account. IFSC, SWIFT and MICR name a branch many
# vendors share, so they never count as reuse on their own.
REUSE_KINDS = ("PAN", "GSTIN", "ACCOUNT", "IBAN", "UDYAM")


@check("RISK_DOCUMENT_IDS_REUSED", Stage.RISK, title="Identifiers read not on another vendor's documents",
       needs_documents=True,
       rule="No PAN, GSTIN, account number, IBAN or Udyam number read from this vendor's documents was read from another vendor's documents; otherwise → review.",
       authority="Our own records (document readings)", kind="Own records",
       outcomes=("pass", "na", "review"),
       documents="*", database="Identifiers read from every other vendor's documents (not held), any status")
def document_ids_reused(ctx):
    """A PAN, GSTIN, labelled account number, IBAN or Udyam number read from this vendor's documents
    that was also read from another vendor's (non-held) documents, at any status (issue 11.4). Catches
    a reused document even after it was re-saved, which SHA-256 misses. Review, never reject."""
    mine = {}
    for document in [*ctx.documents.values(), *ctx.unrecognised]:
        reading = ctx.reading(document)
        if reading is None or not reading.is_read:
            continue
        for identifier in reading.identifiers:
            if identifier.split(":", 1)[0] in REUSE_KINDS:
                mine.setdefault(identifier, set()).add(document.filename)
    if not mine:
        return na("Not applicable: no identifier read from this vendor's documents.")
    theirs = DocumentReading.objects.filter(identifiers__overlap=list(mine), document__held=False) \
        .exclude(document__vendor=ctx.vendor).select_related("document__vendor")
    found = {}
    for reading in theirs:
        vendor = reading.document.vendor
        for identifier in set(reading.identifiers) & set(mine):
            found.setdefault(identifier, set()).add(f"{vendor.reference} ({vendor.get_status_display().lower()})")
    if found:
        notes = [f"{identifier} (in {', '.join(sorted(mine[identifier]))}) is also in {', '.join(sorted(who))}'s "
                 f"documents" for identifier, who in sorted(found.items())]
        return review(f"Identifiers read from another vendor's documents: {'; '.join(notes)}.",
                      identifiers=sorted(found), other_vendors=sorted({w for who in found.values() for w in who}))
    return passed(f"None of the {len(mine)} identifier(s) read appears in another vendor's documents.")


def _digits(value) -> str:
    return "".join(ch for ch in value or "" if ch.isdigit())


def phone_key(submission) -> str:
    """The phone in E.164 (#89), a national number read with the country of registration, so
    "+91 98765 43210", "098765 43210" and "0091 98765 43210" are one phone. Digits only when it
    can't be read as a phone number."""
    raw = (submission.phone or "").strip()
    if not raw:
        return ""
    try:
        number = phonenumbers.parse(raw, (submission.country or "").upper() or None)
    except phonenumbers.NumberParseException:
        return _digits(raw)
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)


def email_key(submission) -> str:
    """Lower-cased, "+tag" dropped; for Gmail also the dots, googlemail.com read as gmail.com (#89)."""
    email = (submission.contact_email or "").strip().lower()
    local, at, domain = email.rpartition("@")
    if not at:
        return email
    local = local.split("+", 1)[0]
    if domain in GMAIL_DOMAINS:
        local, domain = local.replace(".", ""), "gmail.com"
    return f"{local}@{domain}"


def _address_key(submission) -> str:
    words = [ADDRESS_ABBREVIATIONS.get(w, w) for w in re.findall(r"[a-z0-9]+", (submission.address or "").lower())]
    return f"{' '.join(words)} | {_digits(submission.postal_code)}" if words else ""


# field -> (label, reader): compared after normalising (#89: phone in E.164, email without +tags or
# Gmail dots, address words with abbreviations written out + postal code).
CONTACT_FIELDS = {
    "phone": ("Phone", phone_key),
    "contact_email": ("Contact email", email_key),
    "address": ("Address", _address_key),
}


@check("RISK_SHARED_CONTACT", Stage.RISK, title="Contact details not shared with another vendor",
       rule="The phone (E.164, read with the country of registration), contact email (+tags and Gmail dots ignored) and address + postal code (Rd, St, Ave, Flr, Opp, Nr, Bldg written out) are not another approved or in-progress vendor's; shared → review.",
       authority="Our own records; ITU-T E.164 (libphonenumber)", kind="Own records",
       outcomes=("pass", "na", "review"),
       reads=("phone", "country", "contact_email", "address", "postal_code"), database="The latest version of every other submitted, action-needed, under-review or approved vendor")
def shared_contact(ctx):
    """The same phone, contact email or address as another approved or in-progress vendor: shell
    or related companies (issue 4.10). Review, not reject: an accountant may serve several."""
    mine = {field: read(ctx.submission) for field, (_label, read) in CONTACT_FIELDS.items()}
    if not any(mine.values()):
        return na("Not applicable: no contact details yet.")
    found = {}
    for other in _others_latest(ctx.vendor):
        for field, (_label, read) in CONTACT_FIELDS.items():
            if mine[field] and read(other) == mine[field]:
                found.setdefault(field, set()).update(_who([other]))
    if found:
        evidence, notes = {}, []
        for field, who in found.items():
            value = getattr(ctx.submission, field)
            evidence[field] = value
            evidence[f"{field}_other_vendors"] = sorted(who)
            notes.append(f"{CONTACT_FIELDS[field][0]} {value} is also on {', '.join(sorted(who))}")
        return review(f"{'; '.join(notes)}.", fields=list(found), **evidence)
    shown = ", ".join(CONTACT_FIELDS[f][0].lower() for f, v in mine.items() if v)
    return passed(f"No other approved or in-progress vendor has this {shown}.")


# field -> label, for the names screened against the sanctions lists.
SCREENED_NAMES = {"legal_name": "Legal name", "trade_name": "Trade name", "account_holder_name": "Account holder"}
LIST_NAMES = {ReferenceList.Kind.OFAC: "OFAC SDN list"}


def _entry_note(entry) -> str:
    return f"{entry.type}, {entry.program or 'no program'}, SDN #{entry.ent_num}"


def _dated(version) -> str:
    return version.published_on.isoformat() if version.published_on else ""


@check("RISK_SANCTIONS", Stage.RISK, title="Names not on the OFAC sanctions list",
       rule="The legal name, trade name and account holder are not on the OFAC SDN list in use, exactly (after normalising, word order ignored) or nearly (each word of a listed name matches its own word of the name: as it is, or by a Jaro-Winkler score of at least 0.92 or one edit; a one-word listed name only as it is); a match → review.",
       authority="US Treasury (OFAC SDN)", kind="List",
       outcomes=("pass", "na", "review"),
       reads=("legal_name", "trade_name", "account_holder_name"), lists=("ofac",))
def sanctions_screen(ctx):
    """Legal name, trade name and account holder against the OFAC SDN list, after normalising
    (issues 4.12, #88), then near matches (#89: one changed letter or an added word). A hit goes
    to review: a person compares the entry with the vendor. The evidence names the list version
    screened, how each name matched and its score."""
    lists = ctx.lists.sanction_lists
    screened = [label.lower() for field, label in SCREENED_NAMES.items() if getattr(ctx.submission, field)]
    if not screened:
        return na("Not applicable: no name to screen yet.")
    if not lists:
        # As FORMAT_BANK_ID without an IFSC list: a pass with a note (decided with the user); the
        # telemetry shows the list missing.
        return passed("Not screened against the OFAC SDN list: no list imported.", lists={})
    dates = {"lists": {v.label: _dated(v) for v in lists}}
    ofac = ctx.lists.get(ReferenceList.Kind.OFAC)
    if ofac is not None:
        dates["list_date"] = _dated(ofac)
    hits, fields, evidence = [], [], {}
    for field, label in SCREENED_NAMES.items():
        name = getattr(ctx.submission, field) or ""
        found = ctx.lists.sanctions(name)
        if found:
            entry, how, score = found[0], "exact", 1.0
            matched = "matches"
        else:
            near = ctx.lists.near_sanctions(name)
            if not near:
                continue
            entry, how, score = near[0].entry, near[0].how, near[0].score
            matched = ("nearly matches (every word of the listed name present)" if how == "all words"
                       else f"nearly matches (weakest word's Jaro-Winkler {score})")
        list_name = LIST_NAMES[entry.list.kind]
        fields.append(field)
        hits.append(f"{label} {name!r} {matched} {entry.name!r} on the {list_name} of {_dated(entry.list)} "
                    f"({_entry_note(entry)}{', an alias' if entry.alias else ''})")
        evidence[field] = name
        evidence[f"{field}_match"] = how
        evidence[f"{field}_score"] = score
        evidence[f"{field}_matched"] = entry.name
        evidence[f"{field}_list"] = list_name
        evidence[f"{field}_program"] = entry.program
        evidence[f"{field}_ent_num"] = entry.ent_num
    if hits:
        return review(f"{'; '.join(hits)}.", fields=fields, **evidence, **dates)
    shown = " and ".join(f"{LIST_NAMES[v.kind]} of {_dated(v)} ({v.rows} names and aliases)" for v in lists)
    return passed(f"No match for the {', '.join(screened)} on the {shown}.", **dates)


# key -> (flagged field, label, reader). Compared as stored: the form already trims and upper-cases.
SENSITIVE = {
    "bank_account": ("account_number", "Bank account", lambda s: s.account_number or ""),
    "bank_identifier": ("bank_id_value", "Bank identifier", _bank_id),
    "pan": ("tax_ids.PAN", "PAN", lambda s: tax_value(s, PAN)),
    "gstin": ("tax_ids.GSTIN", "GSTIN", lambda s: tax_value(s, GSTIN)),
}


@check("RISK_DETAILS_CHANGED", Stage.RISK, title="Bank, PAN and GSTIN unchanged",
       rule="The bank account, bank identifier, PAN and GSTIN are the same as in every earlier version; a change → review.",
       authority="Our own records", kind="Own records",
       outcomes=("pass", "na", "review"),
       reads=("account_number", "bank_id_type", "bank_id_value", "tax_ids.PAN", "tax_ids.GSTIN"), database="Every earlier version of this vendor")
def details_changed(ctx):
    """Review if a value differs from one declared in **any** earlier version.

    Comparing with every earlier version (not only the last) keeps the flag up on
    later runs, so a documents email can't wash a bank swap out. A value that was
    blank before is being filled in, not changed. Correcting a flagged value counts
    too: any change to these goes to a person.
    """
    earlier = list(ctx.vendor.submissions.filter(version__lt=ctx.submission.version).order_by("version"))
    if not earlier:
        return na("First version: nothing earlier to compare bank, PAN and GSTIN with.")
    changed, fields, evidence, notes = [], [], {}, []
    for key, (field, label, read) in SENSITIVE.items():
        now = read(ctx.submission)
        before = []  # earlier declared values other than the current one, oldest first
        for submission in earlier:
            value = read(submission)
            if value and value != now and value not in before:
                before.append(value)
        if before:
            changed.append(label)
            fields.append(field)
            evidence[f"{key}_before"] = before
            evidence[f"{key}_after"] = now or None
            notes.append(f"{label} {' / '.join(before)} → {now or 'removed'}")
    if changed:
        return review(
            f"{', '.join(changed)} changed from an earlier version: {'; '.join(notes)}.",
            fields=fields, **evidence,
        )
    return passed(f"Bank, PAN and GSTIN match all {len(earlier)} earlier version(s).")


@check("RISK_RESUBMISSIONS", Stage.RISK, title="No more than 3 resubmissions",
       rule="No more than 3 corrections and full resubmissions; more → review.",
       authority="Buyer's policy", kind="Policy",
       outcomes=("pass", "review"),
       database="This vendor's versions up to this run")
def resubmissions(ctx):
    """Corrections and full resubmissions so far, this one included. More than 3 → review."""
    versions = list(ctx.vendor.submissions.filter(
        version__lte=ctx.submission.version, kind__in=RESUBMISSION_KINDS,
    ).order_by("version").values_list("version", flat=True))
    count = len(versions)
    if count > MAX_RESUBMISSIONS:
        return review(
            f"Resubmitted {count} times (more than {MAX_RESUBMISSIONS}): runs {', '.join(map(str, versions))}.",
            count=count, versions=versions,
        )
    return passed(f"{count} resubmission(s) so far; review starts above {MAX_RESUBMISSIONS}.")
