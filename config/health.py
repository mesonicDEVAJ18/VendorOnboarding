"""The full health check (`/health/`): every dependency the system has, one named check each.

`/healthz/` stays the cheap liveness probe Render and the daily-job cron call; this page runs
every check below. Database checks run in the request thread; network and subprocess probes
(Render's status page and this service's public URL, Gmail, OCR, the reference list sources) run in parallel threads, each given ``PROBE_TIMEOUT``
seconds. The report is cached for ``CACHE_SECONDS`` so reloads don't hammer Gmail or GitHub.

States: ``ok``, ``degraded`` (works, but something needs a look), ``down`` (not working) and
``off`` (deliberately not in use, e.g. the fake Gmail). The overall state is ``down`` only
when a critical check (the database, migrations) is down; anything else down or degraded
makes it ``degraded``.
"""

import io
import json
import os
import platform
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import asdict, dataclass, field
from datetime import timedelta
from pathlib import Path

import django
from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.db import connection

OK, DEGRADED, DOWN, OFF = "ok", "degraded", "down", "off"
STATE_LABELS = {OK: "OK", DEGRADED: "Degraded", DOWN: "Down", OFF: "Off"}
STATE_OUTCOME = {OK: "pass", DEGRADED: "warn", DOWN: "review", OFF: "na"}  # theme.css .outcome--*
STATE_RESULT = {OK: "approved", DEGRADED: "rejected", DOWN: "under_review"}  # theme.css .result--* tints

CACHE_KEY = "health:report"
CACHE_SECONDS = 30
PROBE_TIMEOUT = 8  # seconds a threaded probe may take
HEAD_TIMEOUT = 5  # seconds for one HTTP request to a list source
DB_LIMIT_BYTES = 1024 ** 3  # Render's free Postgres holds 1 GB
DB_WARN_SHARE = 0.8
DAILY_JOB_STALE = timedelta(hours=26)
INBOX_BACKLOG_STALE = timedelta(hours=1)
GMAIL_ERROR_WINDOW = timedelta(hours=24)
RENDER_STATUS_URL = "https://status.render.com/api/v2/summary.json"  # Statuspage's public API
RENDER_COMPONENTS = ("Web Services - Free Tier", "PostgreSQL", "Builds and Deploys")  # what this site uses
RENDER_MEMORY_BYTES = 512 * 1024 ** 2  # the free web service
RENDER_MEMORY_WARN = 0.85
RENDER_DB_LIFETIME = timedelta(days=30)  # Render's free Postgres expires 30 days after it is created
RENDER_DB_WARN = timedelta(days=7)
VENDOR_LANGUAGES = ("hi", "ta", "de")
TRANSLATION_PROBE = "Refresh"  # a vendor-facing string every catalogue translates
OCR_PROBE_TEXT = "VND 0042 HEALTH"

STARTED_AT = time.time()


@dataclass
class Check:
    key: str
    label: str
    state: str = OK
    summary: str = ""
    detail: dict = field(default_factory=dict)
    ms: int = 0
    critical: bool = False

    @property
    def state_label(self) -> str:
        return STATE_LABELS[self.state]

    @property
    def outcome(self) -> str:
        return STATE_OUTCOME[self.state]

    @property
    def detail_rows(self) -> list[tuple[str, str]]:
        """The detail as label/value pairs for the page (one level of nesting flattened)."""
        rows = []
        for key, value in self.detail.items():
            if isinstance(value, dict):
                rows += [(f"{key} · {inner}", _text(item)) for inner, item in value.items()] or [(key, "—")]
            else:
                rows.append((key, _text(value)))
        return [(label.replace("_", " "), value) for label, value in rows]


def _text(value) -> str:
    if value in (None, "", [], {}):
        return "—"
    if isinstance(value, list | tuple):
        return ", ".join(str(item) for item in value)
    if isinstance(value, dict):
        return ", ".join(f"{key}: {_text(item)}" for key, item in value.items())
    return str(value)


