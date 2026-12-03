"""Write the simulated GST registry, onboarding/rules/data/gst_registry.csv (issue #99).

    uv run python manage.py gst_registry

The rows come from the code (``rules.gst_registry.build``): every GSTIN the fixture vendors and
the home page's sample data produce, plus the demo rows. Commit the file; ``refresh_lists gst``
(or the daily job, or the seed on deploy) imports it once its SHA-256 changes.
"""

from django.core.management.base import BaseCommand

from onboarding import samples
from onboarding.rules import gst_registry


class Command(BaseCommand):
    help = "Write the simulated GST registry CSV (onboarding/rules/data/gst_registry.csv) from the code."

    def handle(self, *args, **options):
        entries = gst_registry.build()
        gst_registry.DATA_FILE.write_text(gst_registry.render(entries), encoding="utf-8", newline="")
        self.stdout.write(f"Wrote {len(entries)} GSTINs to {gst_registry.DATA_FILE}.")
        for n, initial, legal, _trade, status in gst_registry.DEMO:
            ids = samples.india_ids(n, initial=initial)
            pan, gstin = (t["value"] for t in ids["tax_ids"])
            self.stdout.write(f"  demo {status:<9} {gstin}  {legal}  (PAN {pan}, samples.india_ids({n}, "
                              f"initial={initial!r}))")
