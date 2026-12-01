"""Run the daily job once (issue 5.2): sender holds, inbox, reminders, auto-close, renewals.

    uv run python manage.py daily_job
    uv run python manage.py daily_job --at 2026-12-20T09:00   # as if it were that time

``--at`` freezes the clock for the run, so a demo or a local check can jump ahead.
Everything the run writes carries that time; don't use it on the live site.
"""

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from onboarding import clock, daily


def parse_at(value: str):
    """An ISO date (09:00 that day) or date-time; naive values are in the site's time zone."""
    value = value.strip()
    try:
        day = parse_date(value) if len(value) == 10 else None
        when = parse_datetime(f"{day.isoformat()}T09:00") if day else parse_datetime(value)
    except ValueError:  # well formed but not a real date, e.g. 2027-02-30
        when = None
    if when is None:
        raise CommandError(f"--at needs an ISO date or date-time, got {value!r}.")
    return timezone.make_aware(when) if timezone.is_naive(when) else when


class Command(BaseCommand):
    help = "Run the daily job: expire sender holds, read the inbox, send reminders and renewals, auto-close."

    def add_arguments(self, parser):
        parser.add_argument("--at", help="Run as if it were this time (ISO, e.g. 2026-12-20 or 2026-12-20T09:00).")

    def handle(self, *args, at=None, **options):
        if at:
            with clock.at(parse_at(at)) as when:
                self.stdout.write(f"Running as of {timezone.localtime(when):%Y-%m-%d %H:%M %Z}.")
                result = daily.run()
        else:
            result = daily.run()
        if result.skipped:
            self.stdout.write("Another daily job is still running; nothing done.")
            return
        for name, counts in result.steps.items():
            detail = ", ".join(f"{key} {value}" for key, value in counts.items()) or "done"
            self.stdout.write(f"{name}: {detail}")
        for name, error in result.errors.items():
            self.stderr.write(self.style.ERROR(f"{name} failed: {error}"))
        if result.errors:
            raise SystemExit(1)
