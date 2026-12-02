"""One-time Gmail OAuth consent, run locally by a person (it opens a browser).

Saves GMAIL_REFRESH_TOKEN into .env without printing it. Use --print to show it
once for pasting into Render's environment variables.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from dotenv import set_key

from onboarding.gmail.google import SCOPES, TOKEN_URI

# The OAuth client is a Web application with http://localhost:8080/ as its redirect URI.
REDIRECT_PORT = 8080


class Command(BaseCommand):
    help = "Authorise the Gmail account in a browser and save GMAIL_REFRESH_TOKEN to .env."

    def add_arguments(self, parser):
        parser.add_argument(
            "--print", action="store_true", dest="print_token",
            help="Also print the refresh token (to paste into Render's env vars).",
        )
        parser.add_argument("--port", type=int, default=REDIRECT_PORT,
                            help=f"Local redirect port (default {REDIRECT_PORT}, as registered on the web client).")

    def handle(self, *args, print_token=False, port=REDIRECT_PORT, **options):
        try:
            from google_auth_oauthlib.flow import InstalledAppFlow
        except ImportError as exc:
            raise CommandError("google-auth-oauthlib is missing. Run `uv sync` (it is a dev dependency).") from exc

        if not (settings.GMAIL_CLIENT_ID and settings.GMAIL_CLIENT_SECRET):
            raise CommandError("Set GMAIL_CLIENT_ID and GMAIL_CLIENT_SECRET in .env first (OAuth client type: Web application, redirect URI http://localhost:8080/).")
        env_path = settings.BASE_DIR / ".env"
        if not env_path.exists():
            raise CommandError(f"{env_path} does not exist. Copy .env.example to .env first.")

        flow = InstalledAppFlow.from_client_config(
            {"installed": {
                "client_id": settings.GMAIL_CLIENT_ID,
                "client_secret": settings.GMAIL_CLIENT_SECRET,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": TOKEN_URI,
                "redirect_uris": [f"http://localhost:{port}/"],
            }},
            SCOPES,
        )
        self.stdout.write("Opening the browser for Google consent. Sign in as the onboarding Gmail account.")
        credentials = flow.run_local_server(port=port, access_type="offline", prompt="consent")
        if not credentials.refresh_token:
            raise CommandError("Google returned no refresh token. Revoke the app's access and try again.")

        set_key(str(env_path), "GMAIL_REFRESH_TOKEN", credentials.refresh_token, quote_mode="never")
        self.stdout.write(self.style.SUCCESS("Saved GMAIL_REFRESH_TOKEN to .env."))
        if print_token:
            self.stdout.write(f"GMAIL_REFRESH_TOKEN={credentials.refresh_token}")
        self.stdout.write(
            "Check the OAuth app is published to 'In production': in 'Testing' the token expires in 7 days.\n"
            "Next: uv run python manage.py gmail_check"
        )
