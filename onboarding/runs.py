"""A verification run as the team sees it (epic #90): every check with its rule, what it read,
its outcome and its evidence with readable labels. Team pages only (invariant 5)."""

from django.core.exceptions import ObjectDoesNotExist

from .models import DocumentReading, EmailLog, Outcome, ReferenceList, SenderHold, StagedCorrection
from .rules import engine
from .rules.evidence import label, shown

# Evidence shown side by side: code -> (left heading, right heading, [(row label, left key, right key)]).
# Used when at least one row has both values; otherwise the evidence is listed as labelled pairs.
# A document check's ``matches`` rows show as Declared | Read from the document; any other check
# pairs its ``<key>_before`` / ``<key>_after`` evidence as Earlier runs | This run (RISK_DETAILS_CHANGED).
SIDE_BY_SIDE = {
    "CROSS_PAN_GSTIN": ("Declared", "Inside the GSTIN", [("PAN", "pan", "pan_in_gstin")]),
    "CROSS_HOLDER_NAME": ("Bank account holder", "Company", [
        ("Name", "holder", "legal_name"), ("Normalised", "holder_normalised", "legal_normalised")]),
    "INTAKE_SENDER": ("Sent from", "Invited address", [("Email", "senders", "invited")]),
    "RISK_SANCTIONS": ("Vendor", "Sanctions list", [
        ("Legal name", "legal_name", "legal_name_matched"), ("Trade name", "trade_name", "trade_name_matched"),
        ("Account holder", "account_holder_name", "account_holder_name_matched")]),
    "CROSS_BANK_ABROAD": ("Bank account", "Company", [("Country", "bank_country", "registered_in")]),
    "CROSS_PAN_NAME": ("PAN", "Legal name", [("Letter", "pan_letter", "name_letter"), ("Value", "pan", "legal_name")]),
    "CROSS_GSTIN_STATE": ("GSTIN", "Address", [("State code", "gstin_state", "address_state")]),
    "CROSS_GSTIN_REGISTRY": ("Declared", "GST registry", [("Legal name", "legal_name", "registry_legal_name")]),
    "CROSS_PAN_ENTITY": ("PAN", "Entity type", [("4th letter", "pan_letter", "expected")]),
}
MATCH_STATES = {"match": "match", "mismatch": "mismatch", "not_found": "not found"}
READ_HOW = {DocumentReading.Source.TEXT_LAYER: "read from the PDF text layer", DocumentReading.Source.OCR: "read by OCR"}
LIST_KINDS = dict(ReferenceList.Kind.choices)


def _joined(value) -> str:
    if isinstance(value, list):
        return " / ".join(str(v) for v in value)
    return "" if value is None else str(value)


def comparisons(result) -> tuple[list[dict], str, str, dict]:
    """(rows, left heading, right heading, the evidence left over) for one result."""
    evidence = dict(result.evidence or {})
    rows = []
    if isinstance(evidence.get("matches"), list):
        # Document checks (epic #84): what was declared next to what the document says.
        left, right = "Declared", "Read from the document"
        for row in evidence.pop("matches"):
            state = MATCH_STATES.get(row.get("result"), row.get("result", ""))
            rows.append({"label": f"{row.get('label', '')} ({state})", "left": _joined(row.get("declared")),
                         "right": _joined(row.get("read")) or "nothing read", "result": row.get("result", "")})
        return rows, left, right, evidence
    if result.code in SIDE_BY_SIDE:
        left, right, pairs = SIDE_BY_SIDE[result.code]
        if any(a in evidence and b in evidence for _label, a, b in pairs):
            for row_label, left_key, right_key in pairs:
                if left_key in evidence or right_key in evidence:
                    rows.append({"label": row_label, "left": _joined(evidence.pop(left_key, "")),
                                 "right": _joined(evidence.pop(right_key, ""))})
        return rows, left, right, evidence
    left, right = "Earlier runs", "This run"
    for key in [k for k in evidence if k.endswith("_before")]:
        name = key.removesuffix("_before")
        rows.append({"label": label(name), "left": _joined(evidence.pop(key)),
                     "right": _joined(evidence.pop(f"{name}_after", ""))})
    return rows, left, right, evidence


def evidence_pairs(evidence: dict) -> list[tuple[str, str]]:
    """Evidence as (readable label, value) pairs."""
    return [(label(key), shown(value)) for key, value in (evidence or {}).items()]


