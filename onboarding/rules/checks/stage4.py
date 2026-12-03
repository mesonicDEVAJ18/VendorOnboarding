"""Stage 4 · Documents: expired, missing an expiry date, expiring soon, one file sent as two documents,
or what a document says differs from what was declared (epic #84).

Expiry dates are entered on the form; the rule pack says which documents need one.
Expiring within 30 days passes with a warning, and the daily job sends the
renewal reminder (issue 5.4).
"""

import re
from datetime import timedelta

from django.utils import formats
from django.utils.translation import gettext as _

from ...models import DocumentType, Outcome, Stage
from ...reader import compare
from ..engine import Result, check, na, passed, review
from ..packs import CERTIFICATE_TYPES, EDITORS

RENEWAL_WINDOW = timedelta(days=30)


@check("DOC_EXPIRY", Stage.DOCUMENTS, title="Documents in date", needs_documents=True,
       rule="Every document that needs a date has one on the form and is in date; expired or missing → fix; expiring within 30 days → warn, and the daily job sends the renewal notice.",
       authority="The issuer (insurer, foreign tax authority), as declared", kind="Policy",
       outcomes=("pass", "na", "warn", "fix"),
       reads=("insurance_expiry", "trc_expiry"), documents=("INSURANCE", "TRC"))
def doc_expiry(ctx):
    today = ctx.now.date()
    fixes, warnings, notes, fields, evidence = [], [], [], [], {}
    for rule in ctx.pack.documents:
        if not rule.expiry_required:
            continue
        if not rule.required and rule.type not in ctx.documents:
            continue  # optional and not sent: nothing to date
        expiry = getattr(ctx.submission, rule.expiry_field)
        evidence[rule.type] = expiry.isoformat() if expiry else None
        if expiry is None:
            fixes.append(_("Enter the expiry date of your %(doc)s.") % {"doc": rule.label})
            notes.append(f"{rule.type}: no expiry date")
            fields.append(rule.expiry_field)
        elif expiry <= today:
            fixes.append(_("Your %(doc)s expired on %(date)s. Send a current one and update the date.")
                         % {"doc": rule.label, "date": formats.date_format(expiry)})
            notes.append(f"{rule.type}: expired {expiry.isoformat()}")
            fields += [rule.expiry_field, f"documents.{rule.type}"]
        elif expiry - today <= RENEWAL_WINDOW:
            warnings.append(_("Your %(doc)s expires on %(date)s. We'll remind you to renew it.")
                            % {"doc": rule.label, "date": formats.date_format(expiry)})
            notes.append(f"{rule.type}: expires in {(expiry - today).days} days; renewal reminder due")
    if fixes:
        return Result(Outcome.FIX, " ".join(fixes), "; ".join(notes) + ".", fields, evidence)
    if warnings:
        return Result(Outcome.WARN, " ".join(warnings), "; ".join(notes) + ".", [], evidence)
    if not evidence:
        return na("Not applicable: no document in use needs an expiry date.")
    dated = ", ".join(f"{t} until {d}" for t, d in evidence.items())
    return passed(f"Every dated document is valid for 30+ days ({dated}).", **evidence)


@check("DOC_REUSED", Stage.DOCUMENTS, title="Each document is its own file", needs_documents=True,
       rule="Each document type is its own file (SHA-256); one file sent as two types → fix for the later type.",
       authority="Our own records (SHA-256)", kind="Own records",
       outcomes=("pass", "na", "fix"),
       documents="*")
