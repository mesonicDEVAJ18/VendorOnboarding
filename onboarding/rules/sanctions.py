"""Sanctions screening keys and the shipped OFAC file (issues 4.12, #88; RISK_SANCTIONS).

The OFAC SDN list lives in Postgres as dated versions (``onboarding.reference``), refreshed
by the daily job. ``data/ofac_sdn.csv`` ships with the app as the fallback a fresh database
imports when it can't reach the US Treasury (refresh it with ``manage.py update_sanctions``).

Matching is exact after normalising (``rules.names.normalise``: case, punctuation, "M/s",
legal suffixes) and ignoring word order, so "AL ZAWAHIRI, Ayman" matches "Ayman al
Zawahiri"; then near (#89: word by word, see ``near``). Names shorter than 5 letters are
skipped. It is a screen, not a verdict: a hit goes to a reviewer, never straight to a rejection.
"""

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from rapidfuzz import process
from rapidfuzz.distance import JaroWinkler, Levenshtein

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


# --- Near matches (#89, design.pdf §6) --------------------------------------------------------
# An exact match lets one changed letter or one added word through. A near match is word by word:
# each word of a listed name matches its own word of the vendor's name, either exactly or, for
# words of WORD_MIN+ letters, by a Jaro-Winkler score of at least NEAR_SCORE (rapidfuzz, prefix
# weight 0.1) or one edit (a changed first letter scores low on Jaro-Winkler: Kuba / Cuba).
# Extra words in the vendor's name don't matter ("Rosneft Trading" has "Rosneft"); a one-word
# listed name must match exactly. Comparing whole names instead sent about 1 in 9 ordinary company
# names to review ("Royal Enterprises" ~ "LORA ENTERPRISES", 0.96), so it is word by word.
# The score is the weakest word's Jaro-Winkler (1.0: every listed word present as it is).
# Deterministic, and a screen: a near hit goes to review with its score, never to rejection.
NEAR_SCORE = 0.92
WORD_MIN = 4


@dataclass
class NearIndex:
    """One list version's keys, indexed by word, for near matching (held in memory per version)."""

    pks: list  # entry pk per key position
    keys: list[str]
    by_word: dict[str, list[int]]  # word → positions of the keys containing it
    vocab: list[str]  # every listed word of WORD_MIN+ letters (the fuzzy candidates)


def build_index(rows) -> NearIndex:
    """``rows``: (entry pk, key) pairs; blank keys (too short to screen) are left out."""
    pks, keys, by_word = [], [], {}
    for pk, entry_key in rows:
        if not entry_key:
            continue
        for word in set(entry_key.split()):
            by_word.setdefault(word, []).append(len(keys))
        pks.append(pk)
        keys.append(entry_key)
    return NearIndex(pks, keys, by_word, [w for w in by_word if len(w) >= WORD_MIN])


def word_scores(word: str, index: NearIndex) -> dict[str, float]:
    """{listed word: Jaro-Winkler score} for the listed words ``word`` matches."""
    found = {word: 1.0} if word in index.by_word else {}
    if len(word) >= WORD_MIN:
        for listed, value, _i in process.extract(word, index.vocab, scorer=JaroWinkler.normalized_similarity,
                                                 score_cutoff=NEAR_SCORE, limit=None):
            found[listed] = max(found.get(listed, 0.0), value)
        for listed, _distance, _i in process.extract(word, index.vocab, scorer=Levenshtein.distance,
                                                     score_cutoff=1, limit=None):
            found.setdefault(listed, JaroWinkler.normalized_similarity(word, listed))
    return found


def _assign(listed_words, words, scores) -> float | None:
    """The weakest score when each listed word takes its own word of the vendor's name (the
    best still free, the listed words with fewest options first); None if one finds none."""
    options = [sorted(((scores[w].get(lw, 0.0), j) for j, w in enumerate(words) if scores[w].get(lw)), reverse=True)
               for lw in listed_words]
    used, weakest = set(), 1.0
    for choices in sorted(options, key=len):
        free = [(value, j) for value, j in choices if j not in used]
        if not free:
            return None
        value, j = free[0]
        used.add(j)
        weakest = min(weakest, value)
    return weakest


def near(name: str, index: NearIndex) -> list[tuple]:
    """[(entry pk, "all words" | "similar", score)] for the listed names ``name`` nearly matches,
    the exact match (same key) left out."""
    name_key = key(name)
    if not name_key:
        return []
    words = name_key.split()
    scores = {w: word_scores(w, index) for w in set(words)}
    positions = {i for found in scores.values() for listed in found for i in index.by_word.get(listed, ())}
    hits = []
    for i in sorted(positions):
        listed_words = index.keys[i].split()
        if index.keys[i] == name_key or (len(listed_words) == 1 and listed_words[0] not in scores):
            continue  # the exact match is found by key; a one-word listed name must match exactly
        weakest = _assign(listed_words, words, scores)
        if weakest is not None:
            hits.append((index.pks[i], "all words" if weakest == 1.0 else "similar", round(weakest, 3)))
    return hits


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