def inputs_rows(inputs: dict) -> list[tuple[str, str]]:
    """What a check read (#94), as (label, value) rows: fields, documents, lists, database."""
    rows = [(label(name), shown(value)) for name, value in (inputs or {}).get("fields", {}).items()]
    for document in (inputs or {}).get("documents", []):
        rows.append((label(document.get("type", "")), document_line(document)))
    for kind, version in (inputs or {}).get("lists", {}).items():
        rows.append((f"{LIST_KINDS.get(kind, kind)} list", version or "not imported"))
    if (inputs or {}).get("database"):
        rows.append(("Compared with", inputs["database"]))
    return rows


def document_line(document: dict) -> str:
    """One document a check read: file, then how it was read (text layer or OCR, engine) or why not."""
    parts = [document.get("filename", "")]
    reading = document.get("reading")
    if reading is None:
        parts.append("not read at intake")
    elif reading.get("status") == "read":
        how = READ_HOW.get(reading.get("source"), "read")
        parts.append(how + (f" ({reading['engine']})" if reading.get("engine") else ""))
    else:
        parts.append(f"not read: {reading.get('reason') or 'no reason given'}")
    if document.get("sha256"):
        parts.append(f"sha256 {document['sha256'][:12]}…")
    return " · ".join(parts)


def check_view(result) -> dict:
    """One check result for a team page: rule, what it read, outcome, note and evidence."""
    from . import tracker  # tracker imports the engine's views

    registered = engine.get_check(result.code)
    rows, left, right, rest = comparisons(result)
    return {
        "code": result.code, "title": registered.title if registered else result.code,
        "rule": registered.rule if registered else "", "outcome": result.outcome,
        "stage": result.stage, "counter": tracker.stage_label(result.stage),
        "note": result.internal_note, "vendor_message": result.vendor_message, "fields": result.fields,
        "duration_us": result.duration_us,
        "comparisons": rows, "left_heading": left, "right_heading": right, "other": evidence_pairs(rest),
        "inputs": inputs_rows(result.inputs),
    }


# --- The run (#95): why it started, what changed, how the status was decided ----------------

TRIGGERS = {
    "form": "Form submitted",
    "documents": "Documents email",
    "document_types": "Document types picked on the status page",
    "correction": "Correction submitted",
    "full_resubmission": "Full resubmission submitted",
    "sender_declined": "Unknown sender declined by the invited address",
    "sender_expired": "Unknown sender not confirmed in time",
    "renewal_date": "Renewal date entered",
    "expiry": "Document expired with its renewal open",
}


def trigger_label(trigger: str) -> str:
    return TRIGGERS.get(trigger, trigger.replace("_", " ").capitalize())


def record_of(submission):
    """The run's RunRecord, or None for a run from before #95 (or one that hasn't run)."""
    try:
        return submission.run
    except ObjectDoesNotExist:
        return None


def run_facts(submission) -> dict | None:
    """Why the run started (linked to its emails, corrections or sender hold), the rules version,
    the status rule that applied and the checks that set it. None when it wasn't recorded."""
    record = record_of(submission)
    if record is None:
        return None
    source = record.source or {}
    emails = list(EmailLog.objects.filter(pk__in=source.get("emails", [])).order_by("created_at", "pk"))
    staged = list(StagedCorrection.objects.filter(pk__in=source.get("staged", [])).order_by("created_at", "pk"))
    hold = SenderHold.objects.filter(pk=source["hold"]).first() if source.get("hold") else None
    return {
        "record": record, "trigger": trigger_label(record.trigger), "actor": record.actor,
        "emails": emails, "staged": staged, "hold": hold, "rules_version": record.rules_version,
        "rule": record.rule, "deciding": record.deciding,
    }


def stages(submission) -> list[dict]:
    """Every check of the run by stage (#96): counter, name, checks (check_view), counts per outcome
    (as text, and as [(outcome, n)] for the outcome chips, #98)."""
    by_stage = {}
    for result in submission.check_results.order_by("stage", "id"):
        by_stage.setdefault(result.stage, []).append(check_view(result))
    out = []
    for stage in engine.STAGE_ORDER:
        checks = by_stage.get(stage.value, [])
        counts = " · ".join(f"{n} {'n/a' if o == Outcome.NA else o}" for o in Outcome.values
                            if (n := sum(c["outcome"] == o for c in checks)))
        out.append({"counter": f"{stage.value + 1}/{len(engine.STAGE_ORDER)} {stage.label.upper()}", "name": stage.label,
                    "checks": checks, "counts": counts,
                    "tally": [(o, n) for o in Outcome.values if (n := sum(c["outcome"] == o for c in checks))]})
    return out


