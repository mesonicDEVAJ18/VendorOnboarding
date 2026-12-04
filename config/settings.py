"""
Django settings for the Vendor Onboarding project.

Every environment-specific value comes from the process environment. Locally
that is the gitignored `.env` file; on Render it is the service's env vars.
See `.env.example` for the full list of keys.
"""

import os
from datetime import timedelta
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


def env_required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ImproperlyConfigured(
            f"Environment variable {name} is not set. Add it to .env (see .env.example)."
        )
    return value


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str) -> list[str]:
    return [item.strip() for item in os.environ.get(name, "").split(",") if item.strip()]


# --- Core -------------------------------------------------------------------

SECRET_KEY = env_required("SECRET_KEY")
DEBUG = env_bool("DEBUG", default=False)

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

# Render sets this on every web service.
RENDER_EXTERNAL_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
# The Render region the service runs in (render.yaml), for the health check's platform status.
RENDER_REGION = os.environ.get("RENDER_REGION", "Singapore")
if RENDER_EXTERNAL_HOSTNAME:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)
    CSRF_TRUSTED_ORIGINS.append(f"https://{RENDER_EXTERNAL_HOSTNAME}")

# Absolute base for links in emails (vendor links, set-password links). Emails can be
# sent outside a request (the daily job), so links never come from the request's host.
SITE_URL = (
    os.environ.get("SITE_URL", "").strip()
    or (f"https://{RENDER_EXTERNAL_HOSTNAME}" if RENDER_EXTERNAL_HOSTNAME else "http://localhost:8000")
).rstrip("/")


# --- Applications -----------------------------------------------------------

INSTALLED_APPS = [
    "config.apps.AdminConfig",  # django.contrib.admin, admins only (#98)
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_countries",
    "accounts",
    "onboarding",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# --- Database ---------------------------------------------------------------
# Postgres only, in every environment, so dev and tests match production.

DATABASES = {
    "default": dj_database_url.parse(
        env_required("DATABASE_URL"),
        conn_max_age=600,
        conn_health_checks=True,
    )
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# --- Auth -------------------------------------------------------------------

AUTH_USER_MODEL = "accounts.User"

# Team members log in by email. Permissions come only from the role map
# (accounts/roles.py); Django's groups and per-user permissions are ignored.
AUTHENTICATION_BACKENDS = ["accounts.backends.RoleBackend"]

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"  # the tracker
LOGOUT_REDIRECT_URL = "login"

# Set-password links (team invites and resets) work once and expire after 3 days.
PASSWORD_RESET_TIMEOUT = 3 * 24 * 60 * 60

# Demo logins (accounts/demo.py): a non-superuser admin and a reviewer, shown on the public home
# page while this is on. The seed creates them (passwords derived from SECRET_KEY) and
# deactivates them when it is off. The break-glass admin is never shown.
DEMO_LOGINS = env_bool("DEMO_LOGINS", default=False)

# Vendor links (onboarding/access.py): form and correction links are single-use,
# status links reusable; every link expires after this long.
VENDOR_LINK_TTL = timedelta(days=5)

# Documents from an address that wasn't invited are held (issue 4.4). Without an answer
# from the invited address within this long, the hold expires and the onboarding goes
# to review. Same as the link in the confirmation email.
SENDER_CONFIRM_TTL = VENDOR_LINK_TTL

# Attachments (issue 11.1): PDF, JPEG or PNG by their bytes, not empty and at most this size.
DOCUMENT_MAX_BYTES = int(os.environ.get("DOCUMENT_MAX_BYTES") or 10 * 1024 * 1024)

# OCR for scans and photos (issue 11.3): the local Tesseract binary (pinned in the Docker image),
# at most OCR_MAX_PAGES pages a file, each downscaled to OCR_MAX_SIDE px, OCR_TIMEOUT seconds a file.
TESSERACT_CMD = os.environ.get("TESSERACT_CMD", "").strip() or "tesseract"
OCR_TIMEOUT = int(os.environ.get("OCR_TIMEOUT") or 20)
OCR_MAX_PAGES = int(os.environ.get("OCR_MAX_PAGES") or 3)
OCR_MAX_SIDE = int(os.environ.get("OCR_MAX_SIDE") or 2000)

# Silent pending vendors (issue 5.3): one reminder after REMINDER_AFTER, with fresh links
# (the old ones expire then), a final warning FINAL_WARNING_BEFORE the close (day 12, issue 7.2)
# and auto-close after AUTO_CLOSE_AFTER.
REMINDER_AFTER = timedelta(days=5)
AUTO_CLOSE_AFTER = timedelta(days=14)
FINAL_WARNING_BEFORE = timedelta(days=2)

# Reference lists (issue #88): the daily job checks each source once a day. A list whose last
# good check is older than this shows as overdue on the analytics page.
REFERENCE_LIST_OVERDUE = timedelta(days=2)

# The daily job (issue 5.2) runs from a GitHub Actions schedule that POSTs to /jobs/daily/
# with this bearer token. Empty turns the endpoint off; `manage.py daily_job` always works.
DAILY_JOB_TOKEN = os.environ.get("DAILY_JOB_TOKEN", "").strip()

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# --- Internationalisation ---------------------------------------------------
# Vendor pages and emails use the vendor's language (Vendor.language, set on the invite,
# switchable from the vendor's header). The team UI and the admin are always English:
# there is deliberately no LocaleMiddleware, so a browser's Accept-Language picks nothing.
# Vendor views run under onboarding.access.in_vendor_language(); emails under
# translation.override(vendor.language).

LANGUAGE_CODE = "en"
# Languages a vendor can be invited in (decided in 6.1). English names: the invite form is team UI;
# the vendor's switcher shows each one's own name.
LANGUAGES = [("en", "English"), ("hi", "Hindi"), ("ta", "Tamil"), ("de", "German")]
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True


# --- Static files -----------------------------------------------------------

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [d for d in [BASE_DIR / "static"] if d.exists()]

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}


# --- Email ------------------------------------------------------------------
# Render's free tier blocks SMTP, so all email goes through the Gmail API
# service (onboarding.gmail). Django's default backend is SMTP; replace it with a
# guard that raises if anything bypasses the Gmail service. Never configure SMTP.

EMAIL_BACKEND = "config.email.GmailServiceOnlyBackend"

# Backend class for onboarding.gmail.get_gmail_service(); swap for a fake locally.
GMAIL_SERVICE = os.environ.get("GMAIL_SERVICE", "").strip() or "onboarding.gmail.google.GoogleGmailService"
# OAuth "Web application" client (redirect http://localhost:8080/); the refresh token comes from
# `manage.py gmail_authorize`.
# Optional at import so dev and tests run without Gmail; checked on first use.
GMAIL_CLIENT_ID = os.environ.get("GMAIL_CLIENT_ID", "").strip()
GMAIL_CLIENT_SECRET = os.environ.get("GMAIL_CLIENT_SECRET", "").strip()
GMAIL_REFRESH_TOKEN = os.environ.get("GMAIL_REFRESH_TOKEN", "").strip()
GMAIL_SENDER = os.environ.get("GMAIL_SENDER", "").strip()
GMAIL_SENDER_NAME = os.environ.get("GMAIL_SENDER_NAME", "").strip() or "Vendor Onboarding"
# Only onboarding mail: replies carry the vendor reference (VND-0042) in the subject.
GMAIL_INBOX_QUERY = (
    os.environ.get("GMAIL_INBOX_QUERY", "").strip() or "in:inbox -from:me subject:VND newer_than:30d"
)


# --- Logging ----------------------------------------------------------------
# Warnings and errors to the console, so Render's log shows them: without this, Django sends a
# request's traceback only to ADMINS by email (DEBUG off), and nothing reaches the log (#16).

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
}


