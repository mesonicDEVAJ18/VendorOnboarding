"""Stage 4 · Documents: expired, missing an expiry date, or expiring soon.

Expiry dates are entered on the form; the rule pack says which documents need one.
Expiring within 30 days passes with a warning, and the daily job sends the
renewal reminder (issue 5.4).
"""

from datetime import timedelta

from django.utils import formats
from django.utils.translation import gettext as _

from ...models import Outcome, Stage
from ..engine import Result, check, passed

RENEWAL_WINDOW = timedelta(days=30)


@check("DOC_EXPIRY", Stage.DOCUMENTS, title="Documents in date", needs_documents=True)
def doc_expiry(ctx):
    today = ctx.now.date()
    fixes, warnings, notes, fields, evidence = [], [], [], [], {}
    for rule in ctx.pack.documents:
        if not rule.expiry_required:
            continue
        if not rule.required and rule.type not in ctx.documents:
            continue  # optional and not sent: nothing to date
        expiry = getattr(ctx.submission, rule.expiry_field)
        evidence[rule.type] = expiry.isoformat() if expiry else None
        if expiry is None:
            fixes.append(_("Enter the expiry date of your %(doc)s.") % {"doc": rule.label})
            notes.append(f"{rule.type}: no expiry date")
            fields.append(rule.expiry_field)
        elif expiry <= today:
            fixes.append(_("Your %(doc)s expired on %(date)s. Send a current one and update the date.")
                         % {"doc": rule.label, "date": formats.date_format(expiry)})
            notes.append(f"{rule.type}: expired {expiry.isoformat()}")
            fields += [rule.expiry_field, f"documents.{rule.type}"]
        elif expiry - today <= RENEWAL_WINDOW:
            warnings.append(_("Your %(doc)s expires on %(date)s. We'll remind you to renew it.")
                            % {"doc": rule.label, "date": formats.date_format(expiry)})
            notes.append(f"{rule.type}: expires in {(expiry - today).days} days; renewal reminder due")
    if fixes:
        return Result(Outcome.FIX, " ".join(fixes), "; ".join(notes) + ".", fields, evidence)
    if warnings:
        return Result(Outcome.WARN, " ".join(warnings), "; ".join(notes) + ".", [], evidence)
    dated = ", ".join(f"{t} until {d}" for t, d in evidence.items()) or "none needs a date"
    return passed(f"Every dated document is valid for 30+ days ({dated}).", **evidence)