def coverage_rows(submission) -> list[dict]:
    """Counts per outcome per stage (#95), so a stage where every check was n/a stands out."""
    results = list(submission.check_results.values_list("stage", "outcome"))
    rows = []
    for stage in engine.STAGE_ORDER:
        mine = [o for s, o in results if s == stage]
        counts = [sum(o == outcome for o in mine) for outcome in Outcome.values]
        rows.append({"counter": f"{stage.value + 1}/{len(engine.STAGE_ORDER)}", "name": stage.label,
                     "counts": counts, "total": len(mine), "all_na": bool(mine) and all(o == Outcome.NA for o in mine)})
    return rows


def previous_run(submission):
    return submission.vendor.submissions.filter(version__lt=submission.version).order_by("-version").first()


def changes(submission) -> list[dict]:
    """What changed since the previous run: each field (labelled) before → after, and each document received."""
    previous = previous_run(submission)
    rows = []
    for name in submission.changed_fields:
        if name.startswith("documents."):
            rows.append({"field": label(name.split(".", 1)[1]), "before": "", "after": "received"})
        elif previous is not None:
            rows.append({"field": label(name), "before": shown(_field(previous, name)),
                         "after": shown(_field(submission, name))})
    return rows


def _field(submission, name):
    if name.startswith("tax_ids."):
        from .rules.packs import tax_value  # noqa: PLC0415

        return tax_value(submission, name.removeprefix("tax_ids.")) or None
    if name == "tax_ids":
        return ", ".join(f"{t.get('type')} {t.get('value')}" for t in submission.tax_ids or []) or None
    return getattr(submission, name, None)


# --- Export (#97) -------------------------------------------------------------------------


def export(submission) -> dict:
    """One verification run as JSON-safe data: the run's facts, its decisions, coverage and every
    check with its rule, authority, inputs, evidence (raw and labelled) and notes. Team only."""
    from . import clock  # noqa: PLC0415

    record = record_of(submission)
    results = list(submission.check_results.order_by("stage", "id"))
    decisions = submission.decisions.select_related("decided_by").order_by("created_at", "pk")
    stage_names = {s.value: s.label for s in engine.STAGE_ORDER}
    checks = []
    for r in results:
        registered = engine.get_check(r.code)
        checks.append({
            "code": r.code, "stage": r.stage, "stage_name": stage_names.get(r.stage, ""),
            "title": registered.title if registered else r.code,
            "rule": registered.rule if registered else "", "authority": registered.authority if registered else "",
            "kind": registered.kind if registered else "", "outcome": r.outcome,
            "vendor_message": r.vendor_message, "internal_note": r.internal_note,
            "inputs": r.inputs, "evidence": r.evidence, "evidence_labelled": evidence_pairs(r.evidence),
            "fields": r.fields, "duration_us": r.duration_us,
        })
    return {
        "vendor": {"reference": submission.vendor.reference, "name": submission.vendor.name,
                   "status": submission.vendor.status},
        "run": {
            "version": submission.version, "kind": submission.kind, "created_at": submission.created_at,
            "trigger": record.trigger if record else None,
            "trigger_label": trigger_label(record.trigger) if record else None,
            "actor": record.actor if record else None, "source": record.source if record else None,
            "rules_version": record.rules_version if record else None,
            "ran_at": record.created_at if record else None,
            "changed_fields": submission.changed_fields, "changes": changes(submission),
        },
        "decision": {
            "status": record.status if record else None, "rule": record.rule if record else None,
            "deciding": record.deciding if record else None,
        },
        "decisions": [
            {"status": d.status, "decided_by": d.decided_by.email if d.decided_by else "system", "notes": d.notes,
             "is_override": d.is_override, "created_at": d.created_at} for d in decisions
        ],
        "coverage": record.coverage if record else engine.coverage(results),
        "checks": checks,
        "exported_at": clock.now(),
        "note": "Team only: internal notes and evidence are never shown to the vendor. Rules and authorities are "
                "the catalogue's current text; rules_version names the code that produced this run.",
    }
