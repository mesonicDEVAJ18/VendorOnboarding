"""The one source of "now" for anything that depends on time (AGENTS.md invariant 13).

Link expiry, throttles, reminders, auto-close and renewals all read ``clock.now()``
instead of ``timezone.now()``, so tests (and a demo) can move time::

    from onboarding import clock

    clock.freeze(datetime(2026, 12, 1, 9, 0, tzinfo=UTC))
    clock.advance(timedelta(days=6))   # every link issued before is now expired
    clock.unfreeze()

Timestamps Django sets itself (``auto_now_add``) still use the real time.
Issue 5.1 builds the daily job's time-travel harness on top of this.
"""

from datetime import datetime, timedelta

from django.utils import timezone

_frozen: datetime | None = None


def now() -> datetime:
    """The current time: the frozen time if set, else the real time (aware)."""
    return _frozen if _frozen is not None else timezone.now()


def freeze(at: datetime) -> datetime:
    """Stop the clock at ``at`` (must be timezone-aware)."""
    global _frozen
    if timezone.is_naive(at):
        raise ValueError("clock.freeze() needs a timezone-aware datetime.")
    _frozen = at
    return at


def advance(delta: timedelta) -> datetime:
    """Move the clock forward by ``delta``, freezing it if it was running."""
    return freeze(now() + delta)


def unfreeze() -> None:
    """Back to real time."""
    global _frozen
    _frozen = None


def is_frozen() -> bool:
    return _frozen is not None
