from django.core.exceptions import ImproperlyConfigured
from django.core.mail.backends.base import BaseEmailBackend


class GmailServiceOnlyBackend(BaseEmailBackend):
    """Guard against Django's default SMTP backend.

    Render's free tier blocks SMTP, and every message must go through the Gmail
    service so it is logged in EmailLog. Anything that calls django.core.mail
    directly fails loudly instead of silently trying SMTP.
    """

    def send_messages(self, email_messages):
        raise ImproperlyConfigured(
            "Send email through onboarding.gmail.get_gmail_service(), not django.core.mail "
            "(SMTP is blocked)."
        )
