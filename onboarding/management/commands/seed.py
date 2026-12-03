"""Seed an empty database on deploy (issue #16): admin, reviewer, reference lists, fixture vendors.

    uv run python manage.py seed

Runs after ``migrate`` in the Docker image's start command. Every step is idempotent, so a
redeploy onto a seeded database changes nothing. Exits 1 if a step failed (the rest still ran).
"""

from django.core.management.base import BaseCommand, CommandError

from onboarding import seed


class Command(BaseCommand):
    help = "Create what an empty database needs: the admin and reviewer from the env, the reference lists, the fixture vendors."

    def handle(self, *args, **options):
        def report(name, outcome, failed):
            if failed:
                self.stderr.write(f"seed {name}: failed: {outcome}")
            else:
                self.stdout.write(f"seed {name}: {outcome}")

        self.stdout.write("seed: started")
        result = seed.run(report=report)
        if not result.ok:
            raise CommandError(f"{len(result.errors)} seed step(s) failed.")
