"""Reference lists (issue #88, design.pdf §6 Reference lists, §15): the OFAC SDN list, the RBI
IFSC list and the simulated GST registry (#99, a CSV in the repo), stored in Postgres as dated versions.

    reference.refresh_all()   # the daily job's ``lists`` step
    reference.seed()          # a fresh database: import whatever is missing (OFAC falls back to the repo file)
    lists = reference.snapshot()   # the versions a run reads (engine.build_context)

A list is imported only when its source changed (``sources``); an unchanged check moves the
version's ``checked_at``. Each import is one transaction: the new version and its rows, the
old version superseded with its rows deleted (its header stays, so evidence can name it),
and a ``reference_list.imported`` audit event. A failed refresh keeps the last good version
and is audited as ``reference_list.refresh_failed``. Runs never download: checks read the
pinned version and record it in their evidence.
"""

import logging
from dataclasses import dataclass, field
from itertools import batched

from django.conf import settings
from django.db import transaction

from .. import clock
from ..audit import record
from ..models import AuditEvent, GstinEntry, IfscEntry, ReferenceList, SanctionEntry
from ..rules import sanctions
from . import sources

logger = logging.getLogger(__name__)

K = ReferenceList.Kind
KINDS = (K.OFAC, K.IFSC, K.GST)
MODELS = {K.OFAC: SanctionEntry, K.IFSC: IfscEntry, K.GST: GstinEntry}
SANCTION_KINDS = (K.OFAC,)
BATCH = 5000


def current(kind) -> ReferenceList | None:
    return ReferenceList.objects.filter(kind=kind, status=ReferenceList.Status.CURRENT).first()


# --- Import --------------------------------------------------------------------------------


def _row(version, item):
    if version.kind == K.GST:
        return GstinEntry(list=version, gstin=item.gstin, legal_name=item.legal_name[:300],
                          trade_name=item.trade_name[:300], state=item.state[:100], status=item.status[:20],
                          registered_on=item.registered_on)
    if version.kind == K.IFSC:
        return IfscEntry(list=version, ifsc=item.ifsc, bank=item.bank, branch=item.branch, city=item.city,
                         state=item.state, micr=item.micr)
    return SanctionEntry(list=version, ent_num=item.ent_num[:20], type=item.type[:40], program=item.program[:200],
                         name=item.name[:500], alias=item.alias, key=sanctions.key(item.name)[:500])


def install(kind, release: sources.Release) -> ReferenceList:
    """Store ``release`` as the current version of ``kind``, in one transaction."""
    model = MODELS[kind]
    with transaction.atomic():
        previous = current(kind)
        if previous is not None:
            previous.status = ReferenceList.Status.SUPERSEDED
            previous.save(update_fields=["status"])
            model.objects.filter(list=previous).delete()
        now = clock.now()
        version = ReferenceList.objects.create(
            kind=kind, source=release.source[:300], source_version=release.source_version[:100],
            published_on=release.published_on, created_at=now, checked_at=now,
        )
        rows = 0
        for chunk in batched(release.rows, BATCH):
            model.objects.bulk_create([_row(version, item) for item in chunk])
            rows += len(chunk)
        if not rows:
            raise ValueError(f"The new {version.get_kind_display()} list has no rows.")
        version.rows = rows
        version.save(update_fields=["rows"])
        record("reference_list.imported", target=version,
               before={"version": previous.label, "rows": previous.rows} if previous else None,
               after={"kind": kind, "version": version.label, "source": version.source,
                      "source_version": version.source_version, "rows": rows})
    return version


def refresh(kind) -> str:
    """Import ``kind`` if its source changed. Returns what happened; raises if the source fails."""
    existing = current(kind)
    release = getattr(sources, kind)(existing)
    if release is None and existing is None:
        return "not imported (the source has nothing)"
    if release is None:
        existing.checked_at = clock.now()
        existing.save(update_fields=["checked_at"])
        return f"unchanged ({existing.label})"
    return f"imported {install(kind, release).label}"


def _failed(kind, exc) -> str:
    logger.exception("Reference list %s failed to refresh", kind)
    error = f"{type(exc).__name__}: {exc}"
    with transaction.atomic():
        existing = current(kind)
        record("reference_list.refresh_failed", target=existing,
               after={"kind": kind, "error": error, "kept": existing.label if existing else None})
    return error


@dataclass
class Refreshed:
    done: dict = field(default_factory=dict)  # kind → what happened
    failed: dict = field(default_factory=dict)  # kind → error


def refresh_all(kinds=KINDS) -> Refreshed:
    """Refresh every list; one failing doesn't stop the others (the daily job's ``lists`` step)."""
    result = Refreshed()
    for kind in kinds:
        try:
            result.done[kind] = refresh(kind)
        except Exception as exc:  # a list's source failing must not stop the rest
            result.failed[kind] = _failed(kind, exc)
    return result


