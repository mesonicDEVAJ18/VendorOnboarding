"""Stage 4 · Documents: expired, missing an expiry date, expiring soon, one file sent as two documents,
or what a document says differs from what was declared (epic #84).

Expiry dates are entered on the form; the rule pack says which documents need one.
Expiring within 30 days passes with a warning, and the daily job sends the
renewal reminder (issue 5.4).
"""

from datetime import timedelta

from django.utils import formats
from django.utils.translation import gettext as _

from ...models import Outcome, Stage
from ...reader import compare
from ..engine import Result, check, passed, review

RENEWAL_WINDOW = timedelta(days=30)


@check("DOC_EXPIRY", Stage.DOCUMENTS, title="Documents in date", needs_documents=True)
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
    dated = ", ".join(f"{t} until {d}" for t, d in evidence.items()) or "none needs a date"
    return passed(f"Every dated document is valid for 30+ days ({dated}).", **evidence)


@check("DOC_REUSED", Stage.DOCUMENTS, title="Each document is its own file", needs_documents=True)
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
    return passed(f"Each of the {len(ctx.documents)} document(s) in use is a different file.")


def _label(ctx, doc_type) -> str:
    rule = ctx.pack.document_rule(doc_type)
    return str(rule.label) if rule else doc_type


ID_DOCUMENTS = ("PAN", "GST", "BANK")


@check("DOC_IDS_MATCH", Stage.DOCUMENTS, title="Declared identifiers appear in the documents", needs_documents=True)
def doc_ids_match(ctx):
    """The PAN card carries the declared PAN, the GST certificate the GSTIN, the bank proof the
    account number (and, when it prints one, the declared IFSC or SWIFT) (issue 11.2).

    Read at intake from the text layer (or OCR, 11.3). A difference is review, never reject: a
    reader can confuse 0/O and 1/I. A file that wasn't read is not applicable, with the reason.
    """
    rows, not_read, flagged = [], {}, []
    for doc_type in ID_DOCUMENTS:
        document = ctx.documents.get(doc_type)
        if document is None:
            continue
        reading = ctx.reading(document)
        if reading is None:
            not_read[doc_type] = "not read at intake"
            continue
        if not reading.is_read:
            not_read[doc_type] = reading.reason or "not read"
            continue
        rows += compare.identifiers(doc_type, reading, ctx.submission)
    # The bank identifier only counts when the document prints one: a letter may name just the account.
    problems = [r for r in rows if r["result"] != compare.MATCH
                and not (r["field"] == "bank_id_value" and r["result"] == compare.NOT_FOUND)]
    evidence = {"matches": rows}
    if not_read:
        evidence["not_read"] = not_read
    unread = "; ".join(f"{t}: {why}" for t, why in not_read.items())
    if problems:
        flagged = list(dict.fromkeys(r["field"] for r in problems))
        described = "; ".join(
            f"{r['label']}: declared {r['declared']}, "
            + ("not found in the document" if r["result"] == compare.NOT_FOUND else f"document shows {', '.join(r['read'])}")
            for r in problems)
        return review(f"Declared identifiers differ from the documents: {described}.", fields=flagged, **evidence)
    if not rows:
        return passed(f"Not applicable: no identity, GST or bank document read{f' ({unread})' if unread else ''}.",
                      **evidence)
    note = f"{len(rows)} identifier(s) found as declared: " + ", ".join(r["label"] for r in rows) + "."
    if unread:
        note += f" Not read: {unread}."
    return passed(note, **evidence)
