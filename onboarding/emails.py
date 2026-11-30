"""Render an email's plain-text and HTML bodies from templates.

Each email is a pair of templates extending `email/base.txt` and `email/base.html`,
plus an optional one-line subject template:

    templates/email/invite.txt          {% extends "email/base.txt" %}
    templates/email/invite.html         {% extends "email/base.html" %}
    templates/email/invite_subject.txt  optional

This module only renders. Send the result through the Gmail service, after the
change commits:

    email = render_email("email/invite", {"vendor": vendor, "cta_url": url, "cta_label": "Open form"})
    transaction.on_commit(lambda: get_gmail_service().send(
        to=vendor.invited_email, subject=email.subject, text=email.text, html=email.html,
        kind=EmailLog.Kind.INVITE, vendor=vendor))
"""

import re
from dataclasses import dataclass

from django.template import TemplateDoesNotExist
from django.template.loader import render_to_string


@dataclass(frozen=True)
class RenderedEmail:
    subject: str
    text: str
    html: str


def render_email(template_prefix: str, context: dict | None = None) -> RenderedEmail:
    """Render `<prefix>.txt`, `<prefix>.html` and, if present, `<prefix>_subject.txt`."""
    context = context or {}
    text = render_to_string(f"{template_prefix}.txt", context)
    # Block tags leave blank lines behind; keep at most one empty line between paragraphs.
    text = re.sub(r"\n[ \t]*(?:\n[ \t]*)+\n", "\n\n", text).strip() + "\n"
    html = render_to_string(f"{template_prefix}.html", context)
    try:
        subject = render_to_string(f"{template_prefix}_subject.txt", context)
    except TemplateDoesNotExist:
        subject = ""
    # A subject is one line; templates often end with a newline.
    subject = " ".join(subject.split())
    return RenderedEmail(subject=subject, text=text, html=html)
