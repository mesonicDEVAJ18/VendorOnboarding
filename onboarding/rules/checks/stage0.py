"""Stage 0 · Intake: was the email ours to process, and do we know what each file is?"""

from django.utils.translation import gettext as _

from ...models import Stage
from ..engine import check, fix, passed, review


@check("INTAKE_SENDER", Stage.INTAKE, title="Email matched by reference and sender", needs_documents=True)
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


@check("INTAKE_FILE_TYPES", Stage.INTAKE, title="Attachments identified by file name", needs_documents=True)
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
    types = ", ".join(sorted(ctx.documents)) or "none"
    return passed(f"Every file's type is known: {types}.")
