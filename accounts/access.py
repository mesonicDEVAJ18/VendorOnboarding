"""Role-scoped access for team views (AGENTS.md invariant 8).

Every team page uses one of these:

    @team_required            any active team member (admin or reviewer)
    @admin_required           admins only (invite vendors, manage the team)

    class TrackerView(TeamRequiredMixin, ListView): ...
    class InviteView(AdminRequiredMixin, FormView): ...

Anonymous visitors are sent to the login page; a logged-in member without the
role gets 403. Finer checks use ``request.user.has_perm("app.codename")``, which
reads the role map in accounts/roles.py.
"""

from functools import wraps

from django.contrib.auth.mixins import AccessMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def is_team_member(user) -> bool:
    return bool(user.is_authenticated and user.is_active and user.is_staff)


def is_team_admin(user) -> bool:
    return is_team_member(user) and user.is_admin_role


def _guard(test):
    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not test(request.user):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapped

    return decorator


team_required = _guard(is_team_member)
admin_required = _guard(is_team_admin)


class _GuardMixin(AccessMixin):
    test = staticmethod(is_team_member)

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()  # redirect to login
        if not self.test(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class TeamRequiredMixin(_GuardMixin):
    test = staticmethod(is_team_member)


class AdminRequiredMixin(_GuardMixin):
    test = staticmethod(is_team_admin)
