"""The rules engine (issue 2.4, design.pdf §6).

Every check is a named, registered function. ``run()`` runs **every** check, in
stage order, on the **complete** submission (AGENTS.md invariants 1 and 3), stores
one ``CheckResult`` per check, then decides the status:

    reject  > review > fix > approved      (warn and n/a count as a pass)

Writing a check::

    @check("FORMAT_PAN", Stage.FORMAT, title="PAN format",
           rule="The PAN is 5 letters, 4 digits, 1 letter; otherwise → fix.",
           authority="Income Tax Department (PAN structure)", kind="Structure",
           outcomes=("pass", "na", "fix"), packs=("IN",))
    def format_pan(ctx):
        if ok:
            return passed("PAN is 10 characters in the right pattern.")
        return fix(_("Your PAN should look like ABCDE1234F."), "PAN fails the pattern.", fields=["tax_ids"])

The catalogue fields (#93) say what the check tests and on whose authority; they are shown on
``/checks/`` and beside every result. ``outcomes`` lists every outcome the check can return, and a
run fails if it returns another, so the catalogue never drifts from the code.

Each check also declares what it reads (#94): ``reads`` (Submission fields, ``tax_ids.<TYPE>``,
``vendor.<field>`` or ``holds``; or a callable ``ctx -> names`` when the pack decides), ``documents``
(doc types, or ``"*"`` for every document in use), ``lists`` (reference list kinds) and ``database``
(what stage 5 compares against). ``run()`` snapshots those values into ``CheckResult.inputs``.

A check returns a ``Result``. ``vendor_message`` is shown to the vendor (fix items
only, in their language); ``internal_note`` is for the team. Review and reject
reasons never reach the vendor (invariant 5).

The run is live from the invite: until a documents email has arrived, checks
marked ``needs_documents`` wait (no row is stored) and no status is decided.
"""

import time
from dataclasses import dataclass, field
from datetime import datetime

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.utils import translation

from .. import clock, reference
from ..audit import record
from ..models import CheckResult, Decision, Document, DocumentType, Outcome, RunRecord, Stage, Submission, Vendor
from .packs import RulePack, pack_for, tax_value

# --- Results ----------------------------------------------------------------------------


@dataclass
class Result:
    outcome: str
    vendor_message: str = ""
    internal_note: str = ""
    fields: list[str] = field(default_factory=list)
    evidence: dict = field(default_factory=dict)


def passed(note="", **evidence) -> Result:
    return Result(Outcome.PASS, internal_note=note, evidence=evidence)


def na(reason, **evidence) -> Result:
    """Not applicable: the check had nothing to test (another pack, a blank value, nothing read).

    Its own outcome, so "checked and fine" never looks like "not checked" (#92). It counts as
    a pass when the status is decided. ``reason`` says why, for the team.
    """
    return Result(Outcome.NA, internal_note=reason, evidence=evidence)


def warn(vendor_message, note, *, fields=(), **evidence) -> Result:
    return Result(Outcome.WARN, str(vendor_message), note, list(fields), evidence)


def fix(vendor_message, note, *, fields=(), **evidence) -> Result:
    return Result(Outcome.FIX, str(vendor_message), note, list(fields), evidence)


def review(note, *, fields=(), **evidence) -> Result:
    """Internal only: the vendor never sees why (invariant 5)."""
    return Result(Outcome.REVIEW, "", note, list(fields), evidence)


def reject(note, *, fields=(), **evidence) -> Result:
    """Internal only: the rejection email gives a generic reason (invariant 5)."""
    return Result(Outcome.REJECT, "", note, list(fields), evidence)


# --- Registry ---------------------------------------------------------------------------


# What kind of evidence a check rests on (design.pdf §7). A check may combine two ("List / Structure").
KINDS = {
    "Structure": "The value is well formed by its issuer's published rules (pattern, check digit, checksum).",
    "List": "The value is (or isn't) in a list an authority publishes, as of that list's dated version.",
    "Document": "The value matches what the issuer printed on the vendor's own document, as read.",
    "Own records": "The value is consistent with this vendor's earlier versions and every other vendor we hold.",
    "Policy": "The buyer's rule pack: what is required, and which mismatches block or only warn.",
}
PACKS = ("IN", "GENERIC")  # rule pack codes (packs.INDIA, packs.GENERIC)