@dataclass
class Report:
    state: str
    checked_at: str
    facts: dict
    checks: list[Check]

    @property
    def state_label(self) -> str:
        return STATE_LABELS[self.state]

    @property
    def result(self) -> str:
        return STATE_RESULT[self.state]

    @property
    def counts(self) -> dict:
        found = {state: 0 for state in STATE_LABELS}
        for check in self.checks:
            found[check.state] += 1
        return found

    def public(self) -> dict:
        """What anyone may see: each dependency's state, nothing more."""
        return {"status": self.state, "checked_at": self.checked_at,
                "checks": {check.key: check.state for check in self.checks}}

    def full(self) -> dict:
        return {"status": self.state, "checked_at": self.checked_at, "facts": self.facts,
                "checks": {check.key: asdict(check) for check in self.checks}}


def _run(key: str, label: str, func, *, critical: bool = False) -> Check:
    """Run one check; an exception is that check down, never the page."""
    check = Check(key, label, critical=critical)
    started = time.perf_counter()
    try:
        func(check)
    except Exception as exc:  # noqa: BLE001 - any failure is the check's result
        check.state, check.summary = DOWN, f"{type(exc).__name__}: {exc}"
    check.ms = round((time.perf_counter() - started) * 1000)
    return check


def _worst(*states: str) -> str:
    order = (OK, OFF, DEGRADED, DOWN)
    return max(states, key=order.index)


def _ago(delta: timedelta) -> str:
    seconds = int(delta.total_seconds())
    if seconds < 90:
        return f"{seconds} s ago"
    if seconds < 90 * 60:
        return f"{seconds // 60} min ago"
    if seconds < 48 * 3600:
        return f"{seconds // 3600} h ago"
    return f"{seconds // 86400} days ago"


# --- Local checks (request thread) ----------------------------------------------------------


def check_database(check: Check):
    started = time.perf_counter()
    with connection.cursor() as cursor:
        cursor.execute("SELECT version(), pg_database_size(current_database())")
        version, size = cursor.fetchone()
    share = size / DB_LIMIT_BYTES
    check.detail = {"server": version.split(" on ")[0], "round_trip_ms": round((time.perf_counter() - started) * 1000),
                    "size_mb": round(size / 1024 ** 2, 1), "of_limit": f"{share:.0%} of 1 GB"}
    check.summary = f"Postgres answers; {check.detail['size_mb']} MB used ({share:.0%} of Render's 1 GB)."
    if share >= DB_WARN_SHARE:
        check.state = DEGRADED
    if on_render():
        _render_db_expiry(check)


def on_render() -> bool:
    return os.environ.get("RENDER", "").lower() == "true"


def _render_db_expiry(check: Check):
    """Render's free Postgres expires 30 days after it is created. Every start migrates, so the first
    migration applied dates the database (it is re-created by hand, then migrated on the next start)."""
    from onboarding import clock  # noqa: PLC0415

    with connection.cursor() as cursor:
        cursor.execute("SELECT min(applied) FROM django_migrations")
        (created,) = cursor.fetchone()
    if created is None:
        return
    expires = created + RENDER_DB_LIFETIME
    left = expires - clock.now()
    check.detail.update({"created": created.date().isoformat(), "free_tier_expires": expires.date().isoformat(),
                         "days_left": left.days})
    check.summary += f" Render's free database expires about {expires:%d %b} ({max(left.days, 0)} days)."
    if left <= RENDER_DB_WARN:
        check.state = _worst(check.state, DEGRADED)


def check_migrations(check: Check):
    from django.db.migrations.executor import MigrationExecutor  # noqa: PLC0415

    executor = MigrationExecutor(connection)
    plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
    pending = [f"{migration.app_label}.{migration.name}" for migration, _ in plan]
    check.detail = {"applied": len(executor.loader.applied_migrations), "pending": pending}
    if pending:
        check.state, check.summary = DOWN, f"{len(pending)} migration(s) not applied."
    else:
        check.summary = "Every migration is applied."


