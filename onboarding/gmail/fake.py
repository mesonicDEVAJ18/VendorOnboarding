"""In-memory Gmail transport for tests and local runs (issue 0.5).

Swap it in with ``GMAIL_SERVICE=onboarding.gmail.fake.FakeGmailService``. Only the
transport is fake: ``send()``, ``fetch_inbox()`` and ``get_attachment()`` are the
real ones from ``GmailService``, so every message is still logged and audited.

``get_gmail_service()`` builds a new instance on every call, so the mailbox is
shared by the class. Call ``FakeGmailService.reset()`` between tests (the
autouse fixture in ``tests/conftest.py`` does).
"""

import base64
import email
import logging
import uuid
from dataclasses import dataclass, field
from email import policy
from email.message import EmailMessage

from .base import GmailError, GmailService

logger = logging.getLogger(__name__)


@dataclass
class SentMessage:
    """One message handed to the fake transport, decoded for easy assertions."""

    raw: str
    thread_id: str | None
    message: EmailMessage = field(repr=False)

    @classmethod
    def from_raw(cls, raw, thread_id):
        message = email.message_from_bytes(base64.urlsafe_b64decode(raw), policy=policy.default)
        return cls(raw=raw, thread_id=thread_id, message=message)

    @property
    def to(self) -> list[str]:
        return [a.addr_spec.lower() for a in self.message["To"].addresses]

    @property
    def subject(self) -> str:
        return str(self.message["Subject"])

    @property
    def text(self) -> str:
        return self.message.get_body(("plain",)).get_content()

    @property
    def html(self) -> str:
        body = self.message.get_body(("html",))
        return body.get_content() if body else ""


class FakeGmailService(GmailService):
    """A mailbox in memory. ``fail`` holds transport calls that should raise GmailError:
    "send", "list", "profile" or "get:<message_id>"."""

    sent: list[SentMessage] = []
    inbox: dict[str, dict] = {}  # message_id -> users.messages.get payload, newest first like Gmail
    attachments: dict[tuple[str, str], bytes] = {}  # (message_id, attachment_id) -> bytes
    fail: set[str] = set()

    @classmethod
    def reset(cls):
        cls.sent.clear()
        cls.inbox = {}
        cls.attachments.clear()
        cls.fail.clear()

    @classmethod
    def deliver(cls, *, sender, subject, attachments=None, text="Documents attached.") -> str:
        """Put a message in the inbox, as a vendor's reply would arrive. Returns its Gmail ID.

        ``attachments`` maps file names to bytes; ``get_attachment()`` returns those bytes.
        """
        message_id = f"in-{uuid.uuid4().hex[:16]}"  # unique across runs: logged IDs are never re-read
        files = list((attachments or {}).items())
        for i, (_, data) in enumerate(files, start=1):
            cls.attachments[(message_id, f"{message_id}-att-{i}")] = data
        # Gmail lists newest first.
        cls.inbox = {message_id: build_payload(message_id, sender=sender, subject=subject, text=text,
                                               attachments=[(name, f"{message_id}-att-{i}", len(data))
                                                            for i, (name, data) in enumerate(files, start=1)]),
                     **cls.inbox}
        return message_id

    @classmethod
    def outbox(cls, to=None) -> list[SentMessage]:
        """Sent messages, optionally only those addressed to ``to``."""
        if to is None:
            return list(cls.sent)
        return [m for m in cls.sent if to.lower() in m.to]

    def _maybe_fail(self, name):
        if name in self.fail:
            raise GmailError(f"{name} failed")

    def _send_raw(self, raw, thread_id):
        self._maybe_fail("send")
        sent = SentMessage.from_raw(raw, thread_id)
        self.sent.append(sent)
        n = len(self.sent)
        logger.info("Fake Gmail sent %r to %s", sent.subject, ", ".join(sent.to))
        return {"id": f"sent-{n}", "threadId": thread_id or f"t-{n}"}

    def _list_message_ids(self, query):
        self._maybe_fail("list")
        return list(self.inbox)

    def _get_message(self, message_id):
        self._maybe_fail(f"get:{message_id}")
        try:
            return self.inbox[message_id]
        except KeyError:
            raise GmailError(f"404 message {message_id} not found") from None

    def _get_attachment_data(self, message_id, attachment_id):
        try:
            return self.attachments[(message_id, attachment_id)]
        except KeyError:
            raise GmailError("404 attachment not found") from None

    def _get_profile(self):
        self._maybe_fail("profile")
        return {"emailAddress": self.sender}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def build_payload(message_id, *, sender, subject, text="", attachments=()) -> dict:
    """A ``users.messages.get(format="full")`` response: multipart/mixed with text + attachments.

    ``attachments`` is a list of (filename, attachment_id, size).
    """
    parts = [{
        "partId": "0", "mimeType": "text/plain", "filename": "",
        "headers": [{"name": "Content-Type", "value": 'text/plain; charset="UTF-8"'}],
        "body": {"size": len(text), "data": _b64(text.encode())},
    }]
    for i, (filename, attachment_id, size) in enumerate(attachments, start=1):
        parts.append({
            "partId": str(i), "mimeType": "application/pdf", "filename": filename,
            "headers": [], "body": {"attachmentId": attachment_id, "size": size},
        })
    return {
        "id": message_id, "threadId": f"thread-{message_id}",
        "payload": {
            "mimeType": "multipart/mixed", "filename": "",
            "headers": [
                {"name": "From", "value": sender},
                {"name": "To", "value": "onboarding@example.com"},
                {"name": "Subject", "value": subject},
                {"name": "Message-ID", "value": f"<{message_id}@mail.example>"},
                {"name": "Date", "value": "Mon, 30 Nov 2026 10:00:00 +0530"},
            ],
            "body": {"size": 0}, "parts": parts,
        },
    }
