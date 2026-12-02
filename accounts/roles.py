"""What each team role may do: the only source of team permissions (AGENTS.md invariant 8).

Django's groups and per-user permissions are not used. ``RoleBackend``
(accounts/backends.py) reads this map and ignores both, and the admin hides
them. Changing what a role can do is a reviewed code change here, never a
setting someone can toggle in the UI.

Nobody gets ``delete_*``: records are append-only or deactivated, never removed.
Status changes only through a Decision, so no role edits submissions, checks,
decisions, documents, emails, links or the audit trail by hand. Reviewers (and so
admins) add a Decision only through the review page (issue 4.3).
"""

from types import MappingProxyType

from .models import User

# Everything the tracker shows, read-only.
_TRACKER_VIEW = frozenset(
    f"onboarding.view_{model}"
    for model in (
        "vendor", "submission", "checkresult", "decision", "document",
        "emaillog", "resubmissionrequest", "auditevent", "senderhold", "referencelist", "documentreading", "archiveentry",
    )
)

REVIEWER = _TRACKER_VIEW | {
    # Decide a vendor under review: approve or reject with a note (issue 4.3). The admin's
    # Decision page stays read-only; decisions are made only on the review page.
    "onboarding.add_decision",
}

ADMIN = REVIEWER | {
    # Invite vendors: the invite page (issue 2.2) and the admin's "Resend the invite" action.
    "onboarding.add_vendor",
    "onboarding.change_vendor",
    # Vendor links: who was sent what, and when it expires. Never the hash.
    "onboarding.view_accesstoken",
    # Manage team members (issue 1.2).
    "accounts.view_user",
    "accounts.add_user",
    "accounts.change_user",
}

ROLE_PERMISSIONS = MappingProxyType({
    User.Role.REVIEWER.value: REVIEWER,
    User.Role.ADMIN.value: frozenset(ADMIN),
})

assert set(ROLE_PERMISSIONS) == set(User.Role.values), "Every role needs a permission set"


def permissions_for(role: str) -> frozenset[str]:
    """The permission strings ("app.codename") a role grants; none for an unknown role."""
    return ROLE_PERMISSIONS.get(role, frozenset())
