"""Template helpers for the theme (`{% load ui %}`).

The status → pill mapping lives here, in one place, so every screen (tracker,
review queue, status page, style guide) shows a status the same way.
Design study p.11: olive for approved, red tint for review, grey for pending,
ink for rejected. The study has no auto-closed pill; it uses the rejected one.
"""

from django import template
from django.urls import NoReverseMatch, reverse
from django.utils.translation import gettext_lazy as _

from onboarding.models import Decision, Vendor

register = template.Library()

APPROVED, REVIEW, PENDING, REJECTED = "approved", "review", "pending", "rejected"
VARIANTS = (APPROVED, REVIEW, PENDING, REJECTED)

_S = Vendor.Status
PILL_VARIANTS = {
    _S.INVITED.value: PENDING,
    _S.SUBMITTED.value: PENDING,
    _S.ACTION_NEEDED.value: PENDING,
    _S.UNDER_REVIEW.value: REVIEW,
    _S.APPROVED.value: APPROVED,
    _S.REJECTED.value: REJECTED,
    _S.AUTO_CLOSED.value: REJECTED,
}

# Short labels, as the study's table shows them ("Review", "Pending").
# Lazy, because the vendor status page is translated (issue 6.2).
PILL_LABELS = {
    _S.INVITED.value: _("Invited"),
    _S.SUBMITTED.value: _("Submitted"),
    _S.ACTION_NEEDED.value: _("Pending"),
    _S.UNDER_REVIEW.value: _("Review"),
    _S.APPROVED.value: _("Approved"),
    _S.REJECTED.value: _("Rejected"),
    _S.AUTO_CLOSED.value: _("Auto-closed"),
}

# Decision.Status shares its values with Vendor.Status; fail loudly if they drift.
assert set(Decision.Status.values) <= set(PILL_VARIANTS), "Decision status without a pill"


@register.filter
def pill_variant(status) -> str:
    """CSS modifier for a Vendor/Decision status: approved, review, pending or rejected."""
    return PILL_VARIANTS.get(str(status), PENDING)


@register.filter
def pill_label(status) -> str:
    """Short label for a status pill; unknown values are shown as given."""
    return PILL_LABELS.get(str(status), status)


# --- Global header / footer navigation ------------------------------------------------
# Each team link tries its own page first, then a stand-in in the Django admin (the
# onboarding tracker) until that page is built. No route at all → shown as "soon".
# A third item, "admin", shows the link to admins only (Team, issue 7.5).

TEAM_NAV = [
    ("Tracker", ("tracker", "admin:index")),
    ("Review queue", ("review_queue",)),
    ("Analytics", ("analytics",)),
    ("Checks", ("check_catalogue",)),
    ("Audit trail", ("audit_trail", "admin:onboarding_auditevent_changelist")),
    ("Team", ("team",), "admin"),
]


def _reverse_first(names) -> str:
    for name in names:
        try:
            return reverse(name)
        except NoReverseMatch:
            continue
    return ""


@register.simple_tag
def first_url(*names) -> str:
    """`{% first_url "invite_vendor" "admin:onboarding_vendor_add" as url %}`: first route that exists, else ""."""
    return _reverse_first(names)


@register.simple_tag(takes_context=True)
def team_nav(context) -> list[dict]:
    """Team nav items: label, href ("" if not built yet), active (longest matching path prefix).

    Admin-only items (Team) are left out for reviewers.
    """
    request = context.get("request")
    path = getattr(request, "path", "") or ""
    is_admin = getattr(context.get("user"), "is_admin_role", False)
    items = [{"label": label, "href": _reverse_first(names), "active": False}
             for label, names, *only in TEAM_NAV if not only or is_admin]
    matches = [item for item in items if item["href"] and path.startswith(item["href"])]
    if matches:
        max(matches, key=lambda item: len(item["href"]))["active"] = True
    return items


@register.inclusion_tag("components/status_pill.html")
def status_pill(status, label=None):
    """`{% status_pill vendor.status %}` renders the pill; `label=` overrides the text."""
    return {"status": status, "label": label}


# --- Header meta (#59) -------------------------------------------------------------------
# The member's email is shown in full, never cut; longer addresses step the font down.

META_SIZES = ((24, ""), (34, "site-header__email--sm"))


@register.filter
def meta_size(email) -> str:
    """CSS modifier for the header email: none up to 24 characters, --sm up to 34, --xs beyond."""
    length = len(str(email or ""))
    for limit, modifier in META_SIZES:
        if length <= limit:
            return modifier
    return "site-header__email--xs"


# --- Verification runs (#61) ---------------------------------------------------------------
# In the UI a submission version is a "verification run": every check runs on everything
# received so far, each time something arrives. Captions say what arrived.

RUN_LABELS = {
    "initial": _("Form submitted"),
    "documents": _("Documents received"),
    "correction": _("Correction"),
    "full_resubmission": _("Full resubmission"),
    "renewal": _("Document renewal"),
}


@register.filter
def outcome_label(outcome) -> str:
    """A check outcome as shown on team pages: "n/a" for not applicable (#92), else the value."""
    return "n/a" if str(outcome) == "na" else str(outcome)


@register.filter
def run_label(kind) -> str:
    """What started a verification run, from Submission.kind."""
    return RUN_LABELS.get(str(kind), str(kind).replace("_", " ").capitalize())
