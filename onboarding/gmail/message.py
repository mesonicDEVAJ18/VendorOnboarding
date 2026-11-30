"""Build outgoing MIME messages and parse Gmail API payloads.

Nothing here talks to Gmail, so the real and fake services share it.
"""

import base64
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, getaddresses, make_msgid, parseaddr


@dataclass(frozen=True)
class InboundAttachment:
    filename: str
    attachment_id: str
    mime_type: str
    size: int
    part_id: str


@dataclass
class InboundMessage:
    """One message read from the inbox. ``email_log`` is set once it is logged."""

    message_id: str
    thread_id: str
    from_address: str
    from_name: str
    to: list[str]
    subject: str
    rfc822_message_id: str
    date: str
    text_body: str
    attachments: list[InboundAttachment] = field(default_factory=list)
    email_log: object = None


def b64url_decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def build_raw(*, sender, sender_name, to, subject, text, html=None, in_reply_to=None) -> str:
    """The message as Gmail's ``raw`` field: base64url of the RFC 822 bytes.

    Header values containing line breaks raise ValueError (no header injection).
    """
    msg = EmailMessage()
    msg["From"] = formataddr((sender_name, sender)) if sender_name else sender
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=sender.rpartition("@")[2] or None)
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")


def parse_message(payload: dict) -> InboundMessage:
    """Turn a ``users.messages.get(format="full")`` response into an InboundMessage."""
    part = payload.get("payload", {})
    headers = _headers(part)
    from_name, from_address = parseaddr(headers.get("from", ""))
    to = [addr for _, addr in getaddresses([headers.get("to", "")]) if addr]

    text_body = ""
    attachments = []
    for p in _walk(part):
        body = p.get("body", {})
        if p.get("filename") and body.get("attachmentId"):
            attachments.append(InboundAttachment(
                filename=p["filename"],
                attachment_id=body["attachmentId"],
                mime_type=p.get("mimeType", ""),
                size=int(body.get("size", 0)),
                part_id=p.get("partId", ""),
            ))
        elif not text_body and p.get("mimeType") == "text/plain" and body.get("data"):
            text_body = _decode(b64url_decode(body["data"]), _charset(p))

    return InboundMessage(
        message_id=payload["id"],
        thread_id=payload.get("threadId", ""),
        from_address=from_address.lower(),
        from_name=from_name,
        to=to,
        subject=headers.get("subject", ""),
        rfc822_message_id=headers.get("message-id", ""),
        date=headers.get("date", ""),
        text_body=text_body,
        attachments=attachments,
    )


def _headers(part):
    return {h["name"].lower(): h["value"] for h in part.get("headers", [])}


def _walk(part):
    yield part
    for child in part.get("parts", []) or []:
        yield from _walk(child)


def _decode(data, charset):
    try:
        return data.decode(charset, errors="replace")
    except LookupError:  # unknown charset name
        return data.decode("utf-8", errors="replace")


def _charset(part):
    content_type = _headers(part).get("content-type", "")
    for param in content_type.split(";")[1:]:
        key, _, value = param.strip().partition("=")
        if key.lower() == "charset" and value:
            return value.strip('"')
    return "utf-8"
