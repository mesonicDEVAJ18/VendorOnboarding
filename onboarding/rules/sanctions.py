"""Sanctions screening keys and the shipped OFAC file (issues 4.12, #88; RISK_SANCTIONS).

The OFAC SDN list lives in Postgres as dated versions (``onboarding.reference``), refreshed
by the daily job. ``data/ofac_sdn.csv`` ships with the app as the fallback a fresh database
imports when it can't reach the US Treasury (refresh it with ``manage.py update_sanctions``).

Matching is exact after normalising (``rules.names.normalise``: case, punctuation, "M/s",
legal suffixes) and ignoring word order, so "AL ZAWAHIRI, Ayman" matches "Ayman al
Zawahiri". Names shorter than 5 letters are skipped. It is a screen, not a verdict:
a hit goes to a reviewer, never straight to a rejection.
"""

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from .names import normalise

DATA_DIR = Path(__file__).parent / "data"
DATA_FILE = DATA_DIR / "ofac_sdn.csv"
SOURCE = "OFAC SDN list"
MIN_LETTERS = 5
DATE_RE = re.compile(r"\b(?:downloaded|compiled)\s+(\d{4}-\d{2}-\d{2})")


@dataclass(frozen=True)
class Entry:
    ent_num: str
    type: str  # "entity" or "individual"
    program: str
    name: str
    alias: bool = False


def key(name: str) -> str:
    """Words of the normalised name in sorted order; "" when too short to screen."""
    words = sorted(normalise(name).split())
    return " ".join(words) if sum(len(w) for w in words) >= MIN_LETTERS else ""


def read(path=DATA_FILE) -> tuple[list[Entry], str]:
    """The entries of the shipped list file and its date (YYYY-MM-DD, from the header comment)."""
    dated, rows = "", []
    with open(path, encoding="utf-8", newline="") as handle:
        for line in handle:
            if not line.startswith("#"):
                rows.append(line)
            elif not dated and (found := DATE_RE.search(line)):
                dated = found.group(1)
    reader = csv.DictReader(rows)
    entries = [Entry(r["ent_num"], r["type"], r["program"], r["name"], r["alias"] == "1") for r in reader]
    return entries, dated
