import base64
import email
from email import policy
from unittest.mock import MagicMock

import httplib2
import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from googleapiclient.errors import HttpError

from onboarding.gmail import GmailError, GmailService, get_gmail_service
from onboarding.gmail.google import GoogleGmailService
from onboarding.gmail.message import parse_message
from onboarding.models import AuditEvent, EmailLog, Vendor

STUB = "tests.test_gmail.StubGmailService"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def gmail_payload(message_id, *, sender="Ops <ops@acme.example>", subject="Re: VND-0001 documents",
                  text="Documents attached.", attachments=()):
    """A users.messages.get(format="full") response: multipart/mixed with text + attachments."""
    parts = [{
        "partId": "0", "mimeType": "text/plain", "filename": "",
        "headers": [{"name": "Content-Type", "value": 'text/plain; charset="UTF-8"'}],
        "body": {"size": len(text), "data": b64(text.encode())},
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


class StubGmailService(GmailService):
    """In-memory transport, to test the shared logging without a network."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.sent = []
        self.inbox = {}  # message_id -> payload, newest first like Gmail
        self.attachments = {}  # (message_id, attachment_id) -> bytes
        self.fail = set()  # transport method names that raise GmailError

    def _maybe_fail(self, name):
        if name in self.fail:
            raise GmailError(f"{name} failed")

    def _send_raw(self, raw, thread_id):
        self._maybe_fail("send")
        self.sent.append((raw, thread_id))
        return {"id": f"sent-{len(self.sent)}", "threadId": thread_id or f"t-{len(self.sent)}"}

    def _list_message_ids(self, query):
        self._maybe_fail("list")
        return list(self.inbox)

    def _get_message(self, message_id):
        self._maybe_fail(f"get:{message_id}")
        return self.inbox[message_id]

    def _get_attachment_data(self, message_id, attachment_id):
        try:
            return self.attachments[(message_id, attachment_id)]
        except KeyError:
            raise GmailError("404 attachment not found") from None

    def _get_profile(self):
        self._maybe_fail("profile")
        return {"emailAddress": self.sender}


@pytest.fixture(autouse=True)
def gmail_settings(settings):
    settings.GMAIL_SENDER = "onboarding@example.com"
    settings.GMAIL_SENDER_NAME = "Vendor Onboarding"
    settings.GMAIL_INBOX_QUERY = "in:inbox -from:me subject:VND"
    return settings


@pytest.fixture
def vendor(db):
    return Vendor.objects.create(name="Acme Technologies", invited_email="ops@acme.example")


@pytest.fixture
def stub(db):
    return StubGmailService()


def decode_raw(raw):
    return email.message_from_bytes(base64.urlsafe_b64decode(raw), policy=policy.default)


# --- Sending -----------------------------------------------------------------------


def test_send_logs_and_audits(stub, vendor):
    log = stub.send(to="ops@acme.example", subject="Welcome VND-0001", text="Hello",
                    html="<p>Hello</p>", kind=EmailLog.Kind.INVITE, vendor=vendor)

    assert log.pk and log.status == EmailLog.Status.SENT
    assert (log.direction, log.kind) == (EmailLog.Direction.OUT, EmailLog.Kind.INVITE)
    assert (log.gmail_message_id, log.gmail_thread_id) == ("sent-1", "t-1")
    assert log.sender == "onboarding@example.com"
    assert log.recipients == ["ops@acme.example"]
    event = AuditEvent.objects.get(action="email.sent")
    assert event.vendor == vendor and event.target == log
    assert event.after["status"] == "sent"

    msg = decode_raw(stub.sent[0][0])
    assert msg["To"] == "ops@acme.example"
    assert msg["From"] == "Vendor Onboarding <onboarding@example.com>"
    assert msg["Subject"] == "Welcome VND-0001"
    assert msg.get_body(("plain",)).get_content().strip() == "Hello"
    assert msg.get_body(("html",)).get_content().strip() == "<p>Hello</p>"


def test_reply_threads_the_message(stub):
    stub.send(to=["a@x.example", "b@x.example"], subject="Re: VND-0001", text="ok",
              kind=EmailLog.Kind.PENDING, thread_id="thread-9", in_reply_to="<m1@mail.example>")
    raw, thread_id = stub.sent[0]
    msg = decode_raw(raw)
    assert thread_id == "thread-9"
    assert msg["In-Reply-To"] == msg["References"] == "<m1@mail.example>"
    assert msg["To"] == "a@x.example, b@x.example"


def test_send_failure_returns_failed_log_without_raising(stub, vendor):
    stub.fail.add("send")
    log = stub.send(to="ops@acme.example", subject="Hi", text="x", kind=EmailLog.Kind.INVITE, vendor=vendor)
    assert log.pk and log.status == EmailLog.Status.FAILED
    assert log.error == "send failed" and log.gmail_message_id == ""
    assert AuditEvent.objects.filter(action="email.failed", vendor=vendor).count() == 1


@pytest.mark.parametrize("kwargs", [
    {"to": [], "kind": EmailLog.Kind.INVITE},
    {"to": "a@x.example", "kind": EmailLog.Kind.INBOUND},
    {"to": "a@x.example", "kind": "nonsense"},
])
def test_send_rejects_bad_arguments(stub, kwargs):
    with pytest.raises(ValueError):
        stub.send(subject="s", text="t", **kwargs)
    assert not EmailLog.objects.exists()


def test_header_injection_is_refused(stub):
    with pytest.raises(ValueError):
        stub.send(to="a@x.example", subject="Hi\nBcc: evil@x.example", text="t", kind=EmailLog.Kind.INVITE)
    assert not stub.sent


def test_send_needs_a_sender(db, settings):
    settings.GMAIL_SENDER = ""
    with pytest.raises(ImproperlyConfigured):
        StubGmailService().send(to="a@x.example", subject="s", text="t", kind=EmailLog.Kind.INVITE)


# --- Reading the inbox -------------------------------------------------------------


def test_fetch_inbox_parses_logs_and_dedupes(stub):
    stub.inbox = {
        "m2": gmail_payload("m2", attachments=[("PAN_acme.pdf", "att-pan", 1200), ("GST_acme.pdf", "att-gst", 900)]),
        "m1": gmail_payload("m1", sender="someone@other.example", subject="VND-0001 question"),
    }
    messages = stub.fetch_inbox()

    assert [m.message_id for m in messages] == ["m1", "m2"]  # oldest first
    m2 = messages[1]
    assert m2.from_address == "ops@acme.example" and m2.from_name == "Ops"
    assert m2.subject == "Re: VND-0001 documents"
    assert m2.text_body == "Documents attached."
    assert m2.rfc822_message_id == "<m2@mail.example>"
    assert [(a.filename, a.attachment_id, a.size) for a in m2.attachments] == [
        ("PAN_acme.pdf", "att-pan", 1200), ("GST_acme.pdf", "att-gst", 900),
    ]
    log = m2.email_log
    assert (log.direction, log.kind, log.status) == ("in", "inbound", "received")
    assert log.gmail_message_id == "m2" and log.sender == "ops@acme.example" and log.vendor is None
    assert AuditEvent.objects.filter(action="email.received").count() == 2

    stub.inbox = {"m3": gmail_payload("m3"), **stub.inbox}
    again = stub.fetch_inbox()
    assert [m.message_id for m in again] == ["m3"]
    assert EmailLog.objects.filter(direction="in").count() == 3


def test_fetch_inbox_listing_failure_is_logged_then_raised(stub):
    stub.fail.add("list")
    with pytest.raises(GmailError):
        stub.fetch_inbox()
    log = EmailLog.objects.get()
    assert (log.direction, log.status) == ("in", "failed") and "list failed" in log.error


def test_fetch_inbox_skips_a_message_that_fails_to_load(stub):
    stub.inbox = {"m2": gmail_payload("m2"), "m1": gmail_payload("m1")}
    stub.fail.add("get:m1")
    messages = stub.fetch_inbox()
    assert [m.message_id for m in messages] == ["m2"]
    failed = EmailLog.objects.get(status="failed")
    assert failed.gmail_message_id == "" and "m1" in failed.error
    stub.fail.clear()
    assert [m.message_id for m in stub.fetch_inbox()] == ["m1"]  # retried on the next run


def test_inbound_message_is_logged_once(db):
    EmailLog.objects.create(direction="in", kind="inbound", status="received", gmail_message_id="m1")
    with pytest.raises(IntegrityError), transaction.atomic():
        EmailLog.objects.create(direction="in", kind="inbound", status="received", gmail_message_id="m1")
    # Blank IDs (failures) and outbound rows are not constrained.
    EmailLog.objects.create(direction="in", kind="inbound", status="failed")
    EmailLog.objects.create(direction="in", kind="inbound", status="failed")
    EmailLog.objects.create(direction="out", kind="invite", status="sent", gmail_message_id="m1")


def test_parse_handles_single_part_message():
    payload = {"id": "m1", "threadId": "t1", "payload": {
        "mimeType": "text/plain", "filename": "",
        "headers": [{"name": "From", "value": "A@X.example"}, {"name": "Subject", "value": "VND-0001"}],
        "body": {"data": b64("hi".encode())},
    }}
    msg = parse_message(payload)
    assert (msg.from_address, msg.text_body, msg.attachments) == ("a@x.example", "hi", [])


# --- Attachments -------------------------------------------------------------------


def test_get_attachment_returns_bytes(stub):
    stub.attachments[("m1", "att-1")] = b"%PDF-1.4 data"
    assert stub.get_attachment("m1", "att-1") == b"%PDF-1.4 data"


def test_stale_attachment_id_is_resolved_by_filename(stub):
    stub.inbox["m1"] = gmail_payload("m1", attachments=[("PAN_acme.pdf", "att-fresh", 4)])
    stub.attachments[("m1", "att-fresh")] = b"data"
    assert stub.get_attachment("m1", "att-stale", filename="PAN_acme.pdf") == b"data"
    with pytest.raises(GmailError):
        stub.get_attachment("m1", "att-stale")
    with pytest.raises(GmailError):
        stub.get_attachment("m1", "att-stale", filename="BANK_acme.pdf")


# --- Swapping backends -------------------------------------------------------------


def test_factory_uses_configured_backend(settings):
    settings.GMAIL_SERVICE = STUB
    assert isinstance(get_gmail_service(), StubGmailService)


def test_real_backend_class_resolves(settings):
    settings.GMAIL_SERVICE = "onboarding.gmail.google.GoogleGmailService"
    assert isinstance(get_gmail_service(), GoogleGmailService)


def test_real_backend_checks_credentials_on_use_not_import(db, settings):
    settings.GMAIL_REFRESH_TOKEN = ""
    service = GoogleGmailService()  # constructing needs no credentials
    with pytest.raises(ImproperlyConfigured, match="GMAIL_REFRESH_TOKEN"):
        service.profile()


# --- Google backend (mocked API client) --------------------------------------------


def http_error(status):
    return HttpError(httplib2.Response({"status": status}), b'{"error": {"message": "nope"}}')


@pytest.fixture
def google(db):
    client = MagicMock()
    return GoogleGmailService(client=client), client.users.return_value.messages.return_value


def test_google_send_calls_the_api(google, vendor):
    service, messages = google
    messages.send.return_value.execute.return_value = {"id": "g1", "threadId": "gt1"}
    log = service.send(to="ops@acme.example", subject="s", text="t", kind=EmailLog.Kind.INVITE,
                       vendor=vendor, thread_id="gt1")
    _, kwargs = messages.send.call_args
    assert kwargs["userId"] == "me" and kwargs["body"]["threadId"] == "gt1"
    assert decode_raw(kwargs["body"]["raw"])["To"] == "ops@acme.example"
    assert (log.status, log.gmail_message_id, log.gmail_thread_id) == ("sent", "g1", "gt1")


@pytest.mark.parametrize("exc", [http_error(403), OSError("network down")])
def test_google_errors_become_failed_logs(google, exc):
    service, messages = google
    messages.send.return_value.execute.side_effect = exc
    log = service.send(to="a@x.example", subject="s", text="t", kind=EmailLog.Kind.INVITE)
    assert log.status == "failed" and log.error


def test_google_refresh_failure_becomes_failed_log(google):
    from google.auth.exceptions import RefreshError

    service, messages = google
    messages.send.return_value.execute.side_effect = RefreshError("invalid_grant")
    log = service.send(to="a@x.example", subject="s", text="t", kind=EmailLog.Kind.INVITE)
    assert log.status == "failed" and "invalid_grant" in log.error


def test_google_lists_every_page(google):
    service, messages = google
    messages.list.return_value.execute.side_effect = [
        {"messages": [{"id": "a"}, {"id": "b"}], "nextPageToken": "p2"},
        {"messages": [{"id": "c"}]},
    ]
    assert service._list_message_ids("q") == ["a", "b", "c"]
    tokens = [call.kwargs["pageToken"] for call in messages.list.call_args_list]
    assert tokens == [None, "p2"]


def test_google_attachment_is_decoded(google):
    service, messages = google
    messages.attachments.return_value.get.return_value.execute.return_value = {"data": b64(b"\x00\xffpdf")}
    assert service.get_attachment("m1", "att-1") == b"\x00\xffpdf"


# --- gmail_check command -----------------------------------------------------------


def test_gmail_check_round_trip(settings, db, capsys, monkeypatch):
    stub = StubGmailService()
    stub.inbox["m1"] = gmail_payload("m1", attachments=[("PAN_test.pdf", "att-1", 4)])
    stub.attachments[("m1", "att-1")] = b"data"
    monkeypatch.setattr("onboarding.management.commands.gmail_check.get_gmail_service", lambda: stub)

    call_command("gmail_check", send_to="me@x.example", fetch=True)
    out = capsys.readouterr().out
    assert "Connected as onboarding@example.com" in out
    assert "Sent: EmailLog" in out
    assert "PAN_test.pdf: 4 bytes, sha256=" in out
    assert EmailLog.objects.get(direction="out").kind == EmailLog.Kind.TEST


def test_gmail_check_reports_failure(db, monkeypatch):
    stub = StubGmailService()
    stub.fail.update({"profile", "send"})
    monkeypatch.setattr("onboarding.management.commands.gmail_check.get_gmail_service", lambda: stub)
    with pytest.raises(CommandError):
        call_command("gmail_check", send_to="me@x.example")
    assert EmailLog.objects.get().status == "failed"