def seed(kinds=KINDS) -> Refreshed:
    """Import every list that has no version yet (a fresh database). OFAC falls back to the
    repo file when the Treasury can't be reached; the others are reported as failed."""
    result = Refreshed()
    for kind in kinds:
        if current(kind) is not None:
            result.done[kind] = f"kept ({current(kind).label})"
            continue
        try:
            result.done[kind] = refresh(kind)
        except Exception as exc:
            error = _failed(kind, exc)
            if kind == K.OFAC:
                result.done[kind] = f"imported {install(kind, sources.ofac_fallback()).label} from the repo file"
            else:
                result.failed[kind] = error
    return result


# --- Reading -------------------------------------------------------------------------------


@dataclass
class Lists:
    """The versions one run reads, pinned when the run starts (design.pdf §7, Snapshot)."""

    versions: dict  # kind → ReferenceList or None

    def get(self, kind) -> ReferenceList | None:
        return self.versions.get(kind)

    def label(self, kind) -> str | None:
        version = self.get(kind)
        return version.label if version else None

    def ifsc(self, code: str) -> IfscEntry | None:
        version = self.get(K.IFSC)
        if version is None or not code:
            return None
        return IfscEntry.objects.filter(list=version, ifsc=code.upper()).first()

    def gstin(self, code: str) -> GstinEntry | None:
        """The GSTIN's row on the simulated GST registry version in use (#99)."""
        version = self.get(K.GST)
        if version is None or not code:
            return None
        return GstinEntry.objects.filter(list=version, gstin=code.upper()).first()

    @property
    def sanction_lists(self) -> list[ReferenceList]:
        return [v for kind in SANCTION_KINDS if (v := self.get(kind)) is not None]

    def sanctions(self, name: str) -> list[SanctionEntry]:
        """Entries whose key equals the name's, primary names before aliases."""
        key, lists = sanctions.key(name), self.sanction_lists
        if not key or not lists:
            return []
        found = SanctionEntry.objects.filter(list__in=lists, key=key).select_related("list")
        order = {kind: i for i, kind in enumerate(SANCTION_KINDS)}
        return sorted(found, key=lambda e: (order[e.list.kind], e.alias, e.ent_num))

    def near_sanctions(self, name: str) -> list["NearHit"]:
        """Near matches for ``name`` (#89, ``rules.sanctions.near``), best first: every listed word
        present as it is ("all words") before close words ("similar"), higher scores first, primary
        names before aliases."""
        if not sanctions.key(name):
            return []
        found = {}
        for version in self.sanction_lists:
            found.update({pk: (how, score) for pk, how, score in sanctions.near(name, _near_index(version))})
        hits = [NearHit(entry, *found[entry.pk])
                for entry in SanctionEntry.objects.filter(pk__in=found).select_related("list")]
        order = {kind: i for i, kind in enumerate(SANCTION_KINDS)}
        return sorted(hits, key=lambda h: (h.how != "all words", -h.score, order[h.entry.list.kind], h.entry.alias,
                                           h.entry.ent_num))


@dataclass(frozen=True)
class NearHit:
    entry: SanctionEntry
    how: str  # "all words" or "similar"
    score: float  # the weakest listed word's Jaro-Winkler score (1.0: every word present as it is)


# (version pk, source version, rows) → rules.sanctions.NearIndex: one list version's names indexed
# by word in memory (~36k OFAC names, a few MB). Only the latest two versions are kept.
_NEAR_CACHE: dict = {}


def _near_index(version) -> sanctions.NearIndex:
    cache_key = (version.pk, version.source_version, version.rows)
    if cache_key not in _NEAR_CACHE:
        rows = SanctionEntry.objects.filter(list=version).order_by("pk").values_list("pk", "key")
        while len(_NEAR_CACHE) >= 2:
            _NEAR_CACHE.pop(next(iter(_NEAR_CACHE)))
        _NEAR_CACHE[cache_key] = sanctions.build_index(rows.iterator())
    return _NEAR_CACHE[cache_key]


def snapshot() -> Lists:
    return Lists({kind: current(kind) for kind in KINDS})


# --- Telemetry -----------------------------------------------------------------------------


@dataclass
class ListStatus:
    kind: str
    name: str
    version: ReferenceList | None
    last_failure: AuditEvent | None
    overdue: bool


def status() -> list[ListStatus]:
    """Each list's version in use, its last check and last failure, and whether a refresh is overdue."""
    now, found = clock.now(), []
    for kind in KINDS:
        version = current(kind)
        failures = AuditEvent.objects.filter(action="reference_list.refresh_failed", after__kind=kind)
        if version is not None:
            failures = failures.filter(created_at__gt=version.checked_at)
        found.append(ListStatus(
            kind=kind, name=K(kind).label, version=version,
            last_failure=failures.order_by("-created_at", "-pk").first(),
            overdue=version is None or now - version.checked_at > settings.REFERENCE_LIST_OVERDUE,
        ))
    return found
