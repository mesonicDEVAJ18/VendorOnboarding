"""Reset the demo data: every vendor and its records, then the fixture vendors again.

    result = demo_reset.run()      # manage.py reset_demo

Clears every onboarding table except the reference lists (OFAC, IFSC, GST registry: slow to
import and not demo data): vendors, submissions, checks, decisions, runs, emails, documents,
readings, archive entries, links, holds, renewals and the audit trail. Numbering restarts, so
the first vendor is VND-0001 again. Team members are kept, so the admin and the demo logins
keep their passwords. Then it loads the 11 fixture vendors (fake Gmail: no email leaves).

The tables are emptied with TRUNCATE, because the append-only models refuse deletes. The reset
itself is the first event of the new audit trail (``demo.reset``).
"""

from dataclasses import dataclass

from django.apps import apps
from django.db import connection, transaction

from . import fixture_vendors
from .audit import record

KEEP = {"ReferenceList", "SanctionEntry", "GstinEntry", "IfscEntry"}


@dataclass
class ResetResult:
    cleared: dict[str, int]  # model name → rows removed
    loaded: int  # fixture vendors created


def tables() -> list:
    """The onboarding models a reset empties (everything but the reference lists)."""
    return [m for m in apps.get_app_config("onboarding").get_models() if m.__name__ not in KEEP]


def run() -> ResetResult:
    models = tables()
    with transaction.atomic():
        cleared = {m.__name__: m.objects.count() for m in models}
        names = ", ".join(connection.ops.quote_name(m._meta.db_table) for m in models)
        with connection.cursor() as cursor:
            cursor.execute(f"TRUNCATE {names} RESTART IDENTITY")
        record("demo.reset", after={"cleared": cleared})
    rows = fixture_vendors.load()
    return ResetResult(cleared=cleared, loaded=sum(row.created for row in rows))
