"""Plain admin registrations. The onboarding tracker proper is issue 2.11."""

from django.contrib import admin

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


@admin.register(Vendor)
class VendorAdmin(admin.ModelAdmin):
    list_display = ("reference", "name", "invited_email", "status", "language", "created_at")
    list_filter = ("status", "language")
    search_fields = ("reference", "name", "invited_email")
    readonly_fields = ("reference", "created_at", "updated_at")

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
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("vendor", "doc_type", "filename", "expiry_date", "held", "archived_at")
    list_filter = ("doc_type", "held")
    search_fields = ("vendor__reference", "filename")


@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "direction", "kind", "vendor", "sender", "subject", "status")
    list_filter = ("direction", "kind", "status")
    search_fields = ("subject", "sender", "gmail_message_id")


@admin.register(AccessToken)
class AccessTokenAdmin(admin.ModelAdmin):
    list_display = ("vendor", "purpose", "expires_at", "used_at", "created_at")
    list_filter = ("purpose",)
    readonly_fields = ("token_hash",)


@admin.register(ResubmissionRequest)
class ResubmissionRequestAdmin(admin.ModelAdmin):
    list_display = ("vendor", "fields_requested", "created_at", "granted_at")


@admin.register(AuditEvent)
class AuditEventAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "actor_type", "actor_user", "vendor", "action")
    list_filter = ("actor_type", "action")
    search_fields = ("action", "vendor__reference")
