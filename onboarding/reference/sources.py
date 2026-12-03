"""Where each reference list comes from (issue #88). Only the daily job and the seed read these.

Each source's ``latest(current)`` returns a ``Release`` when the source differs from the
version in use (``current``, a ReferenceList or None), else None:

- OFAC SDN: SDN.CSV + ALT.CSV from the US Treasury; changed = their SHA-256 differs.
- GST registry (simulated, #99): ``rules/data/gst_registry.csv`` in the repo; changed = its
  SHA-256 differs (a deploy with a new file).
- RBI IFSC: Razorpay's IFSC releases on GitHub (RBI data, public domain); changed = a new
  release tag. ``IFSC.csv`` (about 36 MB) is streamed row by row, never held in memory.
  The tag comes from the GitHub API; when it refuses (unauthenticated calls get 60 an hour per
  IP, and Render's outbound IPs are shared, #16), from github.com's ``releases/latest`` redirect.
"""

import csv
import hashlib
import io
import json
import urllib.error
import urllib.request
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date

from .. import clock
from ..rules import gst_registry, sanctions

USER_AGENT = "vendor-onboarding-reference-lists"
TIMEOUT = 120  # seconds per network operation


@dataclass
class Release:
    """A new version of a list, ready to import."""

    source: str
    source_version: str
    published_on: date | None
    rows: Iterable  # sanctions.Entry for OFAC; IfscRow for IFSC; gst_registry.Entry for GST


@dataclass(frozen=True)
class IfscRow:
    ifsc: str
    bank: str
    branch: str
    city: str
    state: str
    micr: str


def _open(url: str, accept: str = "*/*"):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    return urllib.request.urlopen(request, timeout=TIMEOUT)  # noqa: S310 (fixed https URLs)


def fetch(url: str) -> bytes:
    with _open(url) as response:
        return response.read()


def sha256(*parts: bytes) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part)
    return digest.hexdigest()


def _unchanged(current, version: str) -> bool:
    return current is not None and current.source_version == version


# --- OFAC SDN -------------------------------------------------------------------------------

OFAC_BASE = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/"
SDN_URL, ALT_URL = OFAC_BASE + "SDN.CSV", OFAC_BASE + "ALT.CSV"
KEEP_TYPES = {"-0-": "entity", "individual": "individual"}  # "-0-" is OFAC's empty value: an entity


def clean(value: str) -> str:
    value = (value or "").strip().strip("\x1a").strip()
    return "" if value == "-0-" else value


def parse_ofac(sdn_text: str, alt_text: str) -> list[sanctions.Entry]:
    """Entries from SDN.CSV (ent_num, name, type, program, …) and ALT.CSV (ent_num, alt_num, type, name, …).

    Keeps entities and individuals (not vessels or aircraft), with their primary names and aliases.
    """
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


def download_ofac() -> tuple[list[sanctions.Entry], str]:
    """(entries, SHA-256 of both files). Raises OSError (or ValueError if empty)."""
    sdn, alt = fetch(SDN_URL), fetch(ALT_URL)
    entries = parse_ofac(sdn.decode("utf-8", errors="replace"), alt.decode("utf-8", errors="replace"))
    if not entries:
        raise ValueError("The OFAC download had no entities or individuals.")
    return entries, sha256(sdn, alt)


def ofac(current) -> Release | None:
    entries, digest = download_ofac()
    if _unchanged(current, digest):
        return None
    return Release(f"{SDN_URL} + ALT.CSV", digest, clock.now().date(), entries)


def ofac_fallback() -> Release:
    """The OFAC file shipped in the repo, for a fresh database that can't reach the Treasury."""
    entries, dated = sanctions.read(sanctions.DATA_FILE)
    return Release(f"repo: onboarding/rules/data/{sanctions.DATA_FILE.name}",
                   sha256(sanctions.DATA_FILE.read_bytes()), date.fromisoformat(dated) if dated else None, entries)


# --- GST registry (simulated; the repo file, #99) ------------------------------------------


