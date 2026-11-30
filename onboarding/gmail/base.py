"""The Gmail service interface. All logging and auditing lives here.

Backends (the real Google one, the fake inbox in tests) implement only the
transport methods, so every backend logs every message the same way:
one ``EmailLog`` row plus one ``email.*`` audit event per message in or out.

Transactions: a send cannot be rolled back. Call ``send()`` after your own
change has committed (``transaction.on_commit``) or outside ``atomic()``, so a
rolled-back caller never leaves a sent email without its log.
"""

from abc import ABC, abstractmethod

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction

from ..audit import record, snapshot
from ..models import EmailLog
from .message import InboundMessage, build_raw, parse_message

LOGGED_FIELDS = [
    "direction", "kind", "status", "gmail_message_id", "gmail_thread_id",
    "sender", "recipients", "subject", "error",
]


class GmailError(Exception):
    """The Gmail API (or the network, or OAuth) failed."""


class GmailService(ABC):
    def __init__(self, *, sender=None, sender_name=None):
        self.sender = sender if sender is not None else settings.GMAIL_SENDER
        self.sender_name = sender_name if sender_name is not None else settings.GMAIL_SENDER_NAME

    # --- Transport: implemented by each backend ------------------------------------

    @abstractmethod
    def _send_raw(self, raw: str, thread_id: str | None) -> dict:
        """Send a base64url RFC 822 message. Returns ``{"id", "threadId"}``."""

    @abstractmethod
    def _list_message_ids(self, query: str) -> list[str]:
        """IDs of every message matching the Gmail search query, all pages."""

    @abstractmethod
    def _get_message(self, message_id: str) -> dict:
        """The ``users.messages.get(format="full")`` payload."""

    @abstractmethod
    def _get_attachment_data(self, message_id: str, attachment_id: str) -> bytes:
        """The decoded bytes of one attachment."""

    @abstractmethod
    def _get_profile(self) -> dict:
        """The ``users.getProfile`` payload."""

    # --- Public API ----------------------------------------------------------------

    def profile(self) -> str:
        """The connected mailbox's address. Raises GmailError."""
        return self._get_profile()["emailAddress"]

    def send(self, *, to, subject, text, kind, html=None, vendor=None,
             thread_id=None, in_reply_to=None) -> EmailLog:
        """Send one email and log it. Returns the EmailLog.

        An API failure does not raise: it returns a log with status FAILED and
        the error, and the caller checks ``log.status``. Bad arguments raise
        ValueError, and a missing configuration raises ImproperlyConfigured.
        """
        recipients = [to] if isinstance(to, str) else list(to)
        if not recipients:
            raise ValueError("send() needs at least one recipient.")
        if kind not in EmailLog.Kind.values or kind == EmailLog.Kind.INBOUND:
            raise ValueError(f"Not an outbound email kind: {kind!r}.")
        if not self.sender:
            raise ImproperlyConfigured("GMAIL_SENDER is not set. Add it to .env (see .env.example).")

        raw = build_raw(
            sender=self.sender, sender_name=self.sender_name, to=recipients,
            subject=subject, text=text, html=html, in_reply_to=in_reply_to,
        )
        log = EmailLog(
            vendor=vendor, direction=EmailLog.Direction.OUT, kind=kind,
            sender=self.sender, recipients=recipients, subject=subject,
        )
        try:
            result = self._send_raw(raw, thread_id)
        except GmailError as exc:
            log.status, log.error = EmailLog.Status.FAILED, str(exc)
            return self._save(log, "email.failed")
        log.status = EmailLog.Status.SENT
        log.gmail_message_id = result["id"]
        log.gmail_thread_id = result.get("threadId", "")
        return self._save(log, "email.sent")

    def fetch_inbox(self, query=None) -> list[InboundMessage]:
        """Read new inbox messages, log each once, and return them oldest first.

        Messages already logged are skipped, so calling this again is safe.
        Matching a message to a vendor is stage 0's job, so ``vendor`` is empty.
        A failed listing is logged as a FAILED inbound row, then raises GmailError.
        A message that fails to load is logged the same way and skipped.
        """
        query = query or settings.GMAIL_INBOX_QUERY
        try:
            ids = self._list_message_ids(query)
        except GmailError as exc:
            self._log_inbound_failure(f"Listing the inbox failed: {exc}")
            raise

        known = set(
            EmailLog.objects.filter(direction=EmailLog.Direction.IN, gmail_message_id__in=ids)
            .values_list("gmail_message_id", flat=True)
        )
        messages = []
        for message_id in reversed(ids):  # Gmail lists newest first
            if message_id in known:
                continue
            try:
                inbound = parse_message(self._get_message(message_id))
            except GmailError as exc:
                self._log_inbound_failure(f"Reading message {message_id} failed: {exc}")
                continue
            log = self._log_inbound(inbound)
            if log is not None:
                inbound.email_log = log
                messages.append(inbound)
        return messages

    def get_message(self, message_id) -> InboundMessage:
        """Read one message again (not logged: it was logged when first fetched). Raises GmailError."""
        return parse_message(self._get_message(message_id))

    def get_attachment(self, message_id, attachment_id, filename=None) -> bytes:
        """The attachment's bytes. Raises GmailError.

        Gmail attachment IDs are not stable across fetches. If the stored ID
        fails and ``filename`` is given, look the attachment up again by name.
        """
        try:
            return self._get_attachment_data(message_id, attachment_id)
        except GmailError:
            if not filename:
                raise
        matches = [
            a for a in parse_message(self._get_message(message_id)).attachments
            if a.filename == filename
        ]
        if not matches:
            raise GmailError(f"No attachment named {filename!r} in message {message_id}.")
        return self._get_attachment_data(message_id, matches[0].attachment_id)

    # --- Logging -------------------------------------------------------------------

    def _save(self, log, action):
        log.subject = log.subject[:998]
        with transaction.atomic():
            log.save()
            record(action, target=log, after=snapshot(log, LOGGED_FIELDS))
        return log

    def _log_inbound(self, inbound):
        log = EmailLog(
            direction=EmailLog.Direction.IN, kind=EmailLog.Kind.INBOUND,
            status=EmailLog.Status.RECEIVED, gmail_message_id=inbound.message_id,
            gmail_thread_id=inbound.thread_id, sender=inbound.from_address[:320],
            recipients=inbound.to, subject=inbound.subject,
        )
        try:
            return self._save(log, "email.received")
        except IntegrityError:  # logged concurrently by another run
            return None

    def _log_inbound_failure(self, error):
        self._save(
            EmailLog(
                direction=EmailLog.Direction.IN, kind=EmailLog.Kind.INBOUND,
                status=EmailLog.Status.FAILED, error=error,
            ),
            "email.failed",
        )
