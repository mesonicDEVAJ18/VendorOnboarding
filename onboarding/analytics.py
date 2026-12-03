"""The analytics page's numbers (issue 4.6, design.pdf §10).

Four groups, every number read from the records as they are now:

- Pipeline: onboardings by status, approval rate, first-time-right rate.
- Speed: median time from invite to decision, vendor response time, reviewer response time.
- Problems: most common failure reasons, fraud signals caught, resubmissions per vendor.
- Telemetry: time per pipeline stage, emails sent and failed, Gmail API errors, documents read
  vs not read, the reference lists.

Definitions:

- Approval rate: approved out of every finished onboarding (approved, rejected, auto-closed).
- First-time-right: vendors whose first decision was the system's approval, out of every
  vendor with a decision.
- Vendor response: from each time we asked the vendor something (the invite, every
  action-needed decision) to the vendor's next action in the audit trail. Requests still
  unanswered don't count.
- Reviewer response: from a vendor entering review (the first of an unbroken run of
  under-review decisions) to the reviewer's decision.
- Fraud signals: vendors caught by a duplicate (RISK_DUPLICATE_BANK / _TAX_ID), a bank, PAN
  or GSTIN change (RISK_DETAILS_CHANGED) or documents from an unknown sender (SenderHold).
- Gmail API errors: every EmailLog that failed, sending (out) or reading the inbox (in).
- Documents read: every attachment is read at intake (epic #84) and keeps one DocumentReading:
  read (by text layer or OCR) or not read with its reason. A document with no reading was
  stored before reading existed or outside intake.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from statistics import mean, median

from django.db.models import Count, Min, Sum

from . import reference, tracker
from .models import (
    AuditEvent,
    CheckResult,
    Decision,
    Document,
    DocumentReading,
    EmailLog,
    Outcome,
    SenderHold,
    Stage,
    Submission,
    Vendor,
)
from .rules.checks.stage5 import RESUBMISSION_KINDS
from .rules.engine import SEVERITY, STAGE_ORDER, get_check

S = Vendor.Status
FAILING = (Outcome.FIX, Outcome.REVIEW, Outcome.REJECT)
TOP_REASONS = 10
RECENT_ERRORS = 5
TOP_UNREAD_REASONS = 5

DUPLICATE_CODES = ("RISK_DUPLICATE_BANK", "RISK_DUPLICATE_TAX_ID")
BANK_SWAP_CODES = ("RISK_DETAILS_CHANGED",)
OTHER_RISK_CODES = (
    "RISK_PREVIOUSLY_REJECTED", "RISK_DOCUMENT_REUSED", "RISK_SHARED_CONTACT", "RISK_SANCTIONS", "RISK_RESUBMISSIONS",
)
RESUBMISSION_BUCKETS = ("0", "1", "2", "3", "4+")


def _pct(part: int, whole: int) -> int | None:
    return round(100 * part / whole) if whole else None


def _share(part, whole) -> int:
    """A bar's width in percent of the largest value (0 when there is nothing)."""
    return round(100 * part / whole) if whole else 0


@dataclass
class Bar:
    """One row of a bar list: a label, its number, the bar's width (%) and a note."""

    label: str
    value: int | str
    width: int
    note: str = ""
    code: str = ""
    alert: bool = False


@dataclass
class Median:
    """A median duration as (value, unit) for the KPI component, plus its sample size."""

    value: str
    unit: str
    count: int

    @classmethod
    def of(cls, deltas: list[timedelta]) -> "Median":
        if not deltas:
            return cls("—", "", 0)
        value, unit = tracker._duration(median(deltas))
        return cls(value, unit, len(deltas))


# --- Pipeline -----------------------------------------------------------------------------


@dataclass
class Pipeline:
    total: int
    by_status: list[Bar]
    finished: int
    approval_rate: int | None
    decided: int
    first_time_right: int
    first_time_right_rate: int | None


