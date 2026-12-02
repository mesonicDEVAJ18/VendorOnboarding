"""The daily job (issue 5.2, design.pdf §7 Flow 5): one run a day does every follow-up.

    result = daily.run()          # manage.py daily_job, or POST /jobs/daily/ from the cron

Each step runs in turn. A step that fails is reported (and logged) without stopping the
ones after it. Every step is idempotent: running the job twice in a day sends nothing
twice, so a retried cron call is harmless. Time comes from ``clock.now()``, so tests and
``daily_job --at`` can run it as of any day. One ``job.daily_ran`` audit event records
what each step did.

Steps, in order:
- ``lists``: refresh the reference lists (OFAC, RBI IFSC) whose source changed, so the
  day's runs read the new versions (#88).
- ``holds``: sender holds with no answer in time expire, and the onboarding goes to review (4.4).
- ``inbox``: read new mail, as ``process_inbox`` does (2.5).
- ``auto_close``: pending vendors silent for 14+ days are closed (5.3).
- ``final_warnings``: pending vendors silent for 12+ days get one final warning naming the
  closing date (7.2).
- ``reminders``: pending vendors silent for 5 to 11 days get one reminder per silence (5.3).
- ``renewals``: approved vendors' dated documents: notices at 30 and 7 days, and the checks
  run on the expiry date if the renewal isn't done (5.4).
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime

from django.core.cache import cache
from django.db import transaction

from . import clock, followup, holds, intake, reference, renewals
from .audit import record

logger = logging.getLogger(__name__)

LOCK_KEY = "daily:running"
LOCK_SECONDS = 30 * 60  # a crashed run frees the lock after this long


class StepFailed(Exception):
    """A step that could not finish its work (its message is reported)."""


@dataclass
class DailyResult:
    started_at: datetime | None = None
    steps: dict[str, dict] = field(default_factory=dict)  # step name → what it did
    errors: dict[str, str] = field(default_factory=dict)  # step name → why it failed
    skipped: bool = False  # another run was still going

    @property
    def ok(self) -> bool:
        return not self.errors and not self.skipped

    def summary(self) -> dict:
        return {
            "started": self.started_at.isoformat() if self.started_at else None,
            "skipped": self.skipped, "steps": self.steps, "errors": self.errors,
        }


# --- Steps ---------------------------------------------------------------------------------


def refresh_lists() -> dict:
    result = reference.refresh_all()
    if result.failed:
        kept = "; ".join(f"{kind}: {error}" for kind, error in result.failed.items())
        done = "; ".join(f"{kind}: {outcome}" for kind, outcome in result.done.items())
        raise StepFailed(f"Kept the last good version of {kept}" + (f" (also {done})" if done else ""))
    return result.done


def expire_holds() -> dict:
    return {"expired": len(holds.expire_overdue())}


def read_inbox() -> dict:
    poll = intake.poll(throttle=False)
    if poll.error:
        raise StepFailed(f"Gmail: {poll.error}")
    return {"fetched": poll.fetched, "processed": len(poll.processed), "documents": poll.documents,
            "changes": [list(change) for change in poll.changes]}


STEPS = [
    ("lists", refresh_lists),
    ("holds", expire_holds),
    ("inbox", read_inbox),
    ("auto_close", followup.close_silent),
    ("final_warnings", followup.send_final_warnings),
    ("reminders", followup.send_reminders),
    ("renewals", renewals.watch),
]


# --- Run -----------------------------------------------------------------------------------


def run() -> DailyResult:
    """Run every step once. Returns what each did; never raises for a failing step."""
    result = DailyResult(started_at=clock.now())
    if not cache.add(LOCK_KEY, result.started_at.isoformat(), LOCK_SECONDS):
        result.skipped = True
        return result
    try:
        for name, func in STEPS:
            try:
                result.steps[name] = func() or {}
            except Exception as exc:  # one step's failure must not stop the others
                logger.exception("Daily job step %s failed", name)
                result.errors[name] = str(exc) if isinstance(exc, StepFailed) else f"{type(exc).__name__}: {exc}"
        with transaction.atomic():
            record("job.daily_ran", after=result.summary())
    finally:
        cache.delete(LOCK_KEY)
    return result