@dataclass(frozen=True)
class Check:
    code: str
    stage: int
    func: object
    title: str
    needs_documents: bool = False
    # The catalogue (#93): what the check tests, on whose authority, and what it can return.
    rule: str = ""
    authority: str = ""
    kind: str = ""
    outcomes: tuple = tuple(Outcome.values)
    packs: tuple = PACKS
    # What it reads (#94), snapshotted into CheckResult.inputs.
    reads: object = ()  # names, or a callable ctx -> names
    documents: object = ()  # doc types, or "*" for every document in use (unrecognised included)
    lists: tuple = ()  # ReferenceList kinds
    database: str = ""  # what stage 5 compares against

    @property
    def kinds(self) -> list[str]:
        return [k.strip() for k in self.kind.split("/") if k.strip()]

    @property
    def fails_with(self) -> list[str]:
        """The outcomes that stop an approval (fix, review, reject), most severe last."""
        return [o for o in (Outcome.FIX, Outcome.REVIEW, Outcome.REJECT) if o in self.outcomes]


REGISTRY: list[Check] = []


def check(code: str, stage: int, *, title: str, rule: str, authority: str, kind: str, outcomes,
          packs=PACKS, reads=(), documents=(), lists=(), database: str = "", needs_documents: bool = False):
    """Register a check. Codes are unique, UPPER_SNAKE, and never reused for another meaning.

    ``rule`` is the plain-language rule with what happens when it fails, ``authority`` the
    authority or source behind it, ``kind`` one of ``KINDS`` (or two, "List / Structure"),
    ``outcomes`` every outcome it can return and ``packs`` the rule packs it applies to.
    ``reads``, ``documents``, ``lists`` and ``database`` say what it reads (#94).
    """
    outcomes = tuple(outcomes)
    if not rule or not authority:
        raise ValueError(f"Check {code} needs a rule and an authority.")
    if unknown := [k for k in kind.split("/") if k.strip() not in KINDS]:
        raise ValueError(f"Check {code}: unknown kind {unknown}.")
    if not outcomes or any(o not in Outcome.values for o in outcomes):
        raise ValueError(f"Check {code}: outcomes must be among {Outcome.values}.")
    if not packs or any(p not in PACKS for p in packs):
        raise ValueError(f"Check {code}: packs must be among {PACKS}.")

    def decorator(func):
        if any(existing.code == code for existing in REGISTRY):
            raise ValueError(f"Check {code} is registered twice.")
        REGISTRY.append(Check(code, int(stage), func, title, needs_documents, rule, authority, kind, outcomes,
                              tuple(packs), reads if callable(reads) else tuple(reads),
                              documents if documents == "*" else tuple(documents), tuple(lists), database))
        return func

    return decorator


def checks() -> list[Check]:
    """Every registered check in stage order (registration order within a stage)."""
    return sorted(REGISTRY, key=lambda c: c.stage)


def get_check(code: str) -> Check | None:
    return next((c for c in REGISTRY if c.code == code), None)


# --- Context ----------------------------------------------------------------------------


@dataclass
class Context:
    """Everything a check may read. Checks never query or write the database themselves,
    except stage 5 (risk), which compares against the database as it is now. Reference
    lists are read through ``lists``: the versions pinned when the run started (#88)."""

    submission: Submission
    previous: Submission | None
    vendor: Vendor
    pack: RulePack
    documents: dict[str, Document]  # latest usable document per type
    unrecognised: list[Document]  # this version's attachments with no known type in the file name
    held: list[Document]  # from an unknown sender, not processed until confirmed
    now: datetime
    documents_in: bool = False  # a documents email from the invited address has arrived
    holds: list = field(default_factory=list)  # SenderHold rows: pending, confirmed, declined, expired (4.4)
    lists: reference.Lists = field(default_factory=lambda: reference.Lists({}))  # OFAC and IFSC versions (#88)

    def tax(self, tax_type: str) -> str:
        return tax_value(self.submission, tax_type)

    def previous_tax(self, tax_type: str) -> str:
        return tax_value(self.previous, tax_type) if self.previous else ""

    @staticmethod
    def reading(document):
        """What was read from ``document`` at intake (11.2), or None (made outside intake)."""
        return reading_of(document)