def pipeline() -> Pipeline:
    counts = dict(Vendor.objects.order_by().values_list("status").annotate(n=Count("pk")))
    total = sum(counts.values())
    top = max(counts.values(), default=0)
    by_status = [Bar(label, counts.get(value, 0), _share(counts.get(value, 0), top), code=value)
                 for value, label in S.choices]
    finished = sum(counts.get(s, 0) for s in tracker.FINAL)

    first = {}
    for vendor_id, status, decided_by in (Decision.objects.order_by("created_at", "pk")
                                          .values_list("vendor", "status", "decided_by")):
        first.setdefault(vendor_id, (status, decided_by))
    right = sum(status == S.APPROVED and decided_by is None for status, decided_by in first.values())
    return Pipeline(
        total=total, by_status=by_status, finished=finished,
        approval_rate=_pct(counts.get(S.APPROVED, 0), finished),
        decided=len(first), first_time_right=right, first_time_right_rate=_pct(right, len(first)),
    )


# --- Speed --------------------------------------------------------------------------------


@dataclass
class Speed:
    to_decision: Median
    vendor_response: Median
    reviewer_response: Median


def decision_times() -> list[timedelta]:
    """Invite → each vendor's first final decision (as the tracker's KPI)."""
    firsts = dict(Decision.objects.filter(status__in=tracker.FINAL).order_by().values("vendor")
                  .annotate(at=Min("created_at")).values_list("vendor", "at"))
    invited = dict(Vendor.objects.filter(pk__in=firsts).values_list("pk", "created_at"))
    return [at - invited[pk] for pk, at in firsts.items() if pk in invited]


def vendor_responses() -> list[timedelta]:
    """Each request to a vendor (invite, action-needed decision) → the vendor's next action."""
    asks: dict[int, list[datetime]] = defaultdict(list)
    for pk, created in Vendor.objects.values_list("pk", "created_at"):
        asks[pk].append(created)
    for pk, created in Decision.objects.filter(status=S.ACTION_NEEDED).values_list("vendor", "created_at"):
        asks[pk].append(created)
    acts: dict[int, list[datetime]] = defaultdict(list)
    for pk, created in (AuditEvent.objects.filter(actor_type=AuditEvent.Actor.VENDOR, vendor__isnull=False)
                        .order_by("created_at", "pk").values_list("vendor", "created_at")):
        acts[pk].append(created)

    out = []
    for pk, times in asks.items():
        replies = acts.get(pk, [])
        for asked in times:
            reply = next((at for at in replies if at >= asked), None)
            if reply is not None:
                out.append(reply - asked)
    return out


def reviewer_responses() -> list[timedelta]:
    """Each stretch under review → the reviewer's decision that ended it."""
    out = []
    by_vendor: dict[int, list[tuple]] = defaultdict(list)
    for row in Decision.objects.order_by("created_at", "pk").values_list("vendor", "status", "decided_by", "created_at"):
        by_vendor[row[0]].append(row[1:])
    for decisions in by_vendor.values():
        since = None
        for status, decided_by, created in decisions:
            if decided_by is not None:
                if since is not None:
                    out.append(created - since)
                since = None
            elif status == S.UNDER_REVIEW:
                since = since or created
            else:
                since = None
    return out


def speed() -> Speed:
    return Speed(
        to_decision=Median.of(decision_times()),
        vendor_response=Median.of(vendor_responses()),
        reviewer_response=Median.of(reviewer_responses()),
    )


# --- Problems -----------------------------------------------------------------------------


@dataclass
class Reason:
    code: str
    title: str
    stage: str
    outcome: str
    vendors: int
    runs: int
    width: int


@dataclass
class Problems:
    reasons: list[Reason]
    fraud: list[Bar]
    fraud_vendors: int
    holds: dict[str, int]
    other_risks: list[Bar]
    resubmissions: list[Bar]
    resubmitted_vendors: int
    resubmissions_mean: str
    resubmissions_max: int


def _vendors_with(codes) -> set[int]:
    return set(CheckResult.objects.filter(code__in=codes).exclude(outcome__in=(Outcome.PASS, Outcome.NA, Outcome.WARN))
               .values_list("submission__vendor", flat=True))