def doc_reused(ctx):
    """The same file (SHA-256) sent as two document types (issue 4.9).

    The first type in the rule pack's order keeps the file; the vendor is asked for the
    others, each as its own file.
    """
    order = {t: i for i, t in enumerate(ctx.pack.document_types)}
    by_hash = {}
    for doc_type, document in ctx.documents.items():
        if document.sha256:
            by_hash.setdefault(document.sha256, []).append(doc_type)
    messages, notes, fields, evidence = [], [], [], {}
    for digest, types in by_hash.items():
        if len(types) < 2:
            continue
        types.sort(key=lambda t: (order.get(t, len(order)), t))
        keep, again = types[0], types[1:]
        name = ctx.documents[keep].filename
        label = _label(ctx, keep)
        others = ", ".join(_label(ctx, t) for t in again)
        messages.append(_("We received the same file (%(name)s) as your %(first)s and your %(others)s. "
                          "Send your %(others)s as its own file.")
                        % {"name": name, "first": label, "others": others})
        notes.append(f"{name} (sha256 {digest[:12]}…) used as {', '.join(types)}")
        fields += [f"documents.{t}" for t in again]
        evidence[name] = types
    if messages:
        return Result(Outcome.FIX, " ".join(messages), "Same file sent as more than one document: "
                      + "; ".join(notes) + ".", fields, evidence)
    if len(ctx.documents) < 2:
        return na(f"Nothing to compare: {len(ctx.documents)} document in use.")
    return passed(f"Each of the {len(ctx.documents)} documents in use is a different file.")


def _label(ctx, doc_type) -> str:
    rule = ctx.pack.document_rule(doc_type)
    return str(rule.label) if rule else doc_type


ID_DOCUMENTS = ("PAN", "GST", "BANK")


def _read(ctx, types=None, *, typed=True):
    """([(doc_type, document, reading)] for documents in use that were read, {type: why not compared}).

    With ``typed`` (the comparison checks), a document whose text carries none of its type's markers
    isn't compared: DOC_TYPE_MATCH asks for it again, and its fields would only add noise."""
    found, not_read = [], {}
    for doc_type, document in ctx.documents.items():
        if types is not None and doc_type not in types:
            continue
        reading = ctx.reading(document)
        if reading is None:
            not_read[doc_type] = "not read at intake"
        elif not reading.is_read:
            not_read[doc_type] = reading.reason or "not read"
        elif typed and not reading.markers(doc_type):
            not_read[doc_type] = "doesn't read as this document type (DOC_TYPE_MATCH)"
        else:
            found.append((doc_type, document, reading))
    order = {t: i for i, t in enumerate(ctx.pack.document_types)}
    found.sort(key=lambda item: order.get(item[0], len(order)))
    return found, not_read


def _unread(not_read) -> str:
    return "; ".join(f"{t}: {why}" for t, why in not_read.items())


def _described(rows) -> str:
    return "; ".join(
        f"{r['label']}: declared {r['declared']}, "
        + ("not found in the document" if r["result"] == compare.NOT_FOUND
           else f"document shows {', '.join(str(v) for v in r['read'])}")
        for r in rows)


def _mark_prefilled(ctx, rows) -> int:
    """Flag matches whose declared value was pre-filled from a document and left as read (11.5):
    "declared = read" proves nothing for them. Returns how many."""
    sources = ctx.submission.field_sources or {}
    count = 0
    for row in rows:
        source = sources.get(row["field"]) or {}
        if source.get("source") == "document":
            row["prefilled"] = source.get("document", "")
            count += row["result"] == compare.MATCH
    return count


def _compared(rows, not_read, *, problems, what, nothing, ctx=None):
    """Review on ``problems`` (rows), else pass; n/a when nothing was compared."""
    prefilled = _mark_prefilled(ctx, rows) if ctx is not None else 0
    evidence = {"matches": rows}
    if not_read:
        evidence["not_read"] = not_read
    unread = _unread(not_read)
    if problems:
        return review(f"{what} differ from the documents: {_described(problems)}.",
                      fields=list(dict.fromkeys(r["field"] for r in problems)), **evidence)
    if not rows:
        return na(f"Not applicable: {nothing}{f' ({unread})' if unread else ''}.", **evidence)
    matched = [r for r in rows if r["result"] == compare.MATCH]
    note = f"{len(matched)} of {len(rows)} compared as declared: " + ", ".join(r["label"] for r in matched) + "."
    unfound = [r["label"] for r in rows if r["result"] == compare.NOT_FOUND]
    if unfound:
        note += f" Not printed on the document: {', '.join(unfound)}."
    if unread:
        note += f" Not read: {unread}."
    if prefilled:
        note += (f" {prefilled} match(es) were pre-filled from the documents and left as read: they prove nothing "
                 "on their own; the checks between documents and against other vendors carry the weight.")
    return passed(note, **evidence)