def check_cache(check: Check):
    key, value = "health:probe", str(time.time())
    cache.set(key, value, 10)
    got = cache.get(key)
    cache.delete(key)
    backend = settings.CACHES["default"]["BACKEND"].rsplit(".", 1)[-1]
    check.detail = {"backend": backend, "scope": "this process (daily lock, inbox throttles)"}
    if got != value:
        check.state, check.summary = DOWN, "The cache didn't return what was stored."
    else:
        check.summary = f"{backend} stores and returns values."


def check_settings(check: Check):
    problems = []
    if not settings.DEBUG and not settings.SITE_URL.startswith("https://"):
        problems.append("SITE_URL is not https")
    if os.environ.get("RENDER") and settings.DEBUG:
        problems.append("DEBUG is on in production")
    if not settings.DAILY_JOB_TOKEN:
        problems.append("DAILY_JOB_TOKEN is empty (/jobs/daily/ is off)")
    if not settings.GMAIL_SENDER:
        problems.append("GMAIL_SENDER is empty")
    if not settings.ALLOWED_HOSTS:
        problems.append("ALLOWED_HOSTS is empty")
    check.detail = {"debug": settings.DEBUG, "site_url": settings.SITE_URL, "problems": problems}
    if problems:
        check.state, check.summary = DEGRADED, "; ".join(problems) + "."
    else:
        check.summary = "Every setting the app needs is in place."


def check_static_files(check: Check):
    from django.contrib.staticfiles.storage import staticfiles_storage  # noqa: PLC0415

    url = staticfiles_storage.url("css/theme.css")
    check.detail = {"storage": type(staticfiles_storage._wrapped).__name__, "theme_css": url}
    check.summary = "Stylesheets, scripts and fonts resolve."


def locale_dir() -> Path:
    return Path(settings.LOCALE_PATHS[0])


def check_translations(check: Check):
    from django.utils import translation  # noqa: PLC0415

    missing, untranslated = [], []
    for lang in VENDOR_LANGUAGES:
        if not (locale_dir() / lang / "LC_MESSAGES" / "django.mo").is_file():
            missing.append(lang)
            continue
        with translation.override(lang):
            if translation.gettext(TRANSLATION_PROBE) == TRANSLATION_PROBE:
                untranslated.append(lang)
    check.detail = {"languages": [code for code, _ in settings.LANGUAGES], "missing_mo": missing,
                    "not_translating": untranslated}
    if missing or untranslated:
        check.state = DEGRADED
        check.summary = f"Catalogues missing or not loading: {', '.join(missing + untranslated)}."
    else:
        check.summary = f"Hindi, Tamil and German catalogues load ({len(VENDOR_LANGUAGES)} of {len(VENDOR_LANGUAGES)})."


def check_pdf_reader(check: Check):
    import pypdf  # noqa: PLC0415
    import pypdfium2  # noqa: PLC0415

    from onboarding.reader import read  # noqa: PLC0415
    from onboarding.samples import pdf_document  # noqa: PLC0415

    reading = read.read(pdf_document(["HEALTH CHECK PAN ABCDE1234F"]), "pdf")
    check.detail = {"pypdf": pypdf.__version__, "pypdfium2": getattr(pypdfium2, "V_PYPDFIUM2", "installed"),
                    "probe": reading.status, "source": reading.source}
    if reading.is_read and reading.source == read.TEXT_LAYER:
        check.summary = "A sample PDF's text layer reads."
    else:
        check.state, check.summary = DOWN, f"A sample PDF didn't read: {reading.reason or reading.status}."


def check_gmail_errors(check: Check):
    from onboarding import clock  # noqa: PLC0415
    from onboarding.models import EmailLog  # noqa: PLC0415

    failed = EmailLog.objects.filter(status=EmailLog.Status.FAILED, created_at__gte=clock.now() - GMAIL_ERROR_WINDOW)
    count = failed.count()
    latest = failed.order_by("-created_at", "-pk").first()
    check.detail = {"failed_24h": count, "latest_error": latest.error[:200] if latest else ""}
    if count:
        check.state, check.summary = DEGRADED, f"{count} Gmail call(s) failed in the last 24 h."
    else:
        check.summary = "No failed Gmail calls in the last 24 h."


