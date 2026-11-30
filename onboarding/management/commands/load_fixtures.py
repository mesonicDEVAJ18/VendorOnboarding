"""Load the fixture vendors (issue 2.1): one clean vendor per pack plus one per edge case.

Runs the real pipeline with the fake Gmail (no email leaves the machine). Existing
fixture vendors are skipped; `manage.py flush` first for a clean slate.
"""

from django.core.management.base import BaseCommand, CommandError

from onboarding import fixture_vendors


class Command(BaseCommand):
    help = "Create the fixture vendors (clean + one per edge case) through the real pipeline, with fake Gmail."

    def add_arguments(self, parser):
        keys = [f.key for f in fixture_vendors.fixtures()]
        parser.add_argument("only", nargs="*", metavar="KEY", help=f"Load only these fixtures: {', '.join(keys)}.")

    def handle(self, *args, only=None, **options):
        unknown = set(only or []) - {f.key for f in fixture_vendors.fixtures()}
        if unknown:
            raise CommandError(f"Unknown fixture(s): {', '.join(sorted(unknown))}.")
        rows = fixture_vendors.load(only=set(only or []))
        width = max(len(row.vendor.name) for row in rows) if rows else 0
        for row in rows:
            mark = self.style.SUCCESS("new ") if row.created else "kept"
            status = row.vendor.status
            expected = row.fixture.expected
            check = "" if not expected or status == expected else self.style.WARNING(f"  (expected {expected})")
            self.stdout.write(f"{mark} {row.vendor.reference}  {row.vendor.name:<{width}}  {status:<14}{check}")
            self.stdout.write(f"       {row.fixture.summary}")
            for later in row.fixture.then:
                self.stdout.write(f"       later: {later}")
            self.stdout.write(f"       status page: {row.status_url}")
        created = sum(row.created for row in rows)
        self.stdout.write(self.style.SUCCESS(f"{created} created, {len(rows) - created} already there."))