@check("DOC_IDS_MATCH", Stage.DOCUMENTS, title="Declared identifiers appear in the documents", needs_documents=True,
       rule="The PAN card carries the declared PAN, the GST certificate the GSTIN, the bank proof the account number and (when printed) the IFSC or SWIFT; a MICR printed on the bank proof is the IFSC branch's MICR; a mismatch or a number not found → review.",
       authority="The issuers (Income Tax Department, GSTN, the bank); RBI for the MICR", kind="Document / List",
       outcomes=("pass", "na", "review"),
       reads=("tax_ids.PAN", "tax_ids.GSTIN", "gst_registered", "account_number", "bank_id_type", "bank_id_value"), documents=("PAN", "GST", "BANK"), lists=("ifsc",))
def doc_ids_match(ctx):
    """The PAN card carries the declared PAN, the GST certificate the GSTIN, the bank proof the
    account number (and, when it prints one, the declared IFSC or SWIFT) (issue 11.2); a MICR on
    the bank proof is the declared IFSC branch's MICR (11.4).

    Read at intake from the text layer or by OCR. A difference is review, never reject: a reader
    can confuse 0/O and 1/I. A file that wasn't read is not applicable, with the reason.
    """
    found, not_read = _read(ctx, ID_DOCUMENTS)
    rows = []
    for doc_type, _document, reading in found:
        rows += compare.identifiers(doc_type, reading, ctx.submission)
        if doc_type == "BANK":
            rows += compare.micr(reading, ctx.submission, ctx.lists)
    # The bank identifier and MICR only count when the document prints them: a letter may name just the account.
    problems = [r for r in rows if r["result"] != compare.MATCH
                and not (r["field"] in ("bank_id_value", "micr") and r["result"] == compare.NOT_FOUND)]
    return _compared(rows, not_read, problems=problems, what="Declared identifiers", ctx=ctx,
                     nothing="no identity, GST or bank document read")


def _doc_label(ctx, doc_type) -> str:
    rule = ctx.pack.document_rule(doc_type)
    if rule:
        return str(rule.label)
    try:
        return str(DocumentType(doc_type).label)
    except ValueError:
        return doc_type


@check("DOC_TYPE_MATCH", Stage.DOCUMENTS, title="Each file is the document it claims to be", needs_documents=True,
       rule="Each document read carries its type's markers (“Permanent Account Number”, “Form GST REG-06”, …); a file that reads as another type or as none → fix; a file re-typed at intake → fix asking for the type its name claimed, unless a file of that type is already in.",
       authority="The issuer's document format: Income Tax Department, GSTN, the bank, Ministry of MSME, the insurer, the foreign tax authority", kind="Document",
       outcomes=("pass", "na", "fix"),
       documents="*")
