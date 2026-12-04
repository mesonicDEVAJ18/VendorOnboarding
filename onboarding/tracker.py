"""The onboarding tracker's numbers and rows (issue 2.11, design study p.11).

One row per vendor: Vendor · Stage (mono, e.g. ``3/6 FORMAT``) · Status · Reason (a
sentence) · Last action. The KPI strip: In pipeline · Auto-approved % · Needs
judgement · Median time to decision.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from django.db.models import Min, OuterRef, Subquery

from .models import AuditEvent, Decision, Outcome, Stage, Vendor
from .rules.engine import SEVERITY, STAGE_ORDER

S = Vendor.Status
IN_PIPELINE = (S.INVITED, S.SUBMITTED, S.ACTION_NEEDED, S.UNDER_REVIEW)
FINAL = (S.APPROVED, S.REJECTED, S.AUTO_CLOSED)


def stage_label(stage: int) -> str:
    return f"{stage + 1}/{len(STAGE_ORDER)} {Stage(stage).label.upper()}"


@dataclass
class Row:
    vendor: Vendor
    stage: str
    reason: str
    last_action: datetime | None
    version: int | None
    outcome: str = ""  # the worst check's outcome (fix/review/reject), "pass" when all passed; colours the Stage cell

    @property
    def inactive(self) -> bool:
        return self.vendor.status in FINAL


def row_for(vendor: Vendor, last_action=None) -> Row:
    submission = vendor.submissions.order_by("-version").first()
    if vendor.status == S.AUTO_CLOSED:
        latest = vendor.decisions.order_by("-created_at", "-pk").first()
        reason = (latest.notes if latest and latest.notes else "Silent too long; auto-closed.")
        return Row(vendor, stage_label(Stage.INTAKE), reason, last_action, submission.version if submission else None)
    if submission is None:
        return Row(vendor, stage_label(Stage.INTAKE), "Invite sent; waiting for the form.", last_action, None)
    results = list(submission.check_results.order_by("stage", "id"))
    worst = [r for r in results if r.outcome in (Outcome.FIX, Outcome.REVIEW, Outcome.REJECT)]
    decision = submission.decisions.order_by("-created_at", "-pk").first()

    if decision is None:
        return Row(vendor, stage_label(Stage.INTAKE), "Form in; waiting for documents.", last_action, submission.version)
    if worst:
        top = max(worst, key=lambda r: (SEVERITY[r.outcome], -r.stage))
        others = len(worst) - 1
        reason = top.internal_note + (f" (+{others} more)" if others else "")
        if decision.is_override and decision.notes:
            reason = decision.notes
        return Row(vendor, stage_label(top.stage), reason, last_action, submission.version, top.outcome)
    warnings = sum(r.outcome == Outcome.WARN for r in results)
    na = sum(r.outcome == Outcome.NA for r in results)
    reason = (f"All {len(results) - na} checks that applied passed; {na} not applicable" if na
              else f"All {len(results)} checks passed")
    reason += f"; {warnings} warning(s)." if warnings else "."
    return Row(vendor, stage_label(STAGE_ORDER[-1]), reason, last_action, submission.version, Outcome.PASS)


def rows(vendors) -> list[Row]:
    last = AuditEvent.objects.filter(vendor=OuterRef("pk")).order_by("-created_at", "-pk").values("created_at")[:1]
    vendors = vendors.annotate(last_action=Subquery(last))
    return [row_for(v, v.last_action) for v in vendors]


# --- KPIs ---------------------------------------------------------------------------------


@dataclass
class Kpis:
    in_pipeline: int
    auto_approved_pct: int | None
    needs_judgement: int
    median_to_decision: tuple[str, str]  # (value, unit) for the KPI component
    total: int


def kpis() -> Kpis:
    counts = {status: Vendor.objects.filter(status=status).count() for status in S.values}
    final_decisions = (
        Decision.objects.filter(status__in=FINAL).values("vendor")
        .annotate(first=Min("created_at"))  # one per vendor: its first final decision
    )
    decided = list(final_decisions)
    approved_by_system = Decision.objects.filter(
        status=S.APPROVED, decided_by__isnull=True, vendor__status=S.APPROVED
    ).values("vendor").distinct().count()
    finished = counts[S.APPROVED] + counts[S.REJECTED] + counts[S.AUTO_CLOSED]
    created = dict(Vendor.objects.filter(pk__in=[d["vendor"] for d in decided]).values_list("pk", "created_at"))
    durations = [d["first"] - created[d["vendor"]] for d in decided if d["vendor"] in created]
    return Kpis(
        in_pipeline=sum(counts[s] for s in IN_PIPELINE),
        auto_approved_pct=round(100 * approved_by_system / finished) if finished else None,
        needs_judgement=counts[S.UNDER_REVIEW],
        median_to_decision=_duration(median(durations)) if durations else ("—", ""),
        total=sum(counts.values()),
    )


def _duration(delta: timedelta) -> tuple[str, str]:
    seconds = delta.total_seconds()
    if seconds < 3600:
        return str(max(1, round(seconds / 60))), "min"
    if seconds < 86400:
        return f"{seconds / 3600:.1f}", "h"
    return f"{seconds / 86400:.1f}", "days"


def versions(vendor) -> list[dict]:
    """Version history for the vendor page: each version with its run summary and decision."""
    out = []
    for submission in vendor.submissions.order_by("-version"):
        results = list(submission.check_results.all())
        decision = submission.decisions.order_by("-created_at", "-pk").first()
        out.append({
            "submission": submission,
            "counts": {o: sum(r.outcome == o for r in results) for o in Outcome.values},
            "checks": len(results),
            "decision": decision,
        })
    return out

