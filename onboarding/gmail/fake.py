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
        cls.inbox.clear()
        cls.attachments.clear()
        cls.fail.clear()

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
