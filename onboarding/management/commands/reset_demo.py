"""Reset the demo data: clear every vendor and its records, then load the fixture vendors.

    uv run python manage.py reset_demo            # asks you to type the database name
    uv run python manage.py reset_demo --yes      # no prompt

Keeps team members and the reference lists (onboarding.demo_reset). Point DATABASE_URL at the
database to reset; for Render, its External Database URL.
"""

import sys

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from onboarding import demo_reset


class Command(BaseCommand):
    help = "Clear every vendor and its records (team members and reference lists stay), then load the fixture vendors."

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="Don't ask for confirmation.")

    def handle(self, *args, yes=False, **options):
        settings = connection.settings_dict
        name, host = settings["NAME"], settings.get("HOST") or "local socket"
        self.stdout.write(f"Database {name} on {host}: every vendor, email, document and audit event will be deleted.")
        if not yes:
            if not sys.stdin.isatty():
                raise CommandError("Pass --yes to reset without a prompt.")
            if input(f"Type the database name ({name}) to continue: ").strip() != name:
                raise CommandError("Not reset.")
        result = demo_reset.run()
        cleared = sum(result.cleared.values())
        self.stdout.write(f"reset_demo: cleared {cleared} rows ({result.cleared.get('Vendor', 0)} vendors), "
                          f"loaded {result.loaded} fixture vendors")