def check_inbox_backlog(check: Check):
    from onboarding import clock  # noqa: PLC0415
    from onboarding.models import EmailLog  # noqa: PLC0415

    waiting = EmailLog.objects.filter(direction=EmailLog.Direction.IN, processed_at__isnull=True)
    oldest = waiting.order_by("created_at", "pk").first()
    check.detail = {"unprocessed": waiting.count()}
    if oldest is None:
        check.summary = "Every inbound email has been processed."
        return
    age = clock.now() - oldest.created_at
    check.detail["oldest"] = _ago(age)
    check.summary = f"{check.detail['unprocessed']} inbound email(s) waiting; oldest {_ago(age)}."
    if age > INBOX_BACKLOG_STALE:
        check.state = DEGRADED


def check_reference_lists(check: Check):
    from onboarding import reference  # noqa: PLC0415

    lists, problems = {}, []
    for item in reference.status():
        lists[item.kind] = {
            "version": item.version.label if item.version else None,
            "rows": item.version.rows if item.version else 0,
            "checked_at": item.version.checked_at.isoformat() if item.version else None,
            "overdue": item.overdue,
            "last_failure": (item.last_failure.after or {}).get("error", "") if item.last_failure else "",
        }
        if item.version is None:
            problems.append(f"{item.name} missing")
        elif item.overdue:
            problems.append(f"{item.name} overdue")
        elif item.last_failure:
            problems.append(f"{item.name} last refresh failed")
    check.detail = lists
    if problems:
        check.state, check.summary = DEGRADED, "; ".join(problems) + "."
    else:
        check.summary = f"{len(lists)} lists imported and checked within {settings.REFERENCE_LIST_OVERDUE.days} days."


def check_daily_job(check: Check):
    from onboarding import clock, daily  # noqa: PLC0415
    from onboarding.models import AuditEvent  # noqa: PLC0415

    if not settings.DAILY_JOB_TOKEN:
        check.state, check.summary = OFF, "DAILY_JOB_TOKEN is empty: no outside trigger."
    last = AuditEvent.objects.filter(action="job.daily_ran").order_by("-created_at", "-pk").first()
    running = cache.get(daily.LOCK_KEY)
    check.detail = {"running_since": running, "last_run": last.created_at.isoformat() if last else None,
                    "errors": (last.after or {}).get("errors", {}) if last else {}}
    if check.state == OFF:
        return
    if last is None:
        check.state, check.summary = DEGRADED, "The daily job has never run."
        return
    age = clock.now() - last.created_at
    errors = check.detail["errors"]
    check.summary = f"Last run {_ago(age)}" + (f" with errors in {', '.join(errors)}." if errors else ", every step ok.")
    if errors or age > DAILY_JOB_STALE:
        check.state = DEGRADED
        if age > DAILY_JOB_STALE:
            check.summary = f"Last run {_ago(age)}: more than a day ago."


def check_team(check: Check):
    from django.db.models import Q  # noqa: PLC0415

    from accounts.models import User  # noqa: PLC0415

    active = User.objects.filter(is_active=True)
    admins = active.filter(Q(role=User.Role.ADMIN) | Q(is_superuser=True)).count()
    reviewers = active.filter(role=User.Role.REVIEWER, is_superuser=False).count()
    check.detail = {"active_admins": admins, "active_reviewers": reviewers}
    if not admins:
        check.state, check.summary = DOWN, "No active admin: nobody can invite vendors or manage the team."
    elif not reviewers:
        check.state = DEGRADED
        check.summary = f"{admins} admin(s), no reviewer: review alerts go to admins."
    else:
        check.summary = f"{admins} admin(s) and {reviewers} reviewer(s) active."