# --- Rules version (#95) ----------------------------------------------------
# The code commit every verification run records, so a run traces to the rules that produced it.
# Render sets RENDER_GIT_COMMIT; locally it is the checked-out commit (+"-dirty" with uncommitted
# changes). The Docker image has no .git, so without the env var it is "unknown".


def _rules_version() -> str:
    commit = os.environ.get("RENDER_GIT_COMMIT", "").strip()
    if commit:
        return commit[:12]
    import subprocess  # noqa: PLC0415

    try:
        def git(*args):
            return subprocess.run(["git", *args], cwd=BASE_DIR, capture_output=True, text=True, timeout=5,
                                  check=True).stdout.strip()

        head = git("rev-parse", "--short=12", "HEAD")
        dirty = git("status", "--porcelain", "--untracked-files=no")
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return f"{head}-dirty" if dirty else head


RULES_VERSION = _rules_version()


# --- Production hardening ---------------------------------------------------

if not DEBUG:
    # SECURE_SSL_REDIRECT=False is for running the production image over plain http (the local
    # docker-compose stack): it also turns off secure-only cookies, which would stop login, and HSTS.
    HTTPS = env_bool("SECURE_SSL_REDIRECT", default=True)
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = HTTPS
    SESSION_COOKIE_SECURE = HTTPS
    CSRF_COOKIE_SECURE = HTTPS
    SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS") or 3600) if HTTPS else 0
    SECURE_HSTS_INCLUDE_SUBDOMAINS = HTTPS  # <site>.onrender.com has no plain-http subdomains
    # No HSTS preload: it commits the host to browsers' preload lists for a year (max-age ≥ 1 year).
    SILENCED_SYSTEM_CHECKS = ["security.W021"]
    SECURE_CONTENT_TYPE_NOSNIFF = True