def gst(current) -> Release | None:
    data = gst_registry.DATA_FILE.read_bytes()
    digest = sha256(data)
    if _unchanged(current, digest):
        return None
    entries, dated = gst_registry.read(gst_registry.DATA_FILE)
    return Release(f"repo: onboarding/rules/data/{gst_registry.DATA_FILE.name}", digest,
                   date.fromisoformat(dated) if dated else None, entries)


# --- RBI IFSC (Razorpay releases) -----------------------------------------------------------

IFSC_RELEASES = "https://api.github.com/repos/razorpay/ifsc/releases/latest"
IFSC_LATEST = "https://github.com/razorpay/ifsc/releases/latest"  # redirects to .../releases/tag/<tag>
IFSC_DOWNLOAD = "https://github.com/razorpay/ifsc/releases/download/{tag}/{asset}"
IFSC_ASSET = "IFSC.csv"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # the redirect comes back as an HTTPError carrying its Location


def latest_tag_from_redirect() -> str:
    """The latest release's tag from github.com's redirect (not counted against the API's limit)."""
    request = urllib.request.Request(IFSC_LATEST, method="HEAD", headers={"User-Agent": USER_AGENT})
    try:
        urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT)  # noqa: S310
    except urllib.error.HTTPError as redirect:
        location = redirect.headers.get("Location") or ""
        if redirect.code in (301, 302, 303, 307, 308) and "/releases/tag/" in location:
            return location.rsplit("/releases/tag/", 1)[1].strip("/")
        raise
    raise ValueError("github.com didn't redirect to the latest IFSC release.")


def latest_ifsc_release() -> dict:
    """The latest release as the API describes it; if the API refuses (rate limit), the tag and
    the asset's download URL alone (no publication date)."""
    try:
        with _open(IFSC_RELEASES, accept="application/vnd.github+json") as response:
            return json.load(response)
    except urllib.error.HTTPError as refused:
        if refused.code not in (403, 429):
            raise
    tag = latest_tag_from_redirect()
    url = IFSC_DOWNLOAD.format(tag=tag, asset=IFSC_ASSET)
    return {"tag_name": tag, "assets": [{"name": IFSC_ASSET, "browser_download_url": url}]}


def _cut(value, size: int) -> str:
    return (value or "").strip()[:size]


def parse_ifsc(lines: Iterable[str]) -> Iterator[IfscRow]:
    """IFSC.csv rows (BANK, IFSC, BRANCH, CENTRE, DISTRICT, STATE, ADDRESS, …, CITY, …, MICR, …).

    Keeps only what checks and reviewers need. A row with no bank name takes the IFSC's
    4-letter bank code.
    """
    for row in csv.DictReader(lines):
        code = _cut(row.get("IFSC"), 11).upper()
        if len(code) != 11:
            continue
        yield IfscRow(code, _cut(row.get("BANK"), 200) or code[:4], _cut(row.get("BRANCH"), 300),
                      _cut(row.get("CITY") or row.get("CENTRE"), 200), _cut(row.get("STATE"), 100),
                      _cut(row.get("MICR"), 20))


def _stream_ifsc(url: str) -> Iterator[IfscRow]:
    with _open(url) as response:
        yield from parse_ifsc(io.TextIOWrapper(response, encoding="utf-8", errors="replace", newline=""))


def ifsc(current) -> Release | None:
    release = latest_ifsc_release()
    tag = release.get("tag_name") or ""
    if not tag:
        raise ValueError("The IFSC release has no tag.")
    if _unchanged(current, tag):
        return None
    asset = next((a for a in release.get("assets", []) if a.get("name") == IFSC_ASSET), None)
    if asset is None:
        raise ValueError(f"The IFSC release {tag} has no {IFSC_ASSET}.")
    published = (release.get("published_at") or "")[:10]
    url = asset["browser_download_url"]
    return Release(url, tag, date.fromisoformat(published) if published else None, _stream_ifsc(url))