def failure_reasons() -> list[Reason]:
    rows = (CheckResult.objects.filter(outcome__in=FAILING).order_by().values("code", "stage")
            .annotate(vendors=Count("submission__vendor", distinct=True), runs=Count("pk")))
    worst: dict[str, str] = {}
    for code, outcome in CheckResult.objects.filter(outcome__in=FAILING).order_by().values_list("code", "outcome").distinct():
        if code not in worst or SEVERITY[outcome] > SEVERITY[worst[code]]:
            worst[code] = outcome
    rows = sorted(rows, key=lambda r: (-r["vendors"], -r["runs"], r["code"]))[:TOP_REASONS]
    top = rows[0]["vendors"] if rows else 0
    out = []
    for row in rows:
        check = get_check(row["code"])
        out.append(Reason(
            code=row["code"], title=check.title if check else row["code"], stage=tracker.stage_label(row["stage"]),
            outcome=worst[row["code"]], vendors=row["vendors"], runs=row["runs"], width=_share(row["vendors"], top),
        ))
    return out


def problems() -> Problems:
    duplicates = _vendors_with(DUPLICATE_CODES)
    swaps = _vendors_with(BANK_SWAP_CODES)
    holds = dict(SenderHold.objects.order_by().values_list("status").annotate(n=Count("pk")))
    held = set(SenderHold.objects.values_list("vendor", flat=True))
    signals = [("Duplicates", duplicates, "Bank account, PAN or GSTIN of another vendor; rejected."),
               ("Bank swaps", swaps, "Bank account, PAN or GSTIN changed from an earlier version."),
               ("Unknown senders", held, "Documents from an address that wasn't invited; held.")]
    top = max((len(v) for _, v, _ in signals), default=0)
    fraud = [Bar(label, len(vendors), _share(len(vendors), top), note, alert=True) for label, vendors, note in signals]

    others = []
    for code in OTHER_RISK_CODES:
        check = get_check(code)
        others.append((check.title if check else code, code, len(_vendors_with((code,)))))
    top_other = max((n for _, _, n in others), default=0)

    with_form = Vendor.objects.filter(submissions__isnull=False).distinct()
    per_vendor = dict(Submission.objects.filter(kind__in=RESUBMISSION_KINDS).order_by().values_list("vendor")
                      .annotate(n=Count("pk")))
    counts = [per_vendor.get(pk, 0) for pk in with_form.values_list("pk", flat=True)]
    buckets = Counter(str(n) if n < 4 else "4+" for n in counts)
    top_bucket = max(buckets.values(), default=0)

    return Problems(
        reasons=failure_reasons(),
        fraud=fraud,
        fraud_vendors=len(duplicates | swaps | held),
        holds={label: holds.get(value, 0) for value, label in SenderHold.Status.choices},
        other_risks=[Bar(title, n, _share(n, top_other), code=code) for title, code, n in others],
        resubmissions=[Bar(b, buckets.get(b, 0), _share(buckets.get(b, 0), top_bucket)) for b in RESUBMISSION_BUCKETS],
        resubmitted_vendors=len(counts),
        resubmissions_mean=f"{mean(counts):.1f}" if counts else "—",
        resubmissions_max=max(counts, default=0),
    )


# --- Telemetry ----------------------------------------------------------------------------


@dataclass
class StageTime:
    label: str
    median_ms: str
    max_ms: str
    runs: int
    width: int


@dataclass
class EmailKind:
    label: str
    sent: int
    failed: int


@dataclass
class DocumentsRead:
    """Every document's reading at intake: read (by source) or not read (by reason)."""

    total: int
    read: int
    not_read: int
    text_layer: int
    ocr: int
    no_reading: int  # stored before reading existed, or outside intake
    reasons: list[tuple[str, int]] = field(default_factory=list)  # top not-read reasons, most first


