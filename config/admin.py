"""The Django admin, the raw data view, for admins only (#98).

Reviewers are team members (is_staff) but never get in: has_permission asks for the admin
role (or a break-glass superuser), and admin_view answers a signed-in reviewer with 403 on
every admin page instead of the admin's login redirect (which would loop through /login/).
Anonymous visitors still go to the team login (accounts.views.admin_login).
"""

from functools import wraps

from django.contrib.admin import AdminSite
from django.core.exceptions import PermissionDenied

from accounts.access import is_team_admin, is_team_member


class TeamAdminSite(AdminSite):
    site_header = "Vendor Onboarding"
    site_title = "Vendor Onboarding"
    index_title = "Raw data"
    site_url = "/"  # the admin's "View site" link goes to the home page

    def has_permission(self, request):
        return is_team_admin(request.user)

    def admin_view(self, view, cacheable=False):
        inner = super().admin_view(view, cacheable)

        @wraps(view)
        def guarded(request, *args, **kwargs):
            if is_team_member(request.user) and not is_team_admin(request.user):
                raise PermissionDenied
            return inner(request, *args, **kwargs)

        return guarded
