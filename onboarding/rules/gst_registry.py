"""The simulated GST registry (issue #99; CROSS_GSTIN_REGISTRY).

GSTN offers no free, open API to look a GSTIN up, so a CSV stands in for its register:
``data/gst_registry.csv`` ships with the app and is imported into Postgres as a dated
reference list (``onboarding.reference``, kind ``gst``), like the OFAC and IFSC lists. It is
not GSTN data: every row is a fictional vendor this app generates.

``manage.py gst_registry`` writes the file from the code (``build()``), so it lists every GSTIN
the fixture vendors and the home page's sample data can produce, plus a few demo rows that
are cancelled or suspended (``DEMO``).
"""

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from .packs import INDIA_STATES

DATA_DIR = Path(__file__).parent / "data"
DATA_FILE = DATA_DIR / "gst_registry.csv"
DATE_RE = re.compile(r"\bcompiled\s+(\d{4}-\d{2}-\d{2})")
COMPILED = date(2026, 12, 3)  # the file's date; bump it when the rows change
COLUMNS = ("gstin", "legal_name", "trade_name", "state", "status", "registered_on")

ACTIVE, CANCELLED, SUSPENDED = "Active", "Cancelled", "Suspended"
STATUSES = (ACTIVE, CANCELLED, SUSPENDED)

# Demo rows (n, initial, legal name, trade name, status): IDs from samples.india_ids(n, initial=...)
# with an initial no fixture or sample uses at that n, so they collide with nothing.
DEMO = (
    (20, "D", "Driftwood Exports Pvt Ltd", "Driftwood", CANCELLED),
    (21, "D", "Delta Polymers Pvt Ltd", "", SUSPENDED),
    (22, "D", "Dunmore Retail Pvt Ltd", "Dunmore", ACTIVE),
)


@dataclass(frozen=True)
class Entry:
    gstin: str
    legal_name: str
    trade_name: str
    state: str
    status: str
    registered_on: date | None


def state_name(gstin: str) -> str:
    return next((name for name, code in INDIA_STATES.items() if code == gstin[:2]), "")


def _entry(values: dict, status=ACTIVE) -> Entry:
    gstin = next(t["value"] for t in values["tax_ids"] if t["type"] == "GSTIN")
    # A fixed, plausible registration date per GSTIN (GST began on 1 July 2017).
    registered = date(2017, 7, 1) + timedelta(days=sum(map(ord, gstin)) * 7 % 3000)
    return Entry(gstin, values["legal_name"], values.get("trade_name", ""), state_name(gstin), status, registered)


def build() -> list[Entry]:
    """Every row of the simulated registry, sorted by GSTIN."""
    from .. import fixture_vendors, sample_pack, samples

    found = {}

    def add(entry):
        found.setdefault(entry.gstin, entry)

    add(_entry(samples.india_company()))  # Acme, the default test vendor
    for fixture in fixture_vendors.fixtures():
        if fixture.values and fixture.values.get("country") == "IN":
            add(_entry(fixture.values))
    for n in range(sample_pack.FIRST_N, sample_pack.LAST_N + 1):
        for _folder, _title, _expected, values in sample_pack.scenarios(n):
            add(_entry(values))
    for n, initial, legal, trade, status in DEMO:
        add(_entry({**samples.india_ids(n, initial=initial), "legal_name": legal, "trade_name": trade}, status))
    return sorted(found.values(), key=lambda e: e.gstin)


def render(entries, compiled: date = COMPILED) -> str:
    out = io.StringIO()
    out.write(f"# Simulated GST registry (not GSTN data): fictional vendors only, compiled {compiled.isoformat()}\n")
    out.write("# Written by manage.py gst_registry; imported as the reference list 'gst' (CROSS_GSTIN_REGISTRY).\n")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    for e in entries:
        writer.writerow((e.gstin, e.legal_name, e.trade_name, e.state, e.status,
                         e.registered_on.isoformat() if e.registered_on else ""))
    return out.getvalue()


def read(path=DATA_FILE) -> tuple[list[Entry], str]:
    """The entries of the registry file and its date (YYYY-MM-DD, from the header comment)."""
    dated, rows = "", []
    with open(path, encoding="utf-8", newline="") as handle:
        for line in handle:
            if not line.startswith("#"):
                rows.append(line)
            elif not dated and (found := DATE_RE.search(line)):
                dated = found.group(1)
    entries = [
        Entry(r["gstin"].strip().upper(), r["legal_name"].strip(), r["trade_name"].strip(), r["state"].strip(),
              r["status"].strip(), date.fromisoformat(r["registered_on"]) if r["registered_on"].strip() else None)
        for r in csv.DictReader(rows)
    ]
    return entries, dated
