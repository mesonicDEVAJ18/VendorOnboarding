"""Team members in the admin (issue 1.2). Roles are the only permission control.

Django's Groups admin is removed, and the member form never shows groups,
per-user permissions, staff or superuser flags: what a member can do comes
from ``role`` alone (accounts/roles.py). Superuser is command-line only.

Admins add members (who get a set-password email), change roles and
deactivate members. Nobody is deleted, so the audit trail keeps every name.
"""

from django import forms
from django.contrib import admin, messages
from django.contrib.auth.models import Group

from onboarding.admin import AuditedAdmin

from . import passwords
from .models import User

admin.site.unregister(Group)


class TeamMemberForm(forms.ModelForm):
    """Guards: nobody changes their own role or switches themselves off, and the
    team always keeps at least one active admin."""

    class Meta:
        model = User
        fields = ("email", "first_name", "last_name", "role", "is_active")

    def __init__(self, *args, request_user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.request_user = request_user

    def clean_email(self):
        email = User.objects.normalize_email(self.cleaned_data["email"])
        if User.objects.filter(email=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("A team member already uses this email.")
        return email

    def clean(self):
        cleaned = super().clean()
        member = self.instance
        if member.pk is None:
            return cleaned
        role = cleaned.get("role", member.role)
        active = cleaned.get("is_active", member.is_active)
        if self.request_user is not None and member.pk == self.request_user.pk:
            if role != member.role:
                self.add_error("role", "You can't change your own role. Ask another admin.")
            if not active:
                self.add_error("is_active", "You can't deactivate yourself. Ask another admin.")
        was_admin = member.is_active and member.role == User.Role.ADMIN
        stays_admin = active and role == User.Role.ADMIN
        if was_admin and not stays_admin:
            others = User.objects.filter(role=User.Role.ADMIN, is_active=True).exclude(pk=member.pk)
            if not others.exists():
                raise forms.ValidationError("The team needs at least one active admin.")
        return cleaned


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
            if not member.is_active or (member.is_superuser and not request.user.is_superuser):
                skipped.append(member.email)
                continue
            reason = passwords.RESET if member.has_usable_password() else passwords.INVITE
            log = passwords.send_password_link(member, reason=reason, actor=request.user)
            (sent if log.status == log.Status.SENT else failed).append(member.email)
        if sent:
            self.message_user(request, f"Link emailed to {', '.join(sent)}.", messages.SUCCESS)
        if failed:
            self.message_user(request, f"Couldn't email {', '.join(failed)}. Try again shortly.", messages.ERROR)
        if skipped:
            self.message_user(request, f"Skipped {', '.join(skipped)} (inactive or superuser).", messages.WARNING)
