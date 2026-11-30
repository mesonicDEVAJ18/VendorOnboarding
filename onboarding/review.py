"""Manual review (issue 4.3, design.pdf §7 Flow 4).

A run with a ``review`` result (and no ``reject``) puts the vendor under review and
alerts the reviewers (``outcomes.under_review``). A reviewer reads the evidence and
the diff between runs, writes a note and decides:

    review.decide(vendor, status=Decision.Status.APPROVED, notes="Bank letter confirms the new account.",
                  actor=request.user)

That stores a reviewer ``Decision`` (``decided_by``, ``notes``; ``is_override`` when it
approves past the risk flags), moves the vendor to the final status and, after the
commit, runs the same handlers as a system decision: the approval or rejection email,
then the archive.
"""

from dataclasses import dataclass
from datetime import datetime

from django.db import transaction

from . import pipeline, tracker
from .audit import record
from .models import CheckResult, Decision, Outcome, Vendor
from .rules import engine

S = Decision.Status
DECIDABLE = (S.APPROVED, S.REJECTED)


class ReviewClosed(Exception):
    """The vendor isn't under review (already decided, or never flagged)."""


class NotesRequired(ValueError):
    """Every reviewer decision is logged with a note."""


def flagged_decision(vendor) -> Decision | None:
    """The latest system decision that put the vendor under review."""
    return vendor.decisions.filter(status=S.UNDER_REVIEW).order_by("-created_at", "-pk").first()


def flags(decision: Decision | None) -> list[CheckResult]:
    """The run's review and reject results, in stage order: why a person is needed."""
    if decision is None or decision.submission is None:
        return []
    return list(decision.submission.check_results.filter(outcome__in=(Outcome.REVIEW, Outcome.REJECT))
                .order_by("stage", "id"))


def in_review_since(vendor) -> datetime | None:
    """When the vendor entered review: the first of its latest unbroken run of review decisions."""
    since = None
    for decision in vendor.decisions.order_by("-created_at", "-pk"):
        if decision.status != S.UNDER_REVIEW:
            break
        since = decision.created_at
    return since


@dataclass
class QueueItem:
    vendor: Vendor
    decision: Decision
    flags: list[CheckResult]
    since: datetime | None

    @property
    def stage(self) -> str:
        """The first flag's stage, e.g. ``6/6 RISK``."""
        return tracker.stage_label(self.flags[0].stage) if self.flags else "—"

    @property
    def reason(self) -> str:
        if not self.flags:
            return "Flagged for review."
        others = len(self.flags) - 1
        return self.flags[0].internal_note + (f" (+{others} more)" if others else "")


def queue() -> list[QueueItem]:
    """Every vendor under review, longest waiting first."""
    items = []
    for vendor in Vendor.objects.filter(status=Vendor.Status.UNDER_REVIEW):
        decision = flagged_decision(vendor)
        if decision is not None:
            items.append(QueueItem(vendor, decision, flags(decision), in_review_since(vendor)))
    return sorted(items, key=lambda item: (item.since is None, item.since, item.vendor.pk))


def decide(vendor, *, status: str, notes: str, actor) -> Decision:
    """A reviewer approves or rejects a vendor under review. Emails go out after the commit.

    Raises NotesRequired without a note, ValueError for any other status and
    ReviewClosed unless the vendor is under review.
    """
    if status not in DECIDABLE:
        raise ValueError(f"A reviewer approves or rejects, not {status!r}.")
    notes = (notes or "").strip()
    if not notes:
        raise NotesRequired("Add a note: every reviewer decision is logged with one.")
    with transaction.atomic():
        vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
        if vendor.status != Vendor.Status.UNDER_REVIEW:
            raise ReviewClosed(f"{vendor.reference} is {vendor.get_status_display().lower()}, not under review.")
        flagged = flagged_decision(vendor)
        submission = flagged.submission if flagged else pipeline.latest_submission(vendor)
        decision = Decision.objects.create(
            vendor=vendor, submission=submission, status=status, decided_by=actor, notes=notes,
            is_override=status == S.APPROVED,  # approving past the risk flags overrides them
        )
        record("review.decided", actor=actor, target=decision, before={"status": Vendor.Status.UNDER_REVIEW}, after={
            "status": status, "notes": notes, "override": decision.is_override,
            "version": submission.version if submission else None,
            "flags": [r.code for r in flags(flagged)],
        })
        pipeline.set_status(vendor, status, actor=actor)
        transaction.on_commit(lambda: engine.after_decision(vendor, decision))
    return decision
