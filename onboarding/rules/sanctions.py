"""Sanctions screening against the OFAC SDN list (issue 4.12, RISK_SANCTIONS).

The list ships with the app as ``rules/data/ofac_sdn.csv`` (entities and individuals,
primary names and aliases), refreshed with ``manage.py update_sanctions``. Runs never
touch the network, so every result is reproducible from the file the run used.

Matching is exact after normalising (``rules.names.normalise``: case, punctuation, "M/s",
legal suffixes) and ignoring word order, so "AL ZAWAHIRI, Ayman" matches "Ayman al
Zawahiri". Names shorter than 5 letters are skipped. It is a screen, not a verdict:
a hit goes to a reviewer, never straight to a rejection.
"""

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .names import normalise

DATA_FILE = Path(__file__).parent / "data" / "ofac_sdn.csv"
SOURCE = "OFAC SDN list"
MIN_LETTERS = 5


@dataclass(frozen=True)
class Entry:
    ent_num: str
    type: str  # "entity" or "individual"
    program: str
    name: str
    alias: bool = False


@dataclass(frozen=True)
class SanctionsList:
    entries: tuple[Entry, ...]
    downloaded: str  # YYYY-MM-DD, from the file's header
    index: dict

    def match(self, name: str) -> list[Entry]:
        found = self.index.get(key(name), [])
        return sorted(found, key=lambda e: (e.alias, e.ent_num))


def key(name: str) -> str:
    """Words of the normalised name in sorted order; "" when too short to screen."""
    words = sorted(normalise(name).split())
    return " ".join(words) if sum(len(w) for w in words) >= MIN_LETTERS else ""


def build(entries, downloaded="") -> SanctionsList:
    index = {}
    for entry in entries:
        k = key(entry.name)
        if k:
            index.setdefault(k, []).append(entry)
    return SanctionsList(tuple(entries), downloaded, index)


def read(path=DATA_FILE) -> SanctionsList:
    downloaded, rows = "", []
    with open(path, encoding="utf-8", newline="") as handle:
        for line in handle:
            if not line.startswith("#"):
                rows.append(line)
            elif "downloaded" in line:
                downloaded = line.split("downloaded", 1)[1].split()[0]
    reader = csv.DictReader(rows)
    entries = [Entry(r["ent_num"], r["type"], r["program"], r["name"], r["alias"] == "1") for r in reader]
    return build(entries, downloaded)


_override: SanctionsList | None = None


@lru_cache(maxsize=1)
def _shipped() -> SanctionsList:
    return read()


def current() -> SanctionsList:
    """The list in use: the shipped file, or a test's list (``use()``)."""
    return _override if _override is not None else _shipped()


def use(entries, downloaded="test") -> None:
    """Screen against ``entries`` instead of the shipped file (tests); ``use(None)`` restores it."""
    global _override
    _override = None if entries is None else build(entries, downloaded)
