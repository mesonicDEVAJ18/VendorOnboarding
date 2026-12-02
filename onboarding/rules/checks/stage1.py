"""Stage 1 · Completeness: every field and document the country's rule pack requires."""

from django.utils.translation import gettext as _

from ...models import Stage
from ..engine import check, fix, passed
from .labels import labels


def _empty(value) -> bool:
    return value in (None, "", [], {})


def required_reads(ctx) -> list[str]:
    """What COMPLETE_FIELDS reads (#94): the pack decides which fields are required."""
    names = [*ctx.pack.required_fields(ctx.submission), *(f"tax_ids.{t}" for t in ctx.pack.required_tax_types(ctx.submission))]
    if ctx.pack.code == "IN":
        names += ["gst_registered", "gst_declaration"]
    return names


@check("COMPLETE_FIELDS", Stage.COMPLETENESS, title="Required fields present",
       rule="Every field the rule pack requires is filled in (India: PAN, and a GSTIN or the not-registered declaration); a blank → fix.",
       authority="Buyer's rule pack", kind="Policy",
       outcomes=("pass", "fix"),
       reads=required_reads)
def complete_fields(ctx):
    sub, pack = ctx.submission, ctx.pack
    missing = [name for name in pack.required_fields(sub) if _empty(getattr(sub, name))]
    missing += [f"tax_ids.{t}" for t in pack.required_tax_types(sub) if not ctx.tax(t)]
    if pack.code == "IN" and not sub.gst_registered and not sub.gst_declaration:
        missing.append("gst_declaration")
    if missing:
        return fix(
            _("Fill in: %(fields)s.") % {"fields": labels(missing)},
            f"{len(missing)} required field(s) empty for the {pack.name} pack: {', '.join(missing)}.",
            fields=missing, missing=missing, pack=pack.code,
        )
    return passed(f"All {len(pack.required_fields(sub))} required fields and "
                  f"{len(pack.required_tax_types(sub))} tax ID(s) present ({pack.name} pack).", pack=pack.code)


@check("COMPLETE_DOCUMENTS", Stage.COMPLETENESS, title="Required documents received", needs_documents=True,
       rule="Every document the rule pack requires has arrived; a missing one → fix.",
       authority="Buyer's rule pack", kind="Policy",
       outcomes=("pass", "fix"),
       documents="*")
def complete_documents(ctx):
    missing = [rule for rule in ctx.pack.required_documents if rule.type not in ctx.documents]
    if missing:
        items = "; ".join(f"{rule.label} ({rule.type}_…)" for rule in missing)
        return fix(
            _("Send by replying to our email: %(items)s.") % {"items": items},
            f"Missing document(s): {', '.join(r.type for r in missing)}.",
            fields=[f"documents.{r.type}" for r in missing], missing=[r.type for r in missing],
            received=sorted(ctx.documents),
        )
    return passed(f"All {len(ctx.pack.required_documents)} required documents received: "
                  f"{', '.join(sorted(ctx.documents))}.", received=sorted(ctx.documents))
