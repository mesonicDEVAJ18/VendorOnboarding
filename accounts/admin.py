"""Team members in the admin. Roles are the only permission control.

Django's Groups admin is removed, and the member form never shows groups,
per-user permissions, staff or superuser flags: what a member can do comes
from ``role`` alone (accounts/roles.py). Superuser is command-line only.
"""

from django.contrib import admin
from django.contrib.auth.models import Group

from onboarding.admin import AuditedAdmin

from .models import User

admin.site.unregister(Group)


@admin.register(User)
class TeamMemberAdmin(AuditedAdmin):
    list_display = ("email", "full_name", "role", "is_active", "last_login")
    list_filter = ("role", "is_active")
    search_fields = ("email", "first_name", "last_name")
    ordering = ("email",)
    fields = ("email", "first_name", "last_name", "role", "is_active", "last_login", "date_joined")
    readonly_fields = ("last_login", "date_joined")

    @admin.display(description="Name", ordering="first_name")
    def full_name(self, obj):
        return obj.get_full_name()

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        # The login address is fixed once the member exists.
        return (*fields, "email") if obj else fields

    def has_delete_permission(self, request, obj=None):
        return False  # deactivate instead, so the audit trail keeps who did what

    def has_change_permission(self, request, obj=None):
        # Break-glass superusers are managed from the command line, never here.
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)
