"""Download the OFAC SDN list into onboarding/rules/data/ofac_sdn.csv (issues 4.12, #88).

    uv run python manage.py update_sanctions

The list checks read lives in Postgres and the daily job refreshes it (``refresh_lists``).
This file is the fallback a fresh database imports when the US Treasury can't be reached:
refresh it now and then and commit it.
"""

import csv

from django.core.management.base import BaseCommand, CommandError

from onboarding import clock
from onboarding.reference import sources
from onboarding.rules import sanctions


def write(entries, path, downloaded: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(f"# {sanctions.SOURCE} (entities and individuals, names and aliases), downloaded {downloaded} "
                     f"from {sources.SDN_URL} and {sources.ALT_URL}\n")
        writer = csv.writer(handle)
        writer.writerow(["ent_num", "type", "program", "name", "alias"])
        for e in sorted(entries, key=lambda e: (int(e.ent_num) if e.ent_num.isdigit() else 0, e.alias, e.name)):
            writer.writerow([e.ent_num, e.type, e.program, e.name, "1" if e.alias else "0"])


class Command(BaseCommand):
    help = "Download the OFAC SDN list into the repo fallback file (onboarding/rules/data/ofac_sdn.csv)."

    def handle(self, *args, **options):
        try:
            entries, _digest = sources.download_ofac()
        except (OSError, ValueError) as exc:
            raise CommandError(f"Couldn't download the OFAC list: {exc}; the file was not changed.") from exc
        downloaded = clock.now().date().isoformat()
        write(entries, sanctions.DATA_FILE, downloaded)
        listed = sum(not e.alias for e in entries)
        aliases = len(entries) - listed
        self.stdout.write(f"{listed} names and {aliases} alias{'' if aliases == 1 else 'es'} written to "
                          f"{sanctions.DATA_FILE.name} ({sanctions.SOURCE}, {downloaded}).")
