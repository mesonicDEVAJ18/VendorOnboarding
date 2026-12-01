"""Download the OFAC SDN list into onboarding/rules/data/ofac_sdn.csv (issue 4.12).

    uv run python manage.py update_sanctions

Keeps entities and individuals (not vessels or aircraft), with their primary names and
aliases. Commit the file: runs screen against it offline, so every result is reproducible.
"""

import csv
import io
import urllib.request

from django.core.management.base import BaseCommand, CommandError

from onboarding import clock
from onboarding.rules import sanctions

BASE = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/"
SDN_URL, ALT_URL = BASE + "SDN.CSV", BASE + "ALT.CSV"
KEEP_TYPES = {"-0-": "entity", "individual": "individual"}  # "-0-" is OFAC's empty value: an entity


def fetch(url: str) -> str:
    with urllib.request.urlopen(url, timeout=120) as response:  # noqa: S310 (fixed https URL)
        return response.read().decode("utf-8", errors="replace")


def clean(value: str) -> str:
    value = (value or "").strip().strip("\x1a").strip()
    return "" if value == "-0-" else value


def parse(sdn_text: str, alt_text: str) -> list[sanctions.Entry]:
    """Entries from SDN.CSV (ent_num, name, type, program, …) and ALT.CSV (ent_num, alt_num, type, name, …)."""
    primary = {}
    for row in csv.reader(io.StringIO(sdn_text)):
        if len(row) < 4:
            continue
        kind = KEEP_TYPES.get(row[2].strip())
        name = clean(row[1])
        if kind and name:
            primary[row[0].strip()] = sanctions.Entry(row[0].strip(), kind, clean(row[3]), name)
    entries = list(primary.values())
    for row in csv.reader(io.StringIO(alt_text)):
        if len(row) < 4:
            continue
        base = primary.get(row[0].strip())
        name = clean(row[3])
        if base and name:
            entries.append(sanctions.Entry(base.ent_num, base.type, base.program, name, alias=True))
    return entries


def write(entries, path, downloaded: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(f"# {sanctions.SOURCE} (entities and individuals, names and aliases), downloaded {downloaded} "
                     f"from {SDN_URL} and {ALT_URL}\n")
        writer = csv.writer(handle)
        writer.writerow(["ent_num", "type", "program", "name", "alias"])
        for e in sorted(entries, key=lambda e: (int(e.ent_num) if e.ent_num.isdigit() else 0, e.alias, e.name)):
            writer.writerow([e.ent_num, e.type, e.program, e.name, "1" if e.alias else "0"])


class Command(BaseCommand):
    help = "Download the OFAC SDN list for RISK_SANCTIONS (writes onboarding/rules/data/ofac_sdn.csv)."

    def handle(self, *args, **options):
        try:
            entries = parse(fetch(SDN_URL), fetch(ALT_URL))
        except OSError as exc:
            raise CommandError(f"Couldn't download the OFAC list: {exc}") from exc
        if not entries:
            raise CommandError("The OFAC download had no entities or individuals; the file was not changed.")
        downloaded = clock.now().date().isoformat()
        write(entries, sanctions.DATA_FILE, downloaded)
        sanctions._shipped.cache_clear()
        listed = sum(not e.alias for e in entries)
        aliases = len(entries) - listed
        self.stdout.write(f"{listed} names and {aliases} alias{'' if aliases == 1 else 'es'} written to "
                          f"{sanctions.DATA_FILE.name} ({sanctions.SOURCE}, {downloaded}).")