def doc_type_match(ctx):
    """Each document read carries its type's markers (the rule pack's DOCUMENT_MARKERS, issue 11.4).

    Intake already re-typed a file that reads as another type when its name said otherwise: the type
    its name claimed is asked for (fix), unless a file of that type is already in (then only noted;
    decided with the user: this check fixes, never warns). A file whose text carries none of its
    type's markers is asked for again (fix): it reads as another type (the vendor picked this one on
    the status page) or as nothing we know.
    """
    found, not_read = _read(ctx, typed=False)
    fixes, notes, fields, evidence = [], [], [], {}
    for doc_type, document, reading in found:
        label = _doc_label(ctx, doc_type)
        evidence[document.filename] = {"type": doc_type, "type_read": reading.type_read or "none",
                                       "markers": (reading.fields or {}).get("markers", {})}
        if reading.markers(doc_type):
            declared = reading.declared_type
            if declared and declared != doc_type:
                note = f"{document.filename}: named {declared}, reads as {doc_type}; re-typed"
                if declared in ctx.pack.document_types and declared not in ctx.documents:
                    fixes.append(_("You sent %(name)s as your %(declared)s, but it is your %(doc)s, so we filed "
                                   "it as that. Send your %(declared)s.")
                                 % {"name": document.filename, "doc": label, "declared": _doc_label(ctx, declared)})
                    fields.append(f"documents.{declared}")
                    note += f"; no {declared} in, asked for"
                elif declared in ctx.documents:
                    note += f"; a {declared} is already in"
                notes.append(note)
            continue
        if reading.type_read:
            fixes.append(_("%(name)s reads as your %(other)s, not your %(doc)s. Choose its type on your status "
                           "page, or send your %(doc)s.")
                         % {"name": document.filename, "other": _doc_label(ctx, reading.type_read), "doc": label})
            notes.append(f"{document.filename}: filed as {doc_type}, reads as {reading.type_read}")
        else:
            fixes.append(_("We couldn't recognise %(name)s as your %(doc)s. Send a clear copy of your %(doc)s.")
                         % {"name": document.filename, "doc": label})
            notes.append(f"{document.filename}: filed as {doc_type}, carries no document type's markers")
        fields.append(f"documents.{doc_type}")
    if not_read:
        evidence["not_read"] = not_read
    if fixes:
        return Result(Outcome.FIX, " ".join(fixes), "; ".join(notes) + ".", fields, evidence)
    if not found:
        return na(f"Not applicable: no document read{f' ({_unread(not_read)})' if not_read else ''}.", **evidence)
    note = f"{len(found)} document(s) read as their type: " + ", ".join(t for t, _d, _r in found) + "."
    if notes:
        note += " " + "; ".join(notes) + "."
    if not_read:
        note += f" Not read: {_unread(not_read)}."
    return passed(note, **evidence)


@check("DOC_DETAILS_MATCH", Stage.DOCUMENTS, title="Names and details match the documents", needs_documents=True,
       rule="Names, constitution of business, address state, Udyam state, insured name, TRC country and tax ID read from the documents match the form; a mismatch → review.",
       authority="The issuers, as printed on the documents", kind="Document",
       outcomes=("pass", "na", "review"),
       reads=("legal_name", "trade_name", "entity_type", "state_region", "account_holder_name", "country", "tax_ids.TAX_ID"), documents="*")
def doc_details_match(ctx):
    """Names (normalised), business type, address state, Udyam state, TRC country and tax ID read from
    the documents against the form (issue 11.4). A mismatch is review; a detail not printed is noted."""
    found, not_read = _read(ctx)
    rows = []
    for doc_type, _document, reading in found:
        rows += compare.details(doc_type, reading, ctx.submission)
    problems = [r for r in rows if r["result"] == compare.MISMATCH]
    return _compared(rows, not_read, problems=problems, what="Declared details", ctx=ctx, nothing="no document read")


@check("DOC_EXPIRY_MATCH", Stage.DOCUMENTS, title="Expiry dates match the documents", needs_documents=True,
       rule="The insurance end of cover and the TRC's validity read from the document equal the dates on the form; a difference → review.",
       authority="The insurer; the foreign tax authority", kind="Document",
       outcomes=("pass", "na", "review"),
       reads=("insurance_expiry", "trc_expiry"), documents=("INSURANCE", "TRC"))
def doc_expiry_match(ctx):
    """The end of cover on the insurance certificate and the TRC's validity, read from the document,
    are the dates typed on the form (issue 11.4). A different date is review."""
    found, not_read = _read(ctx, ("INSURANCE", "TRC"))
    rows = []
    for doc_type, _document, reading in found:
        rows += compare.expiry(doc_type, reading, ctx.submission)
    problems = [r for r in rows if r["result"] == compare.MISMATCH]
    return _compared(rows, not_read, problems=problems, what="Declared expiry dates", ctx=ctx,
                     nothing="no dated document read")


