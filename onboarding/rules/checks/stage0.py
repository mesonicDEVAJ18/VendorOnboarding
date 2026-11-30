"""Stage 0 · Intake: was the email ours to process, and do we know what each file is?"""

from django.utils.translation import gettext as _

from ...models import Stage
from ..engine import check, fix, passed, review


@check("INTAKE_SENDER", Stage.INTAKE, title="Email matched by reference and sender", needs_documents=True)
def intake_sender(ctx):
    """Documents from an address other than the invited one are held (Flow 4.4)."""
    if ctx.held:
        senders = sorted({d.email.sender for d in ctx.held if d.email})
        return review(
            f"{len(ctx.held)} attachment(s) from {', '.join(senders) or 'an unknown sender'} are held: "
            f"the invited address is {ctx.vendor.invited_email}.",
            held=[d.filename for d in ctx.held], senders=senders, invited=ctx.vendor.invited_email,
        )
    count = len(ctx.documents) + len(ctx.unrecognised)
    return passed(f"Every attachment came from {ctx.vendor.invited_email} with {ctx.vendor.reference} "
                  f"in the subject ({count} file(s) in use).")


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