def reading_of(document):
    try:
        return document.reading
    except ObjectDoesNotExist:
        return None


def build_context(submission: Submission) -> Context:
    vendor = submission.vendor
    docs = list(vendor.documents.select_related("reading").order_by("-created_at", "-pk"))
    latest = {}
    for doc in docs:
        if not doc.held and doc.doc_type != DocumentType.UNKNOWN and doc.doc_type not in latest:
            latest[doc.doc_type] = doc
    return Context(
        submission=submission,
        previous=vendor.submissions.filter(version__lt=submission.version).order_by("-version").first(),
        vendor=vendor,
        pack=pack_for(submission.country),
        documents=latest,
        # An unrecognised file counts only for the version it arrived with: once the vendor
        # sends it again, correctly named, the old one stops asking for a fix.
        unrecognised=[d for d in docs if not d.held and d.doc_type == DocumentType.UNKNOWN
                      and d.submission_id in (submission.pk, None)],
        held=[d for d in docs if d.held],
        now=clock.now(),
        documents_in=any(not d.held for d in docs),
        holds=holds_for(submission),
        lists=reference.snapshot(),
    )


def holds_for(submission: Submission) -> list:
    """The sender holds a run weighs (4.4): every hold, or after an approval only those made since.

    Once a vendor is approved (a reviewer may have approved past a declined sender), later
    runs (renewals, a lapse and its corrections, 7.3) count only holds made since the latest
    approval before this run.
    """
    vendor = submission.vendor
    holds = vendor.sender_holds.order_by("created_at", "pk")
    approved = vendor.decisions.filter(status=Decision.Status.APPROVED, created_at__lte=submission.created_at)         .order_by("-created_at", "-pk").values_list("created_at", flat=True).first()
    if approved is not None:
        holds = holds.filter(created_at__gt=approved)
    return list(holds)


# --- Decision ---------------------------------------------------------------------------

S = Decision.Status


def decide(outcomes) -> str:
    """The first rule that applies sets the status (design.pdf §6)."""
    outcomes = set(outcomes)
    if Outcome.REJECT in outcomes:
        return S.REJECTED
    if Outcome.REVIEW in outcomes:
        return S.UNDER_REVIEW
    if Outcome.FIX in outcomes:
        return S.ACTION_NEEDED
    return S.APPROVED


# The line of the status rule that applied (#95), and the outcome that sets each status.
RULES = {
    S.REJECTED: "Rejected: at least one check returned reject.",
    S.UNDER_REVIEW: "Under review: no check rejected, at least one returned review.",
    S.ACTION_NEEDED: "Action needed: no reject or review, at least one fix.",
    S.APPROVED: "Approved: no check returned reject, review or fix (warn and n/a count as a pass).",
}
WAITING_RULE = "No status yet: the checks that read documents wait for the first documents email."
DECIDING = {S.REJECTED: Outcome.REJECT, S.UNDER_REVIEW: Outcome.REVIEW, S.ACTION_NEEDED: Outcome.FIX}


def deciding(results, status) -> list[str]:
    """The check codes that set ``status``: every check with the deciding outcome; none for an approval."""
    outcome = DECIDING.get(status)
    return [r.code for r in results if outcome and r.outcome == outcome]


def coverage(results) -> dict[str, dict[str, int]]:
    """{stage: {outcome: count}} for every stage that ran, outcomes with a count only (#95)."""
    counts: dict[str, dict[str, int]] = {}
    for r in results:
        stage = counts.setdefault(str(r.stage), {})
        stage[r.outcome] = stage.get(r.outcome, 0) + 1
    return counts


