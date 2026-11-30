"""Authentication by email + password; permissions from the role map only."""

from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import Permission

from .roles import permissions_for


class RoleBackend(ModelBackend):
    """ModelBackend with permissions taken from ``accounts.roles``.

    Groups and per-user permission rows are ignored even if someone adds them
    to the database. A superuser (command-line break-glass) keeps every
    permission, as in Django. Login is by email, case-insensitively, through
    ``UserManager.get_by_natural_key``.
    """

    def get_user_permissions(self, user_obj, obj=None):
        return set()

    def get_group_permissions(self, user_obj, obj=None):
        return set()

    def get_all_permissions(self, user_obj, obj=None):
        if not user_obj.is_active or user_obj.is_anonymous or obj is not None:
            return set()
        if not user_obj.is_superuser:
            return set(permissions_for(user_obj.role))  # read fresh: a role can change mid-request
        if not hasattr(user_obj, "_superuser_perm_cache"):
            user_obj._superuser_perm_cache = {
                f"{app}.{codename}"
                for app, codename in Permission.objects.values_list("content_type__app_label", "codename")
            }
        return user_obj._superuser_perm_cache
