"""Read the inbox and process new vendor emails (issue 2.5). The daily job runs it too."""

from django.core.management.base import BaseCommand

from onboarding import intake


class Command(BaseCommand):
    help = "Read new vendor emails, store their documents and re-run the pipeline."

    def add_arguments(self, parser):
        parser.add_argument("--reference", help="Only messages for this vendor, e.g. VND-0042.")

    def handle(self, *args, reference=None, **options):
        result = intake.poll(reference=reference, throttle=False)
        if result.error:
            self.stderr.write(self.style.ERROR(f"Gmail failed: {result.error}"))
        self.stdout.write(f"Fetched {result.fetched} message(s); processed {len(result.processed)}, "
                          f"{result.documents} document(s).")
        if result.error:
            raise SystemExit(1)