@dataclass
class Telemetry:
    stages: list[StageTime]
    emails: list[EmailKind]
    sent: int
    failed: int
    gmail_errors: int
    send_errors: int
    inbox_errors: int
    recent_errors: list[EmailLog] = field(default_factory=list)
    lists: list = field(default_factory=list)  # reference.ListStatus per reference list (#88)
    documents: DocumentsRead | None = None


def _ms(us: float) -> str:
    return f"{us / 1000:.2f}"


def stage_times() -> list[StageTime]:
    """Per stage: each run's total check time (µs), then the median and max across runs."""
    per_run: dict[int, dict[int, int]] = defaultdict(dict)
    for submission, stage, total in (CheckResult.objects.order_by().values_list("submission", "stage")
                                     .annotate(total=Sum("duration_us"))):
        per_run[stage][submission] = total or 0
    medians = {stage: median(per_run[stage].values()) if per_run.get(stage) else None for stage in Stage.values}
    top = max((m for m in medians.values() if m is not None), default=0)
    out = []
    for stage in STAGE_ORDER:
        runs = per_run.get(stage.value, {})
        mid = medians[stage.value]
        out.append(StageTime(
            label=tracker.stage_label(stage.value),
            median_ms=_ms(mid) if mid is not None else "—",
            max_ms=_ms(max(runs.values())) if runs else "—",
            runs=len(runs), width=_share(mid or 0, top),
        ))
    return out


def documents_read() -> DocumentsRead:
    """How the attachments read at intake came out: read by text layer or OCR, or not read and why."""
    R = DocumentReading
    by = Counter({(status, source): n for status, source, n in
                  R.objects.order_by().values_list("status", "source").annotate(n=Count("pk"))})
    reasons = (R.objects.filter(status=R.Status.NOT_READ).order_by().values_list("reason")
               .annotate(n=Count("pk")).order_by("-n", "reason")[:TOP_UNREAD_REASONS])
    read = sum(n for (status, _), n in by.items() if status == R.Status.READ)
    not_read = sum(n for (status, _), n in by.items() if status == R.Status.NOT_READ)
    return DocumentsRead(
        total=Document.objects.count(), read=read, not_read=not_read,
        text_layer=by[(R.Status.READ, R.Source.TEXT_LAYER)], ocr=by[(R.Status.READ, R.Source.OCR)],
        no_reading=Document.objects.filter(reading__isnull=True).count(),
        reasons=[(reason or "No reason given", n) for reason, n in reasons],
    )


def telemetry() -> Telemetry:
    outbound = EmailLog.objects.filter(direction=EmailLog.Direction.OUT)
    by_kind: dict[str, Counter] = defaultdict(Counter)
    for kind, status, n in outbound.order_by().values_list("kind", "status").annotate(n=Count("pk")):
        by_kind[kind][status] += n
    labels = dict(EmailLog.Kind.choices)
    emails = [EmailKind(labels.get(kind, kind), c[EmailLog.Status.SENT], c[EmailLog.Status.FAILED])
              for kind, c in sorted(by_kind.items(), key=lambda item: -sum(item[1].values()))]
    failed = EmailLog.objects.filter(status=EmailLog.Status.FAILED)
    return Telemetry(
        stages=stage_times(),
        emails=emails,
        sent=sum(e.sent for e in emails),
        failed=sum(e.failed for e in emails),
        gmail_errors=failed.count(),
        send_errors=failed.filter(direction=EmailLog.Direction.OUT).count(),
        inbox_errors=failed.filter(direction=EmailLog.Direction.IN).count(),
        recent_errors=list(failed.select_related("vendor").order_by("-created_at", "-pk")[:RECENT_ERRORS]),
        lists=reference.status(),
        documents=documents_read(),
    )


# --- The page -----------------------------------------------------------------------------


@dataclass
class Report:
    pipeline: Pipeline
    speed: Speed
    problems: Problems
    telemetry: Telemetry


def report() -> Report:
    return Report(pipeline=pipeline(), speed=speed(), problems=problems(), telemetry=telemetry())
