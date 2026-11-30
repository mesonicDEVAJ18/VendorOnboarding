"""Live check of the Gmail service. Prints addresses, IDs and hashes, never secrets."""

import hashlib

from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError

from onboarding.gmail import GmailError, get_gmail_service
from onboarding.models import EmailLog

TEST_SUBJECT = "[VND-TEST] Gmail service check"
TEST_TEXT = (
    "This is a check of the Vendor Onboarding Gmail service.\n\n"
    "Reply to this email from a different address with a file named PAN_test.pdf attached, "
    "then run: uv run python manage.py gmail_check --fetch\n"
)


class Command(BaseCommand):
    help = "Check the Gmail connection; optionally send a test email and read the inbox."

    def add_arguments(self, parser):
        parser.add_argument("--send-to", metavar="ADDRESS", help="Send one test email to this address.")
        parser.add_argument("--fetch", action="store_true", help="Read new inbox messages and download their attachments.")
        parser.add_argument("--query", help="Gmail search query for --fetch (default: settings.GMAIL_INBOX_QUERY).")

    def handle(self, *args, send_to=None, fetch=False, query=None, **options):
        service = get_gmail_service()
        failed = False

        try:
            self.stdout.write(f"Connected as {service.profile()} ({type(service).__name__}).")
        except ImproperlyConfigured as exc:
            raise CommandError(str(exc)) from exc
        except GmailError as exc:
            failed = True
            self.stderr.write(f"Connection failed: {exc}")

        if send_to:
            log = service.send(to=send_to, subject=TEST_SUBJECT, text=TEST_TEXT, kind=EmailLog.Kind.TEST)
            if log.status == EmailLog.Status.SENT:
                self.stdout.write(
                    f"Sent: EmailLog #{log.pk} status={log.status} "
                    f"message={log.gmail_message_id} thread={log.gmail_thread_id}"
                )
            else:
                failed = True
                self.stderr.write(f"Send failed: EmailLog #{log.pk} status={log.status} error={log.error}")

        if fetch:
            try:
                messages = service.fetch_inbox(query)
            except GmailError as exc:
                raise CommandError(f"Reading the inbox failed: {exc}") from exc
            if not messages:
                self.stdout.write("No new messages.")
            for message in messages:
                self.stdout.write(
                    f"Received: EmailLog #{message.email_log.pk} from={message.from_address} "
                    f"subject={message.subject!r} attachments={len(message.attachments)}"
                )
                for attachment in message.attachments:
                    try:
                        data = service.get_attachment(
                            message.message_id, attachment.attachment_id, filename=attachment.filename,
                        )
                    except GmailError as exc:
                        failed = True
                        self.stderr.write(f"  {attachment.filename}: download failed: {exc}")
                        continue
                    self.stdout.write(
                        f"  {attachment.filename}: {len(data)} bytes, sha256={hashlib.sha256(data).hexdigest()}"
                    )

        if failed:
            raise CommandError("Gmail check failed (see above).")
        self.stdout.write(self.style.SUCCESS("Gmail check passed."))