# --- Probes (threads: network and subprocesses, no database) --------------------------------


def _head(url: str, timeout: float = HEAD_TIMEOUT, *, follow: bool = True):
    """One HEAD request: (status, Location header). Redirects come back unfollowed when asked."""
    from onboarding.reference import sources  # noqa: PLC0415

    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": sources.USER_AGENT})
    opener = urllib.request.build_opener() if follow else urllib.request.build_opener(sources._NoRedirect)
    try:
        with opener.open(request, timeout=timeout) as response:  # noqa: S310 (fixed https URLs)
            return response.status, response.headers.get("Location") or ""
    except urllib.error.HTTPError as answer:
        return answer.code, answer.headers.get("Location") or ""


def _get_json(url: str, timeout: float = HEAD_TIMEOUT) -> dict:
    from onboarding.reference import sources  # noqa: PLC0415

    request = urllib.request.Request(url, headers={"User-Agent": sources.USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (fixed https URLs)
        return json.load(response)


def probe_render_platform(check: Check):
    """Render's own status page, for the region this service runs in and the parts it uses."""
    data = _get_json(RENDER_STATUS_URL)
    region = settings.RENDER_REGION
    components = data.get("components", [])
    group = next((c for c in components if c.get("group") and c["name"].lower() == region.lower()), None)
    used = {c["name"]: c["status"] for c in components
            if group and c.get("group_id") == group["id"] and c["name"] in RENDER_COMPONENTS}
    incidents = [i["name"] for i in data.get("incidents", []) if i.get("status") != "resolved"]
    check.detail = {"region": region, "overall": data.get("status", {}).get("description", ""),
                    "components": used or "region not found", "incidents": incidents}
    broken = {name: status for name, status in used.items() if status != "operational"}
    if group is None:
        check.state, check.summary = DEGRADED, f"Render's status page has no region named {region}."
    elif any(status == "major_outage" for status in broken.values()):
        check.state = DOWN
        check.summary = "Render reports an outage: " + ", ".join(f"{n} {s.replace('_', ' ')}" for n, s in broken.items()) + "."
    elif broken or incidents:
        check.state = DEGRADED
        found = [f"{n} {s.replace('_', ' ')}" for n, s in broken.items()] + incidents
        check.summary = "Render reports: " + "; ".join(found) + "."
    else:
        check.summary = f"Render {region}: {', '.join(used)} operational."


def _memory() -> tuple[int | None, int | None]:
    """(used, limit) in bytes: the container's cgroup when there is one, else this process's RSS."""
    for current, limit in (("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory.max"),
                           ("/sys/fs/cgroup/memory/memory.usage_in_bytes", "/sys/fs/cgroup/memory/memory.limit_in_bytes")):
        try:
            used = int(Path(current).read_text().strip())
        except (OSError, ValueError):
            continue
        try:
            cap = int(Path(limit).read_text().strip())
        except (OSError, ValueError):
            cap = None
        return used, cap if cap and cap < 1 << 50 else None
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024, None
    except OSError:
        pass
    return None, None


def probe_render_service(check: Check):
    """This instance on Render: what is deployed, memory against the free tier's 512 MB, and the
    public URL answering through Render's edge (TLS and routing)."""
    if not on_render():
        check.state, check.summary = OFF, "Not running on Render."
        return
    used, limit = _memory()
    limit = limit or RENDER_MEMORY_BYTES
    check.detail = {
        "service": os.environ.get("RENDER_SERVICE_NAME", ""),
        "instance": os.environ.get("RENDER_INSTANCE_ID", ""),
        "commit": os.environ.get("RENDER_GIT_COMMIT", "")[:12],
        "branch": os.environ.get("RENDER_GIT_BRANCH", ""),
        "hostname": os.environ.get("RENDER_EXTERNAL_HOSTNAME", ""),
        "memory": f"{used / 1024 ** 2:.0f} of {limit / 1024 ** 2:.0f} MB" if used else "unknown",
    }
    problems = []
    if used and used / limit >= RENDER_MEMORY_WARN:
        problems.append(f"memory at {used / limit:.0%}")
    status, _ = _head(settings.SITE_URL.rstrip("/") + "/healthz/")
    check.detail["public_url"] = f"HTTP {status}"
    if status != 200:
        check.state, check.summary = DOWN, f"{settings.SITE_URL} answered HTTP {status} through Render."
        return
    if problems:
        check.state, check.summary = DEGRADED, "Render service: " + "; ".join(problems) + "."
    else:
        check.summary = f"Serving {check.detail['commit'] or 'this build'} at {settings.SITE_URL}; memory {check.detail['memory']}."


def probe_gmail(check: Check):
    from onboarding.gmail import GmailError, get_gmail_service  # noqa: PLC0415

    service = get_gmail_service()
    backend = type(service).__name__
    fake = "Fake" in backend
    check.detail = {"backend": backend, "sender": settings.GMAIL_SENDER}
    try:
        address = service.profile()
    except ImproperlyConfigured as exc:
        check.state, check.summary = DOWN, str(exc)
        return
    except GmailError as exc:
        check.state, check.summary = DOWN, f"Gmail didn't answer: {exc}"
        return
    check.detail["mailbox"] = address
    if fake:
        check.state, check.summary = OFF, "Fake Gmail in use: no email leaves this machine."
    elif settings.GMAIL_SENDER and address.lower() != settings.GMAIL_SENDER.lower():
        check.state, check.summary = DEGRADED, "Connected, but the mailbox isn't GMAIL_SENDER."
    else:
        check.summary = "Connected to the Gmail API (send and read)."


def _ocr_image() -> bytes:
    from PIL import Image, ImageDraw, ImageFont  # noqa: PLC0415

    image = Image.new("L", (900, 160), 255)
    try:
        font = ImageFont.load_default(size=64)
    except TypeError:  # Pillow < 10.1
        font = ImageFont.load_default()
    ImageDraw.Draw(image).text((30, 40), OCR_PROBE_TEXT, fill=0, font=font)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def probe_ocr(check: Check):
    from onboarding.reader import ocr  # noqa: PLC0415

    if not ocr.available():
        check.state = DEGRADED
        check.summary = "Tesseract isn't installed: scans and photos are not read (PDF text layers still are)."
        return
    check.detail = {"engine": ocr.version(), "command": ocr.command()}
    text, _ = ocr.read_text(_ocr_image(), "png")
    words = text.split()
    check.detail["read"] = " ".join(words)[:60]
    if "HEALTH" in text.upper():
        check.summary = f"{check.detail['engine']} reads a sample image."
    else:
        check.state, check.summary = DEGRADED, "Tesseract runs but didn't read the sample image."


def probe_ofac_source(check: Check):
    from onboarding.reference import sources  # noqa: PLC0415

    status, _ = _head(sources.SDN_URL)
    check.detail = {"url": sources.SDN_URL, "http_status": status}
    if 200 <= status < 400:
        check.summary = "The US Treasury's SDN list answers."
    else:
        check.state, check.summary = DOWN, f"The US Treasury answered HTTP {status}."


def probe_ifsc_source(check: Check):
    from onboarding.reference import sources  # noqa: PLC0415

    status, location = _head(sources.IFSC_LATEST, follow=False)
    tag = location.rsplit("/releases/tag/", 1)[1].strip("/") if "/releases/tag/" in location else ""
    in_use = check.detail.get("in_use")  # set by report() from the database before the thread runs
    check.detail.update({"url": sources.IFSC_LATEST, "http_status": status, "latest": tag})
    if not tag:
        check.state, check.summary = DOWN, f"GitHub didn't point to the latest IFSC release (HTTP {status})."
    elif in_use and in_use != tag:
        check.state, check.summary = DEGRADED, f"Release {tag} is out; {in_use} is in use until the daily job imports it."
    else:
        check.summary = f"Razorpay's IFSC releases answer; latest {tag}."


LOCAL = (
    ("database", "Database (Postgres)", check_database, True),
    ("migrations", "Migrations", check_migrations, True),
    ("cache", "Cache", check_cache, False),
    ("settings", "Settings", check_settings, False),
    ("static_files", "Static files", check_static_files, False),
    ("translations", "Translations", check_translations, False),
    ("pdf_reader", "PDF reader (pypdf)", check_pdf_reader, False),
    ("gmail_errors", "Gmail errors (24 h)", check_gmail_errors, False),
    ("inbox_backlog", "Inbox backlog", check_inbox_backlog, False),
    ("reference_lists", "Reference lists", check_reference_lists, False),
    ("daily_job", "Daily job", check_daily_job, False),
    ("team", "Team accounts", check_team, False),
)

PROBES = (
    ("gmail", "Gmail API", probe_gmail),
    ("ocr", "OCR (Tesseract)", probe_ocr),
    ("ofac_source", "OFAC SDN source (US Treasury)", probe_ofac_source),
    ("ifsc_source", "RBI IFSC source (GitHub)", probe_ifsc_source),
    ("render_platform", "Render platform status", probe_render_platform),
    ("render_service", "Render web service", probe_render_service),
)

ORDER = ("render_service", "render_platform", "database", "migrations", "cache", "settings", "static_files", "gmail", "gmail_errors", "inbox_backlog",
         "ocr", "pdf_reader", "translations", "reference_lists", "ofac_source", "ifsc_source", "daily_job", "team")


def _ifsc_in_use() -> str:
    from onboarding import reference  # noqa: PLC0415
    from onboarding.models import ReferenceList  # noqa: PLC0415

    version = reference.current(ReferenceList.Kind.IFSC)
    return version.source_version if version else ""


def build() -> Report:
    from onboarding import clock  # noqa: PLC0415

    checks = {}
    in_use = ""
    try:
        in_use = _ifsc_in_use()
    except Exception:  # noqa: BLE001 - the database check reports it
        pass
    pool = ThreadPoolExecutor(max_workers=len(PROBES), thread_name_prefix="health")
    futures = {}
    for key, label, func in PROBES:
        def task(func=func, key=key, label=label):
            def run(check):
                if key == "ifsc_source":
                    check.detail["in_use"] = in_use
                func(check)
            return _run(key, label, run)
        futures[key] = (label, pool.submit(task))
    for key, label, func, critical in LOCAL:
        checks[key] = _run(key, label, func, critical=critical)
    deadline = time.monotonic() + PROBE_TIMEOUT
    for key, (label, future) in futures.items():
        try:
            checks[key] = future.result(timeout=max(0.0, deadline - time.monotonic()))
        except FutureTimeout:
            checks[key] = Check(key, label, DOWN, f"Timed out after {PROBE_TIMEOUT} s.", ms=PROBE_TIMEOUT * 1000)
    pool.shutdown(wait=False, cancel_futures=True)

    ordered = [checks[key] for key in ORDER]
    if any(check.critical and check.state == DOWN for check in ordered):
        overall = DOWN
    elif any(check.state in (DOWN, DEGRADED) for check in ordered):
        overall = DEGRADED
    else:
        overall = OK
    facts = {
        "rules_version": settings.RULES_VERSION,
        "python": platform.python_version(),
        "django": django.get_version(),
        "uptime": _ago(timedelta(seconds=time.time() - STARTED_AT)).removesuffix(" ago"),
        "platform": sys.platform,
    }
    return Report(overall, clock.now().isoformat(timespec="seconds"), facts, ordered)


def report(*, fresh: bool = False) -> Report:
    """The health report, cached for CACHE_SECONDS (``fresh`` runs every check again)."""
    if not fresh:
        cached = cache.get(CACHE_KEY)
        if cached is not None:
            return cached
    found = build()
    cache.set(CACHE_KEY, found, CACHE_SECONDS)
    return found
