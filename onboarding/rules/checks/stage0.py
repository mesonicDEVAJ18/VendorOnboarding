"""Stage 0 · Intake: was the email ours to process, and do we know what each file is?"""

from django.conf import settings
from django.utils.translation import gettext as _

from ...models import Stage
from ...reader import sniff
from ..engine import check, fix, na, passed, review


@check("INTAKE_SENDER", Stage.INTAKE, title="Email matched by reference and sender", needs_documents=True,
       rule="Documents come from the invited address with the reference in the subject. Files from any other address are held until the invited address confirms them; declined, or no answer in 5 days → review.",
       authority="Our invite record + the vendor's confirmation", kind="Own records",
       outcomes=("pass", "review"),
       reads=("vendor.invited_email", "vendor.reference", "holds"), documents="*")
def intake_sender(ctx):
    """Documents from an address other than the invited one are held (issue 4.4).

    While the invited address hasn't answered, they are simply not processed. Once it
    declines, or doesn't answer in time, a person must look: review.
    """
    flagged = [h for h in ctx.holds if h.flagged]
    if flagged:
        senders = sorted({h.sender for h in flagged})
        emails = {h.email_id for h in flagged}
        files = [d.filename for d in ctx.held if d.email_id in emails]
        answers = sorted({h.get_status_display().lower() for h in flagged})
        why = " and ".join(
            {"declined": "the invited address declined them", "no reply": "the invited address didn't reply in time"}[a]
            for a in answers
        )
        return review(
            f"Documents sent from an unknown address ({', '.join(senders)}); {why}.",
            senders=senders, invited=ctx.vendor.invited_email, held=files, answer=answers,
        )
    count = len(ctx.documents) + len(ctx.unrecognised)
    note = (f"Every attachment in use came from {ctx.vendor.invited_email} with {ctx.vendor.reference} "
            f"in the subject ({count} file(s)).")
    waiting = [h for h in ctx.holds if h.status == h.Status.PENDING]
    if waiting:
        note += (f" {len(waiting)} email(s) from {', '.join(sorted({h.sender for h in waiting}))} held until "
                 f"{ctx.vendor.invited_email} confirms; not processed.")
    confirmed = [h for h in ctx.holds if h.status == h.Status.CONFIRMED]
    if confirmed:
        note += f" {ctx.vendor.invited_email} confirmed {', '.join(sorted({h.sender for h in confirmed}))}."
    return passed(note)


@check("INTAKE_FILE_TYPES", Stage.INTAKE, title="Attachments identified by file name", needs_documents=True,
       rule="Every attachment has one known document type, from a word in its file name or the vendor's pick on the status page; an unrecognised file → fix.",
       authority="Buyer's rule pack", kind="Policy",
       outcomes=("pass", "na", "fix"),
       documents="*")
def intake_file_types(ctx):
    if ctx.unrecognised:
        names = ", ".join(d.filename for d in ctx.unrecognised)
        prefixes = ", ".join(ctx.pack.document_types)
        return fix(
            _("We couldn't tell what these files are: %(names)s. Choose their types on your status page, "
              "or send them again with the type in the file name (%(prefixes)s), for example PAN_acme.pdf.")
            % {"names": names, "prefixes": prefixes},
            f"No document type in the file name: {names}.",
            fields=["documents"], files=[d.filename for d in ctx.unrecognised],
        )
    if not ctx.documents:
        return na("Nothing to identify: no file in use.")
    return passed(f"Every file's type is known: {', '.join(sorted(ctx.documents))}.")


@check("INTAKE_FILE_CONTENT", Stage.INTAKE, title="Attachments are real PDF, JPEG or PNG files", needs_documents=True,
       rule="Each document in use is a PDF, JPEG or PNG by its first bytes, not empty and within the size limit; otherwise → fix.",
       authority="PDF (ISO 32000), JPEG and PNG file signatures", kind="Structure",
       outcomes=("pass", "na", "fix"),
       documents="*")
def intake_file_content(ctx):
    """Each attachment in use is a PDF, JPEG or PNG by its first bytes, not empty and within
    ``DOCUMENT_MAX_BYTES`` (issue 11.1). Catches broken, empty or disguised files before
    anything reads them. A document never inspected at intake (``file_format`` None) is skipped;
    an unrecognised file is INTAKE_FILE_TYPES' to ask for, and judged here once it has a type."""
    limit = settings.DOCUMENT_MAX_BYTES
    in_use = list(ctx.documents.values())
    problems, notes, fields, evidence, skipped = [], [], [], {}, []
    for document in in_use:
        if document.file_format is None:
            skipped.append(document.filename)
            continue
        if document.size == 0:
            problem, note = _("%(name)s is empty") % {"name": document.filename}, "empty"
        elif document.size > limit:
            problem = _("%(name)s is larger than %(limit)s MB") % {"name": document.filename, "limit": limit // (1024 * 1024)}
            note = f"{document.size} bytes, over the {limit}-byte limit"
        elif document.file_format not in sniff.FORMATS:
            problem = _("%(name)s isn't a PDF, JPEG or PNG file") % {"name": document.filename}
            note = "not a PDF, JPEG or PNG by its first bytes"
        else:
            evidence[document.filename] = document.file_format
            continue
        problems.append(problem)
        notes.append(f"{document.filename}: {note}")
        evidence[document.filename] = note
        fields.append(f"documents.{document.doc_type}")
    if problems:
        return fix(
            _("We can't use these files: %(problems)s. Send each one again as a PDF, JPEG or PNG.")
            % {"problems": "; ".join(problems)},
            "Unusable file(s): " + "; ".join(notes) + ".",
            fields=list(dict.fromkeys(fields)), **evidence,
        )
    if not evidence:
        return na("Nothing to inspect: no file in use" + (f" was inspected at intake ({', '.join(skipped)})" if skipped else "") + ".")
    note = f"{len(evidence)} file(s) are PDF, JPEG or PNG, not empty and within {limit // (1024 * 1024)} MB."
    if skipped:
        note += f" Not inspected at intake: {', '.join(skipped)}."
    return passed(note, **evidence)
