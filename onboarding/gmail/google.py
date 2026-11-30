"""The real backend: the Gmail API over HTTPS (Render's free tier blocks SMTP).

Credentials come from settings (GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET,
GMAIL_REFRESH_TOKEN). They are checked on first use, not at import, so the app
and the tests run without Gmail configured. Get the refresh token once with
``manage.py gmail_authorize``.
"""

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .base import GmailError, GmailService
from .message import b64url_decode

SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
]
TOKEN_URI = "https://oauth2.googleapis.com/token"
CREDENTIAL_SETTINGS = ("GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET", "GMAIL_REFRESH_TOKEN")


def build_client():
    """A Gmail API client authorised by the stored refresh token."""
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    missing = [name for name in CREDENTIAL_SETTINGS if not getattr(settings, name, "")]
    if missing:
        raise ImproperlyConfigured(
            f"Gmail is not configured: set {', '.join(missing)} in .env (see .env.example)."
        )
    credentials = Credentials(
        token=None,
        refresh_token=settings.GMAIL_REFRESH_TOKEN,
        client_id=settings.GMAIL_CLIENT_ID,
        client_secret=settings.GMAIL_CLIENT_SECRET,
        token_uri=TOKEN_URI,
        scopes=SCOPES,
    )
    return build("gmail", "v1", credentials=credentials, cache_discovery=False)


class GoogleGmailService(GmailService):
    def __init__(self, client=None, **kwargs):
        super().__init__(**kwargs)
        self._client = client

    @property
    def client(self):
        if self._client is None:
            self._client = build_client()
        return self._client

    def _messages(self):
        return self.client.users().messages()

    def _send_raw(self, raw, thread_id):
        body = {"raw": raw}
        if thread_id:
            body["threadId"] = thread_id
        return self._execute(self._messages().send(userId="me", body=body))

    def _list_message_ids(self, query):
        ids, page_token = [], None
        while True:
            response = self._execute(self._messages().list(
                userId="me", q=query, pageToken=page_token, maxResults=100,
            ))
            ids.extend(m["id"] for m in response.get("messages", []))
            page_token = response.get("nextPageToken")
            if not page_token:
                return ids

    def _get_message(self, message_id):
        return self._execute(self._messages().get(userId="me", id=message_id, format="full"))

    def _get_attachment_data(self, message_id, attachment_id):
        response = self._execute(self._messages().attachments().get(
            userId="me", messageId=message_id, id=attachment_id,
        ))
        return b64url_decode(response["data"])

    def _get_profile(self):
        return self._execute(self.client.users().getProfile(userId="me"))

    @staticmethod
    def _execute(request):
        """Run an API request, retrying 5xx and 429 twice; map failures to GmailError."""
        from google.auth.exceptions import GoogleAuthError, TransportError
        from googleapiclient.errors import HttpError

        try:
            return request.execute(num_retries=2)
        except (HttpError, GoogleAuthError, TransportError, OSError) as exc:
            raise GmailError(f"{type(exc).__name__}: {exc}") from exc