# What happens once a status is decided, after the commit (emails, archive). Later
# issues register theirs: approved (2.7), action needed (3.1), rejected (4.2), review (4.3).
HANDLERS: dict[str, list] = {status: [] for status in S.values}


def on_decision(status):
    """Register ``func(vendor, decision)`` to run after a decision with ``status`` commits."""

    def decorator(func):
        HANDLERS[status].append(func)
        return func

    return decorator


# --- Run --------------------------------------------------------------------------------


@dataclass
class RunResult:
    submission: Submission
    results: list[CheckResult]
    waiting: list[Check]  # checks that wait for documents
    decision: Decision | None

    @property
    def waiting_for_documents(self) -> bool:
        return self.decision is None


def run(submission: Submission, *, trigger: str, actor="system", source: dict | None = None) -> RunResult:
    """Run every check on ``submission`` and decide the status.

    Call inside or outside a transaction; the results, the decision, the run record (what
    triggered it, ``source``: the emails, staged corrections or sender hold it answers; the
    rules version; the checks that set the status), the vendor's status and their audit
    events commit together, and side effects (emails) run after the commit.
    """
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=submission.vendor_id)
        submission.vendor = vendor
        if submission.check_results.exists():
            raise ValueError(f"{submission} has already run; a re-run needs a new version.")
        ctx = build_context(submission)
        waiting_for_documents = not ctx.documents_in
        results, waiting = [], []
        with translation.override(vendor.language):
            for registered in checks():
                if registered.needs_documents and waiting_for_documents:
                    waiting.append(registered)
                    continue
                results.append(_run_one(registered, ctx))

        if results and not waiting_for_documents:
            from ..archive import summarise  # the archive imports the Gmail service

            summarise(submission, ctx, results)  # the archive summary of every document in use (11.6)
        counts = {o: sum(r.outcome == o for r in results) for o in Outcome.values}
        decision = None
        status = "" if waiting_for_documents else decide(r.outcome for r in results)
        codes = deciding(results, status)
        RunRecord.objects.create(
            submission=submission, trigger=trigger, actor=getattr(actor, "email", None) or str(actor),
            source=source or {}, rules_version=settings.RULES_VERSION, status=status,
            rule=RULES.get(status, WAITING_RULE), deciding=codes, coverage=coverage(results),
        )
        if waiting_for_documents:
            _set_status(vendor, Vendor.Status.SUBMITTED, actor)
        else:
            decision = Decision.objects.create(vendor=vendor, submission=submission, status=status)
            record("decision.made", actor="system", target=decision, after={
                "status": status, "version": submission.version, "counts": counts, "deciding": codes,
            })
            _set_status(vendor, status, actor)
            transaction.on_commit(lambda: after_decision(vendor, decision))
        record("pipeline.ran", actor=actor, target=submission, after={
            "trigger": trigger, "version": submission.version, "counts": counts, "source": source or {},
            "rules_version": settings.RULES_VERSION, "waiting_for_documents": waiting_for_documents,
            "waiting": [c.code for c in waiting],
            "duration_us": sum(r.duration_us for r in results),
        })
    return RunResult(submission, results, waiting, decision)


def _run_one(registered: Check, ctx: Context) -> CheckResult:
    started = time.perf_counter()
    result = registered.func(ctx)
    elapsed = time.perf_counter() - started
    if not isinstance(result, Result) or result.outcome not in Outcome.values:
        raise TypeError(f"Check {registered.code} must return a Result, got {result!r}.")
    if result.outcome not in registered.outcomes:
        raise TypeError(f"Check {registered.code} returned {result.outcome!r}, which its catalogue entry doesn't "
                        f"declare ({', '.join(registered.outcomes)}).")
    return CheckResult.objects.create(
        submission=ctx.submission,
        inputs=inputs(registered, ctx),
        stage=registered.stage,
        code=registered.code,
        outcome=result.outcome,
        fields=result.fields,
        vendor_message=result.vendor_message if result.outcome in (Outcome.FIX, Outcome.WARN) else "",
        internal_note=result.internal_note,
        evidence=result.evidence,
        duration_us=max(1, round(elapsed * 1_000_000)),
    )


