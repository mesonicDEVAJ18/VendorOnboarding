"""Plain admin registrations. The onboarding tracker proper is issue 2.11."""

from django.contrib import admin
from django.db import transaction

from .audit import diff, record, snapshot
from .models import (
    AccessToken,
    AuditEvent,
    CheckResult,
    Decision,
    Document,
    EmailLog,
    ResubmissionRequest,
    Submission,
    Vendor,
)


class ReadOnlyAdmin(admin.ModelAdmin):
    """For append-only records: viewable, never added, changed or deleted here."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class AuditedAdmin(admin.ModelAdmin):
    """Every add, change and delete made here writes an AuditEvent.

    Django's admin change and delete views already run in a transaction, so the
    edit and its audit row commit together.
    """

    def _action(self, verb):
        return f"admin.{self.model._meta.model_name}.{verb}"

    def save_model(self, request, obj, form, change):
        if not change:
            super().save_model(request, obj, form, change)
            record(self._action("created"), actor=request.user, target=obj, after=snapshot(obj))
            return
        # The form has already changed obj, so read the stored values.
        before = snapshot(self.model._default_manager.get(pk=obj.pk))
        super().save_model(request, obj, form, change)
        old, new = diff(before, snapshot(obj))
        # Timestamps Django bumps on every save are not an edit.
        for field in self.model._meta.concrete_fields:
            if getattr(field, "auto_now", False):
                old.pop(field.name, None)
                new.pop(field.name, None)
        if old or new:
            record(self._action("changed"), actor=request.user, target=obj, before=old, after=new)

    def delete_model(self, request, obj):
        record(self._action("deleted"), actor=request.user, target=obj, before=snapshot(obj))
        super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        with transaction.atomic():
            for obj in queryset:
                record(self._action("deleted"), actor=request.user, target=obj, before=snapshot(obj))
            super().delete_queryset(request, queryset)


@admin.register(Vendor)
class VendorAdmin(AuditedAdmin):
    list_display = ("reference", "name", "invited_email", "status", "language", "created_at")
    list_filter = ("status", "language")
    search_fields = ("reference", "name", "invited_email")
    # Status changes only through a Decision, so every outcome traces to a named check.
    readonly_fields = ("reference", "status", "created_at", "updated_at")

    def get_readonly_fields(self, request, obj=None):
        # The invited email cannot be edited after the invite.
        fields = super().get_readonly_fields(request, obj)
        return (*fields, "invited_email") if obj else fields


@admin.register(Submission)
class SubmissionAdmin(ReadOnlyAdmin):
    list_display = ("vendor", "version", "kind", "legal_name", "country", "created_at")
    list_filter = ("kind", "country")
    search_fields = ("vendor__reference", "legal_name", "account_number")


@admin.register(CheckResult)
class CheckResultAdmin(ReadOnlyAdmin):
    list_display = ("submission", "stage", "code", "outcome", "duration_ms")
    list_filter = ("stage", "outcome")
    search_fields = ("code", "submission__vendor__reference")


@admin.register(Decision)
class DecisionAdmin(ReadOnlyAdmin):
    list_display = ("vendor", "submission", "status", "decided_by", "is_override", "created_at")
    list_filter = ("status", "is_override")


@admin.register(Document)
class DocumentAdmin(AuditedAdmin):
    list_display = ("vendor", "doc_type", "filename", "expiry_date", "held", "archived_at")
    list_filter = ("doc_type", "held")
    search_fields = ("vendor__reference", "filename")


@admin.register(EmailLog)
class EmailLogAdmin(AuditedAdmin):
    list_display = ("created_at", "direction", "kind", "vendor", "sender", "subject", "status")
    list_filter = ("direction", "kind", "status")
    search_fields = ("subject", "sender", "gmail_message_id")


@admin.register(AccessToken)
class AccessTokenAdmin(ReadOnlyAdmin):
    """Vendor links are issued and spent only by onboarding.access; the hash is never shown."""

    list_display = ("vendor", "purpose", "expires_at", "used_at", "created_at")
    list_filter = ("purpose",)
    exclude = ("token_hash",)


@admin.register(ResubmissionRequest)
class ResubmissionRequestAdmin(AuditedAdmin):
    list_display = ("vendor", "fields_requested", "created_at", "granted_at")


@admin.register(AuditEvent)
class AuditEventAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "actor_type", "actor_user", "vendor", "action")
    list_filter = ("actor_type", "action")
    search_fields = ("action", "vendor__reference")
