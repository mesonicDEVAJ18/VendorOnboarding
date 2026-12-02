"""Team members in the admin (issue 1.2), the raw data view. Roles are the only permission control.

Admins normally manage members on the team UI's Team page (issue 7.5, accounts.team), which
shares this form and its guards.

Django's Groups admin is removed, and the member form never shows groups,
per-user permissions, staff or superuser flags: what a member can do comes
from ``role`` alone (accounts/roles.py). Superuser is command-line only.

Admins add members (who get a set-password email), change roles and
deactivate members. Nobody is deleted, so the audit trail keeps every name.
"""

from django.contrib import admin, messages
from django.contrib.auth.models import Group

from onboarding.admin import AuditedAdmin

from . import passwords, team
from .forms import TeamMemberForm
from .models import User

admin.site.unregister(Group)


@admin.register(User)
class TeamMemberAdmin(AuditedAdmin):
    form = TeamMemberForm
    list_display = ("email", "full_name", "role", "is_active", "last_login")
    list_filter = ("role", "is_active")
    search_fields = ("email", "first_name", "last_name")
    ordering = ("email",)
    readonly_fields = ("last_login", "date_joined")
    actions = ["send_password_links"]

    @admin.display(description="Name", ordering="first_name")
    def full_name(self, obj):
        return obj.get_full_name()

    def get_fields(self, request, obj=None):
        if obj is None:  # adding: the new member sets their own password from the email
            return ("email", "first_name", "last_name", "role")
        return ("email", "first_name", "last_name", "role", "is_active", "last_login", "date_joined")

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        # The login address is fixed once the member exists.
        return (*fields, "email") if obj else fields

    def get_form(self, request, obj=None, change=False, **kwargs):
        form_class = super().get_form(request, obj, change=change, **kwargs)

        class RequestForm(form_class):
            def __init__(self, *args, **kw):
                super().__init__(*args, request_user=request.user, **kw)

        return RequestForm

    def save_model(self, request, obj, form, change):
        if not change:
            obj.set_unusable_password()
        super().save_model(request, obj, form, change)
        if not change:
            passwords.send_password_link_on_commit(obj, reason=passwords.INVITE, actor=request.user)

    def response_add(self, request, obj, post_url_continue=None):
        self.message_user(request, f"Set-password link emailed to {obj.email}. It works for "
                                   f"{passwords.link_lifetime_days()} days.", messages.SUCCESS)
        return super().response_add(request, obj, post_url_continue)

    def has_delete_permission(self, request, obj=None):
        return False  # deactivate instead, so the audit trail keeps who did what

    def has_change_permission(self, request, obj=None):
        # Break-glass superusers are managed from the command line, never here.
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    @admin.action(description="Email a set-password link", permissions=["change"])
    def send_password_links(self, request, queryset):
        sent, failed, skipped = [], [], []
        for member in queryset:
            log = team.send_link(member, actor=request.user)
            if log is None:
                skipped.append(member.email)
                continue
            (sent if log.status == log.Status.SENT else failed).append(member.email)
        if sent:
            self.message_user(request, f"Link emailed to {', '.join(sent)}.", messages.SUCCESS)
        if failed:
            self.message_user(request, f"Couldn't email {', '.join(failed)}. Try again shortly.", messages.ERROR)
        if skipped:
            self.message_user(request, f"Skipped {', '.join(skipped)} (inactive or superuser).", messages.WARNING)