@check("DOC_CROSS_MATCH", Stage.DOCUMENTS, title="Documents agree with each other", needs_documents=True,
       rule="The PAN printed on the PAN card is inside the GSTIN printed on the GST certificate; otherwise → review.",
       authority="Income Tax Department + GSTN", kind="Document",
       outcomes=("pass", "na", "review"), packs=("IN",),
       documents=("PAN", "GST"))
def doc_cross_match(ctx):
    """The PAN printed on the PAN card is the PAN inside the GSTIN printed on the GST certificate
    (issue 11.4): the documents against each other, whatever the form says."""
    found, not_read = _read(ctx, ("PAN", "GST"))
    readings = {doc_type: reading for doc_type, _document, reading in found}
    pan, gst = readings.get("PAN"), readings.get("GST")
    evidence = {"not_read": not_read} if not_read else {}
    if not (pan and gst and pan.ids("PAN") and gst.ids("GSTIN")):
        return na("Not applicable: needs the PAN card and the GST certificate read, each with its number.",
                  **evidence)
    inside = [g[2:12] for g in gst.ids("GSTIN")]
    row = {"doc_type": "PAN", "field": "tax_ids.PAN",
           "label": "PAN card · PAN vs the PAN inside the GST certificate's GSTIN",
           "declared": ", ".join(pan.ids("PAN")), "read": inside,
           "result": compare.MATCH if set(pan.ids("PAN")) & set(inside) else compare.MISMATCH}
    if row["result"] == compare.MISMATCH:
        return review(f"The PAN card shows {row['declared']}, but the GST certificate's GSTIN carries "
                      f"{', '.join(inside)}.", fields=["tax_ids.PAN", "tax_ids.GSTIN"], matches=[row], **evidence)
    return passed(f"The PAN card's PAN {row['declared']} is inside the GST certificate's GSTIN.",
                  matches=[row], **evidence)


@check("DOC_METADATA", Stage.DOCUMENTS, title="Certificates not edited", needs_documents=True,
       rule="A PAN card, GST certificate, MSME or TRC PDF was not last saved by an image editor or an online PDF editor (Producer / Creator); otherwise → review.",
       authority="The file itself (PDF metadata)", kind="Document",
       outcomes=("pass", "na", "review"),
       documents=("PAN", "GST", "MSME", "TRC"))
def doc_metadata(ctx):
    """A government certificate (PAN card, GST certificate, Udyam, TRC) whose PDF was last saved by an
    image editor or an online PDF editor (the rule pack's EDITORS, in Producer or Creator) → review
    (issue 11.4). Photos and scans carry no such metadata: not applicable."""
    found, _not_read = _read(ctx, CERTIFICATE_TYPES)
    flagged, evidence, checked = [], {}, []
    for doc_type, document, reading in found:
        metadata = reading.metadata or {}
        tools = " ".join(str(metadata.get(k) or "") for k in ("producer", "creator")).upper()
        if not tools.strip():
            continue
        checked.append(doc_type)
        evidence[document.filename] = {k: metadata.get(k, "") for k in ("producer", "creator", "created", "modified")}
        editors = [e for e in EDITORS if re.search(rf"(?<![A-Z0-9]){re.escape(e)}(?![A-Z0-9])", tools)]
        if editors:
            flagged.append((doc_type, document, editors))
    if flagged:
        described = "; ".join(f"{d.filename} ({t}) last saved by {', '.join(e)}" for t, d, e in flagged)
        return review(f"Certificate saved by an editor: {described}.",
                      fields=[f"documents.{t}" for t, _d, _e in flagged], **evidence)
    if not checked:
        return na("Not applicable: no certificate PDF with producer metadata read.", **evidence)
    return passed(f"{len(checked)} certificate(s) not saved by an editor: {', '.join(checked)}.", **evidence)
