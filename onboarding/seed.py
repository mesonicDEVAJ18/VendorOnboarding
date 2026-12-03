"""Seed on deploy (issue #16): bring an empty database up ready to use.

    result = seed.run()          # manage.py seed, after migrate in the Docker CMD

Render's free Postgres expires after 30 days and is re-created by hand, so every deploy
seeds whatever is missing. Each step is idempotent, so redeploying onto a seeded database
changes nothing; a step that fails is reported without stopping the ones after it.

Steps, in order:
- ``admin``: the break-glass admin from ``ADMIN_EMAIL`` / ``ADMIN_PASSWORD``, only if no team
  member has that email (an existing password is never reset).
- ``lists``: the reference lists (OFAC, RBI IFSC) that have no version yet (#88).
- ``fixtures``: the fixture vendors (2.1), only while the database has no vendors, so the
  dashboard has demo data. They run with the fake Gmail: no email leaves the machine.
"""

import logging
import os
from dataclasses import dataclass, field

from django.db import transaction

from . import fixture_vendors, reference
from .audit import record, snapshot
from .models import Vendor

logger = logging.getLogger(__name__)


@dataclass
class SeedResult:
    steps: dict[str, str] = field(default_factory=dict)  # step name → what it did
    errors: dict[str, str] = field(default_factory=dict)  # step name → why it failed

    @property
    def ok(self) -> bool:
        return not self.errors


def seed_admin() -> str:
    from accounts.models import User
    from accounts.team import FIELDS

    email = os.environ.get("ADMIN_EMAIL", "").strip()
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not email or not password:
        return "skipped (ADMIN_EMAIL or ADMIN_PASSWORD not set)"
    if User.objects.filter(email__iexact=email).exists():
        return f"kept ({User.objects.normalize_email(email)})"
    with transaction.atomic():
        user = User.objects.create_superuser(email, password)
        record("team.member_added", target=user, after=snapshot(user, FIELDS))
    return f"created {user.email}"


def seed_lists() -> str:
    result = reference.seed()
    if result.failed:
        raise RuntimeError("; ".join(f"{kind}: {error}" for kind, error in result.failed.items()))
    return ", ".join(f"{kind} {outcome}" for kind, outcome in result.done.items())


def seed_fixtures() -> str:
    count = Vendor.objects.count()
    if count:
        return f"kept ({count} vendors)"
    rows = fixture_vendors.load()
    return f"loaded {sum(row.created for row in rows)} fixture vendors"


STEPS = [
    ("admin", seed_admin),
    ("lists", seed_lists),
    ("fixtures", seed_fixtures),
]


def run(report=None) -> SeedResult:
    """Run every step once. Returns what each did; never raises for a failing step.

    ``report(name, outcome, failed)`` is called as each step finishes, so a slow deploy shows progress.
    """
    result = SeedResult()
    for name, func in STEPS:
        try:
            result.steps[name] = func()
        except Exception as exc:  # one step's failure must not stop the others
            logger.exception("Seed step %s failed", name)
            result.errors[name] = f"{type(exc).__name__}: {exc}"
        if report:
            failed = name in result.errors
            report(name, result.errors[name] if failed else result.steps[name], failed)
    return result
