"""Refresh the reference lists in Postgres (issue #88): OFAC SDN and RBI IFSC.

    uv run python manage.py refresh_lists            # every list, imported only if its source changed
    uv run python manage.py refresh_lists ifsc       # one list
    uv run python manage.py refresh_lists --seed     # only lists with no version yet (the deploy's seed step)

The daily job does the same as its ``lists`` step. Exits 1 if a list couldn't be refreshed
(the last good version stays in use).
"""

from django.core.management.base import BaseCommand, CommandError

from onboarding import reference


class Command(BaseCommand):
    help = "Import the OFAC and RBI IFSC reference lists into Postgres when their source changed."

    def add_arguments(self, parser):
        parser.add_argument("kinds", nargs="*", metavar="KIND",
                            help=f"Lists to refresh ({', '.join(reference.KINDS)}); default all.")
        parser.add_argument("--seed", action="store_true",
                            help="Only import lists that have no version yet (OFAC falls back to the repo file).")

    def handle(self, *args, kinds=(), seed=False, **options):
        unknown = set(kinds) - set(reference.KINDS)
        if unknown:
            raise CommandError(f"Unknown list(s): {', '.join(sorted(unknown))}. Use {', '.join(reference.KINDS)}.")
        kinds = tuple(k for k in reference.KINDS if k in kinds) or reference.KINDS
        result = (reference.seed if seed else reference.refresh_all)(kinds)
        for kind, outcome in result.done.items():
            self.stdout.write(f"{kind}: {outcome}")
        for kind, error in result.failed.items():
            self.stderr.write(f"{kind}: failed, kept the last good version: {error}")
        if result.failed:
            raise CommandError(f"{len(result.failed)} list(s) couldn't be refreshed.")
