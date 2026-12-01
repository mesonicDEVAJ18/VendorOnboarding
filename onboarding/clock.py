"""The one source of "now" for anything that depends on time (AGENTS.md invariant 13).

Link expiry, throttles, reminders, auto-close and renewals all read ``clock.now()``
instead of ``timezone.now()``, and every model's ``created_at`` defaults to it, so tests
(and a demo) can move time and every record they create carries the moved time::

    from onboarding import clock

    clock.freeze(datetime(2026, 12, 1, 9, 0, tzinfo=UTC))
    clock.advance(timedelta(days=6))   # every link issued before is now expired
    clock.unfreeze()

    with clock.at(datetime(2026, 12, 20, 9, 0, tzinfo=UTC)):
        daily.run()                    # the daily job as it would run that day

A frozen clock does not tick: rows created without moving it share one timestamp,
so a test that depends on order (a file after a decision) advances it between steps.
"""

from contextlib import contextmanager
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


@contextmanager
def at(when: datetime):
    """Freeze the clock at ``when`` for the block, then put it back as it was."""
    global _frozen
    previous = _frozen
    freeze(when)
    try:
        yield when
    finally:
        _frozen = previous
