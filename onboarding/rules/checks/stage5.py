"""Stage 5 · Risk: checked against the database as it is now (the only stage that queries it).

Issue 3.3 adds RISK_DETAILS_CHANGED: any change to the bank account, bank identifier,
PAN or GSTIN goes to review (AGENTS.md invariant 4). Issue 4.1 adds duplicates
(reject) and more than 3 resubmissions (review).
"""

from ...models import Stage
from ..engine import check, passed, review
from ..packs import GSTIN, PAN, tax_value


def _bank_id(submission) -> str:
    value = submission.bank_id_value or ""
    return f"{(submission.bank_id_type or '').upper()} {value}".strip() if value else ""


# key -> (flagged field, label, reader). Compared as stored: the form already trims and upper-cases.
SENSITIVE = {
    "bank_account": ("account_number", "Bank account", lambda s: s.account_number or ""),
    "bank_identifier": ("bank_id_value", "Bank identifier", _bank_id),
    "pan": ("tax_ids.PAN", "PAN", lambda s: tax_value(s, PAN)),
    "gstin": ("tax_ids.GSTIN", "GSTIN", lambda s: tax_value(s, GSTIN)),
}


@check("RISK_DETAILS_CHANGED", Stage.RISK, title="Bank, PAN and GSTIN unchanged")
def details_changed(ctx):
    """Review if a value differs from one declared in **any** earlier version.

    Comparing with every earlier version (not only the last) keeps the flag up on
    later runs, so a documents email can't wash a bank swap out. A value that was
    blank before is being filled in, not changed. Correcting a flagged value counts
    too: any change to these goes to a person.
    """
    earlier = list(ctx.vendor.submissions.filter(version__lt=ctx.submission.version).order_by("version"))
    if not earlier:
        return passed("First version: nothing earlier to compare bank, PAN and GSTIN with.")
    changed, fields, evidence, notes = [], [], {}, []
    for key, (field, label, read) in SENSITIVE.items():
        now = read(ctx.submission)
        before = []  # earlier declared values other than the current one, oldest first
        for submission in earlier:
            value = read(submission)
            if value and value != now and value not in before:
                before.append(value)
        if before:
            changed.append(label)
            fields.append(field)
            evidence[f"{key}_before"] = before
            evidence[f"{key}_after"] = now or None
            notes.append(f"{label} {' / '.join(before)} → {now or 'removed'}")
    if changed:
        return review(
            f"{', '.join(changed)} changed from an earlier version: {'; '.join(notes)}.",
            fields=fields, **evidence,
        )
    return passed(f"Bank, PAN and GSTIN match all {len(earlier)} earlier version(s).")