# --- What a check read (#94) -------------------------------------------------------------


def inputs(registered: Check, ctx: Context) -> dict:
    """Snapshot what ``registered`` declares it reads, as it stood for this run."""
    names = registered.reads(ctx) if callable(registered.reads) else registered.reads
    snapshot = {}
    if names:
        snapshot["fields"] = {name: _value(ctx, name) for name in dict.fromkeys(names)}
    if registered.documents:
        if registered.documents == "*":
            in_use = [*ctx.documents.items(), *((d.doc_type, d) for d in ctx.unrecognised)]
        else:
            in_use = [(t, ctx.documents[t]) for t in registered.documents if t in ctx.documents]
        snapshot["documents"] = [_document(doc_type, document) for doc_type, document in in_use]
    if registered.lists:
        snapshot["lists"] = {kind: ctx.lists.label(kind) for kind in registered.lists}
    if registered.database:
        snapshot["database"] = registered.database
    return snapshot


def _value(ctx: Context, name: str):
    if name.startswith("tax_ids."):
        return ctx.tax(name.removeprefix("tax_ids.")) or None
    if name.startswith("vendor."):
        return getattr(ctx.vendor, name.removeprefix("vendor."))
    if name == "holds":
        return [{"sender": h.sender, "status": h.status} for h in ctx.holds]
    value = getattr(ctx.submission, name)
    return None if value in ("", None) else value


def _document(doc_type: str, document: Document) -> dict:
    entry = {"type": doc_type, "filename": document.filename, "sha256": document.sha256, "size": document.size,
             "format": document.file_format, "received_at": document.created_at}
    reading = reading_of(document)
    entry["reading"] = None if reading is None else {
        "status": reading.status, "reason": reading.reason, "source": reading.source, "engine": reading.engine,
        "pages": reading.pages, "type_read": reading.type_read,
    }
    return entry


def _set_status(vendor, status, actor):
    from ..pipeline import set_status  # pipeline imports the engine

    set_status(vendor, status, actor="system")  # the system decides; a vendor only triggers runs


def after_decision(vendor, decision):
    """Run the handlers registered for ``decision.status`` (after the commit; reviewer decisions too)."""
    for handler in HANDLERS.get(decision.status, []):
        handler(vendor, decision)


# --- Reading results (status page, tracker, step-through) --------------------------------

STAGE_ORDER = [Stage(value) for value in sorted(Stage.values)]
SEVERITY = {Outcome.NA: -1, Outcome.PASS: 0, Outcome.WARN: 1, Outcome.FIX: 2, Outcome.REVIEW: 3, Outcome.REJECT: 4}


@dataclass
class StageView:
    stage: Stage
    results: list[CheckResult]
    waiting: bool  # some of its checks wait for documents (or nothing has run yet)
    has_checks: bool

    @property
    def counter(self) -> str:
        return f"{self.stage.value + 1}/{len(STAGE_ORDER)}"

    @property
    def outcome(self) -> str | None:
        """The stage's worst outcome, or None while waiting or without checks.

        N/A ranks below pass: a stage with a pass and an n/a shows pass; only a stage where
        every check was n/a shows n/a."""
        if not self.results:
            return None
        return max((r.outcome for r in self.results), key=lambda o: SEVERITY[o])


def stage_views(submission: Submission | None) -> list[StageView]:
    """The six stages of ``submission``'s run; every stage waits when there is no submission."""
    results = list(submission.check_results.order_by("stage", "id")) if submission else []
    ran = {r.code for r in results}
    views = []
    for stage in STAGE_ORDER:
        registered = [c for c in REGISTRY if c.stage == stage]
        stage_results = [r for r in results if r.stage == stage]
        waiting = submission is None or any(c.code not in ran for c in registered)
        views.append(StageView(stage, stage_results, waiting, bool(registered)))
    return views
