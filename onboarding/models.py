"""Data model for vendor onboarding (design.pdf §9).

Invariants enforced here rather than left to callers:
- Submissions, check results, decisions and audit events are append-only:
  once saved they cannot be updated or deleted (AGENTS.md invariants 2 and 6).
- A vendor's invited email cannot change after the invite.
- Access tokens are stored only as hashes.
- Documents keep Gmail references and a hash, not the file, until archived.
"""

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models, transaction
from django.utils.translation import gettext_lazy as _

from . import clock


class AppendOnlyError(Exception):
    """Raised when code tries to edit or delete an append-only record."""


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AppendOnlyError(f"{self.model.__name__} records are append-only.")

    def delete(self):
        raise AppendOnlyError(f"{self.model.__name__} records are append-only.")


class AppendOnlyModel(models.Model):
    """A record that is written once and never changed."""

    created_at = models.DateTimeField(default=clock.now, editable=False)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise AppendOnlyError(f"{type(self).__name__} records are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError(f"{type(self).__name__} records are append-only.")


# --- Shared choices -------------------------------------------------------------


class Stage(models.IntegerChoices):
    INTAKE = 0, "Intake"
    COMPLETENESS = 1, "Completeness"
    FORMAT = 2, "Format"
    CROSS_FIELD = 3, "Cross-field"
    DOCUMENTS = 4, "Documents"
    RISK = 5, "Risk"


class Outcome(models.TextChoices):
    PASS = "pass", "Pass"
    NA = "na", "N/A"  # not applicable: nothing to check, with the reason (#92)
    WARN = "warn", "Warn"
    FIX = "fix", "Fix"
    REVIEW = "review", "Review"
    REJECT = "reject", "Reject"


class DocumentType(models.TextChoices):
    """Identified by a word in the attachment's file name (intake.classify), or chosen by the vendor.

    Labels are vendor-facing (the form and status page), so they are translatable; team
    pages render without a language override and show the English.
    """

    PAN = "PAN", _("PAN card")
    GST = "GST", _("GST certificate or declaration")
    BANK = "BANK", _("Cancelled cheque or bank letter")
    MSME = "MSME", _("MSME certificate")
    INSURANCE = "INSURANCE", _("Insurance certificate")
    TRC = "TRC", _("Tax residency certificate")
    UNKNOWN = "UNKNOWN", _("Unrecognised file")  # no known prefix; stage 0 asks for it again


# --- Vendor ---------------------------------------------------------------------


class Vendor(models.Model):
    class Status(models.TextChoices):
        INVITED = "invited", "Invited"
        SUBMITTED = "submitted", "Submitted"
        ACTION_NEEDED = "action_needed", "Pending: action needed"
        UNDER_REVIEW = "under_review", "Pending: under review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        AUTO_CLOSED = "auto_closed", "Auto-closed"

    reference = models.CharField(max_length=16, unique=True, null=True, blank=True, editable=False)
    name = models.CharField(max_length=255)
    invited_email = models.EmailField()
    language = models.CharField(max_length=16, default="en")
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.INVITED, db_index=True
    )
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="invited_vendors",
    )
    created_at = models.DateTimeField(default=clock.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.reference or 'VND-?'} · {self.name}"

    @property
    def language_name(self) -> str:
        """The vendor's language in English, for team pages ("Hindi", not "hi")."""
        return dict(settings.LANGUAGES).get(self.language, self.language)

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        instance._original_invited_email = instance.__dict__.get("invited_email")
        return instance

    def save(self, *args, **kwargs):
        original = getattr(self, "_original_invited_email", None)
        if not self._state.adding and original is not None and self.invited_email != original:
            raise ValueError("The invited email cannot be changed after the invite.")
        if self._state.adding and not self.reference:
            with transaction.atomic():
                super().save(*args, **kwargs)
                self.reference = f"VND-{self.pk:04d}"
                super().save(update_fields=["reference"])
        else:
            super().save(*args, **kwargs)
        self._original_invited_email = self.invited_email


# --- Submission -----------------------------------------------------------------


class Submission(AppendOnlyModel):
    """One version of a vendor's details. Every change is a new row."""

    class Kind(models.TextChoices):
        INITIAL = "initial", "Initial"
        CORRECTION = "correction", "Correction"
        FULL_RESUBMISSION = "full_resubmission", "Full resubmission"
        DOCUMENTS = "documents", "Documents received"  # same fields, new documents: a re-run
        RENEWAL = "renewal", "Document renewal"

    class EntityType(models.TextChoices):
        COMPANY = "company", _("Company")
        LLP_PARTNERSHIP = "llp_partnership", _("LLP / partnership")
        SOLE_PROPRIETOR = "sole_proprietor", _("Sole proprietor")
        INDIVIDUAL = "individual", _("Individual")
        # The other PAN holder types (#89): each has its own PAN 4th letter (CROSS_PAN_ENTITY).
        TRUST = "trust", _("Trust")
        HUF = "huf", _("Hindu undivided family (HUF)")
        AOP = "aop", _("Association of persons (AOP)")
        BOI = "boi", _("Body of individuals (BOI)")
        GOVERNMENT = "government", _("Government")
        LOCAL_AUTHORITY = "local_authority", _("Local authority")
        AJP = "ajp", _("Artificial juridical person")
        OTHER = "other", _("Other")

    class BankIdType(models.TextChoices):
        IFSC = "ifsc", _("IFSC")
        SWIFT = "swift", _("SWIFT / BIC")
        ROUTING = "routing", _("Routing number")
        SORT_CODE = "sort_code", _("Sort code")
        OTHER = "other", _("Other")

    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="submissions")
    version = models.PositiveIntegerField()
    kind = models.CharField(max_length=24, choices=Kind.choices, default=Kind.INITIAL)
    changed_fields = models.JSONField(default=list, blank=True)
    # Where each value came from (issue 11.5): {"legal_name": {"source": "document", "document": "GST"}},
    # "edited" (pre-filled, then changed; with "read") or "typed". Tax IDs as "tax_ids.<TYPE>".
    field_sources = models.JSONField(default=dict, blank=True)

    # Company. Completeness is a stage-1 rule, so fields may be blank here.
    legal_name = models.CharField(max_length=255, blank=True)
    trade_name = models.CharField(max_length=255, blank=True)
    entity_type = models.CharField(max_length=24, choices=EntityType.choices, blank=True)
    country = models.CharField(max_length=2, blank=True, help_text="ISO 3166-1 alpha-2; selects the rule pack.")
    state_region = models.CharField(max_length=100, blank=True)
    address = models.TextField(blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    registration_number = models.CharField(max_length=64, blank=True)

    # Contact. The contact email is the invited address.
    contact_name = models.CharField(max_length=255, blank=True)
    phone = models.CharField(max_length=32, blank=True)
    contact_email = models.EmailField(blank=True)

    # Tax: a list of {"type": "PAN", "value": "ABCDE1234F"} pairs.
    tax_ids = models.JSONField(default=list, blank=True)
    gst_registered = models.BooleanField(default=True)
    gst_declaration = models.BooleanField(
        default=False, help_text="Declared not GST-registered (India)."
    )

    # Bank.
    bank_country = models.CharField(max_length=2, blank=True)
    account_holder_name = models.CharField(max_length=255, blank=True)
    currency = models.CharField(max_length=3, blank=True)
    account_number = models.CharField(max_length=64, blank=True, db_index=True)
    account_number_confirm = models.CharField(max_length=64, blank=True)
    bank_id_type = models.CharField(max_length=16, choices=BankIdType.choices, blank=True)
    bank_id_value = models.CharField(max_length=64, blank=True)

    # Documents arrive by email; their expiry dates are entered on the form (rule pack decides which).
    insurance_expiry = models.DateField(null=True, blank=True)
    trc_expiry = models.DateField(null=True, blank=True, help_text="Tax residency certificate (generic pack).")

    class Meta:
        ordering = ["vendor", "-version"]
        constraints = [
            models.UniqueConstraint(fields=["vendor", "version"], name="unique_submission_version"),
            models.CheckConstraint(condition=models.Q(version__gte=1), name="submission_version_gte_1"),
        ]
        indexes = [GinIndex(fields=["tax_ids"], name="submission_tax_ids_gin")]

    def __str__(self):
        return f"{self.vendor.reference} v{self.version} ({self.get_kind_display()})"


# --- Check results and decisions ------------------------------------------------


class CheckResult(AppendOnlyModel):
    """The outcome of one named check on one submission."""

    submission = models.ForeignKey(Submission, on_delete=models.PROTECT, related_name="check_results")
    stage = models.PositiveSmallIntegerField(choices=Stage.choices)
    code = models.CharField(max_length=64, help_text="Named check, e.g. FORMAT_PAN.")
    outcome = models.CharField(max_length=8, choices=Outcome.choices)
    fields = models.JSONField(
        default=list, blank=True, help_text="Submission fields this check flags (unlocked for correction)."
    )
    vendor_message = models.TextField(blank=True, help_text="Shown to the vendor (fix items only).")
    internal_note = models.TextField(blank=True, help_text="Team only; never shown to the vendor.")
    evidence = models.JSONField(default=dict, blank=True, help_text="Values compared, for side-by-side review.")
    # What the check read (#94), snapshotted when it ran, never recomputed: {"fields": {name: value},
    # "documents": [{type, filename, sha256, …, "reading": {status, source, engine, …}}], "lists": {kind: label},
    # "database": "…"}. Declared on @check (reads=, documents=, lists=, database=).
    inputs = models.JSONField(default=dict, blank=True, encoder=DjangoJSONEncoder,
                              help_text="What the check read: field values, documents, list versions, database.")
    duration_us = models.PositiveIntegerField(default=0, help_text="Microseconds; most checks take well under 1 ms.")

    class Meta:
        ordering = ["submission", "stage", "id"]

    def __str__(self):
        return f"{self.code}: {self.outcome}"


class Decision(AppendOnlyModel):
    """A status decided for a vendor, by the system or a reviewer."""

    class Status(models.TextChoices):
        APPROVED = "approved", "Approved"
        UNDER_REVIEW = "under_review", "Pending: under review"
        ACTION_NEEDED = "action_needed", "Pending: action needed"
        REJECTED = "rejected", "Rejected"
        AUTO_CLOSED = "auto_closed", "Auto-closed"

    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="decisions")
    submission = models.ForeignKey(
        Submission, on_delete=models.PROTECT, null=True, blank=True, related_name="decisions",
        help_text="Empty when a vendor is auto-closed without submitting.",
    )
    status = models.CharField(max_length=16, choices=Status.choices)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="decisions", help_text="Empty means the system decided.",
    )
    notes = models.TextField(blank=True)
    is_override = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.vendor.reference}: {self.get_status_display()}"


class RunRecord(AppendOnlyModel):
    """How one verification run came about and was decided (#95), written with its results.

    A submission version is stored before it runs (version 1 waits for the documents), and
    versions are append-only, so the run's own facts live here, one row per run.
    """

    submission = models.OneToOneField(Submission, on_delete=models.PROTECT, related_name="run")
    trigger = models.CharField(max_length=32, help_text="What started it: form, documents, correction, …")
    actor = models.CharField(max_length=254, help_text="system, vendor or a team member's email.")
    # {"emails": [EmailLog pk], "staged": [StagedCorrection pk], "hold": SenderHold pk}: what it answered.
    source = models.JSONField(default=dict, blank=True)
    rules_version = models.CharField(max_length=64, help_text="The code commit the run used.")
    status = models.CharField(max_length=16, blank=True, help_text="The status decided; empty while waiting.")
    rule = models.CharField(max_length=200, help_text="The line of the status rule that applied.")
    deciding = models.JSONField(default=list, blank=True, help_text="The check codes that set the status.")
    coverage = models.JSONField(default=dict, blank=True, help_text="{stage: {outcome: count}}.")

    class Meta:
        ordering = ["submission"]

    def __str__(self):
        return f"{self.submission} · {self.trigger}"


# --- Email and documents --------------------------------------------------------


class EmailLog(models.Model):
    """Every message sent or read through the Gmail service."""

    class Direction(models.TextChoices):
        IN = "in", "Inbound"
        OUT = "out", "Outbound"

    class Kind(models.TextChoices):
        INVITE = "invite", "Invite"
        FORM_RECEIVED = "form_received", "Form received"
        PENDING = "pending", "Pending: action needed"
        APPROVAL = "approval", "Approval"
        REJECTION = "rejection", "Rejection"
        REMINDER = "reminder", "Reminder"
        FINAL_WARNING = "final_warning", "Final warning"
        AUTO_CLOSED = "auto_closed", "Auto-closed"
        RENEWAL = "renewal", "Renewal"
        SENDER_CONFIRM = "sender_confirm", "Sender confirmation"
        TEAM_ALERT = "team_alert", "Team alert"
        NEW_LINK = "new_link", "New link"
        ACCOUNT = "account", "Team account"
        PASSWORD_RESET = "password_reset", "Team password reset"
        INBOUND = "inbound", "Inbound"
        TEST = "test", "Service check"

    class Status(models.TextChoices):
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        RECEIVED = "received", "Received"

    vendor = models.ForeignKey(
        Vendor, on_delete=models.PROTECT, null=True, blank=True, related_name="emails"
    )
    direction = models.CharField(max_length=3, choices=Direction.choices)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    gmail_message_id = models.CharField(max_length=128, blank=True, db_index=True)
    gmail_thread_id = models.CharField(max_length=128, blank=True)
    sender = models.CharField(max_length=320, blank=True)
    recipients = models.JSONField(default=list, blank=True)
    subject = models.CharField(max_length=998, blank=True)
    status = models.CharField(max_length=8, choices=Status.choices)
    error = models.TextField(blank=True)
    processed_at = models.DateTimeField(
        null=True, blank=True, help_text="Inbound only: when intake matched it and stored its documents.",
    )
    # From the injectable clock: throttles and reminders compare it with clock.now().
    created_at = models.DateTimeField(default=clock.now, editable=False, db_index=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            # Each inbox message is logged once, however often the inbox is read.
            models.UniqueConstraint(
                fields=["gmail_message_id"],
                condition=models.Q(direction="in") & ~models.Q(gmail_message_id=""),
                name="unique_inbound_gmail_message",
            ),
        ]

    def __str__(self):
        return f"{self.get_direction_display()} {self.kind} · {self.subject}"


class Document(models.Model):
    """A document received as an email attachment.

    Only Gmail references, the SHA-256 and the size are kept, never the file (issue 2.7:
    archive = hashes). ``submission`` is the version the document first fed into. At
    finalisation the file is downloaded once to verify the hash (``archived_at``); the
    record pack fetches it from Gmail again when someone downloads the pack.
    """

    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="documents")
    submission = models.ForeignKey(
        Submission, on_delete=models.PROTECT, null=True, blank=True, related_name="documents"
    )
    email = models.ForeignKey(
        EmailLog, on_delete=models.PROTECT, null=True, blank=True, related_name="documents"
    )
    doc_type = models.CharField(max_length=16, choices=DocumentType.choices)
    filename = models.CharField(max_length=255)
    expiry_date = models.DateField(null=True, blank=True)
    gmail_message_id = models.CharField(max_length=128)
    gmail_attachment_id = models.TextField(help_text="Gmail attachment IDs are long and not stable across fetches.")
    sha256 = models.CharField(max_length=64, blank=True)
    size = models.PositiveBigIntegerField(default=0)
    # From the file's first bytes at intake (issue 11.1): pdf, jpeg, png, or "" for anything else.
    # None: never inspected (a row made outside intake); INTAKE_FILE_CONTENT skips it.
    file_format = models.CharField(max_length=8, null=True, blank=True, default=None)
    held = models.BooleanField(default=False, help_text="From an unknown sender; not processed until confirmed.")
    archived_at = models.DateTimeField(
        null=True, blank=True, help_text="Downloaded at finalisation and its SHA-256 verified. The file itself is never stored.",
    )
    # Still in Gmail? (issue 11.6) Set whenever the file is fetched: at finalisation and for a record pack.
    verified_at = models.DateTimeField(null=True, blank=True, help_text="Last fetched from Gmail with its hash intact.")
    missing_since = models.DateTimeField(null=True, blank=True, help_text="First found no longer fetchable from Gmail.")
    created_at = models.DateTimeField(default=clock.now, editable=False)

    class Meta:
        ordering = ["vendor", "doc_type", "-created_at", "-pk"]

    def __str__(self):
        return f"{self.vendor.reference} {self.doc_type}: {self.filename}"


class DocumentReading(models.Model):
    """What was read from one document at intake (issues 11.2–11.4), once per document.

    The text layer (pypdf) or OCR (Tesseract): how it was read, whether it could be, the PDF
    metadata, and only the fields and identifiers found, never the image or the full text.
    ``identifiers`` ("PAN:ABCDE1234F", "ACCOUNT:…") is what stage 5 compares across vendors.
    """

    class Status(models.TextChoices):
        READ = "read", "Read"
        NOT_READ = "not_read", "Not read"

    class Source(models.TextChoices):
        TEXT_LAYER = "text_layer", "PDF text layer"
        OCR = "ocr", "OCR"

    document = models.OneToOneField(Document, on_delete=models.PROTECT, related_name="reading")
    status = models.CharField(max_length=16, choices=Status.choices)
    reason = models.CharField(max_length=200, blank=True, help_text="Why it wasn't read.")
    source = models.CharField(max_length=16, choices=Source.choices, blank=True)
    engine = models.CharField(max_length=64, blank=True, help_text="Reader and version, e.g. pypdf 7.2.0.")
    pages = models.PositiveIntegerField(default=0)
    metadata = models.JSONField(default=dict, blank=True, help_text="PDF producer, creator, created, modified, pages.")
    fields = models.JSONField(default=dict, blank=True, help_text="Identifiers and fields read; never the text.")
    identifiers = ArrayField(models.CharField(max_length=64), default=list, blank=True)
    # The type the text reads as, by the rule pack's markers (11.4), and the type the file name
    # gave when intake re-typed it to the one read ("" when it wasn't re-typed).
    type_read = models.CharField(max_length=16, blank=True)
    declared_type = models.CharField(max_length=16, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=clock.now, editable=False)

    class Meta:
        indexes = [GinIndex(fields=["identifiers"], name="reading_identifiers_gin")]

    def __str__(self):
        return f"{self.document} ({self.get_status_display()})"

    @property
    def is_read(self) -> bool:
        return self.status == self.Status.READ

    def ids(self, kind: str) -> list[str]:
        return list((self.fields or {}).get("ids", {}).get(kind, []))

    def label(self, key: str) -> str:
        """A value worked out from the labels (an ISO date, the address's state), else the labelled
        field as printed ("legal_name", "holder", …)."""
        fields = self.fields or {}
        return str(fields.get("derived", {}).get(key) or fields.get("labels", {}).get(key) or "")

    def markers(self, doc_type: str) -> int:
        """How many of ``doc_type``'s markers the text carries."""
        return int((self.fields or {}).get("markers", {}).get(str(doc_type), 0))


class ArchiveEntry(AppendOnlyModel):
    """The archive summary of one document for one verification run (issue 11.6).

    Everything that would be lost with the email: the file's details, what the vendor declared
    it proves, and what was read from it with each field's match. Written with the run, from what
    intake stored, so it is complete even if the email is deleted. Earlier runs' entries are never
    rewritten. Never the file, the image or the full text.
    """

    document = models.ForeignKey(Document, on_delete=models.PROTECT, related_name="archive_entries")
    submission = models.ForeignKey(Submission, on_delete=models.PROTECT, related_name="archive_entries")
    file = models.JSONField(default=dict, help_text="Type, name, format, sender, received, subject, size, SHA-256.")
    declared = models.JSONField(default=dict, help_text="The submission's values this document supports.")
    reading = models.JSONField(default=dict, help_text="How it was read, metadata, status and reason, type read.")
    matches = models.JSONField(default=list, help_text="Each field read next to the declared value.")
    cross = models.JSONField(default=dict, help_text="Checks across documents and other vendors.")
    created_at = models.DateTimeField(default=clock.now, editable=False)

    class Meta:
        ordering = ["document", "-submission__version"]
        constraints = [models.UniqueConstraint(fields=["document", "submission"], name="unique_archive_entry")]

    def __str__(self):
        return f"{self.document} · run {self.submission.version}"


class SenderHold(models.Model):
    """Documents from an address other than the invited one (issue 4.4, edge case 4).

    The email's documents stay ``held`` (stored, never processed) while the hold is
    pending, and a confirmation goes to the invited address. Confirmed → the documents
    are released into the pipeline; declined, or no answer within
    ``SENDER_CONFIRM_TTL`` (expired) → the next run goes to review.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for the invited address"
        CONFIRMED = "confirmed", "Confirmed"
        DECLINED = "declined", "Declined"
        EXPIRED = "expired", "No reply"

    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="sender_holds")
    email = models.OneToOneField(EmailLog, on_delete=models.PROTECT, related_name="sender_hold")
    sender = models.CharField(max_length=320)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
    # From the injectable clock: expiry compares it with clock.now().
    created_at = models.DateTimeField(default=clock.now, editable=False)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.vendor.reference} hold from {self.sender}"

    @property
    def expires_at(self):
        return self.created_at + settings.SENDER_CONFIRM_TTL

    @property
    def flagged(self) -> bool:
        """Declined or unanswered: a person must look (INTAKE_SENDER → review)."""
        return self.status in (self.Status.DECLINED, self.Status.EXPIRED)

    def documents(self):
        return self.vendor.documents.filter(email_id=self.email_id).order_by("pk")


# --- Vendor access --------------------------------------------------------------


class AccessToken(models.Model):
    """A signed vendor link, stored only as a hash."""

    class Purpose(models.TextChoices):
        FORM = "form", "Form"
        CORRECTION = "correction", "Correction"
        STATUS = "status", "Status"
        RENEWAL = "renewal", "Renewal"

    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="access_tokens")
    purpose = models.CharField(max_length=16, choices=Purpose.choices)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=clock.now, editable=False)

    class Meta:
        indexes = [models.Index(fields=["vendor", "purpose"], name="token_vendor_purpose_idx")]

    def __str__(self):
        return f"{self.vendor.reference} {self.purpose} token"


class ResubmissionRequest(models.Model):
    """A vendor's request to change fields that were not flagged. Auto-granted (issue 3.3).

    A granted request with no ``submission`` yet keeps the full form open on the
    vendor's correction link; the full resubmission it opened fills ``submission``.
    """

    class Section(models.TextChoices):
        COMPANY = "company", "Company details"
        CONTACT = "contact", "Contact"
        TAX = "tax", "Tax IDs"
        BANK = "bank", "Bank account"
        DOCUMENTS = "documents", "Documents"

    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="resubmission_requests")
    fields_requested = models.JSONField(default=list, blank=True, help_text="Form sections the vendor wants to change.")
    reason = models.TextField()
    created_at = models.DateTimeField(default=clock.now, editable=False)
    granted_at = models.DateTimeField(null=True, blank=True)
    submission = models.ForeignKey(
        Submission, on_delete=models.PROTECT, null=True, blank=True, related_name="resubmission_requests",
        help_text="The full resubmission this grant opened, once sent.",
    )

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.vendor.reference} resubmission request"


class StagedCorrection(models.Model):
    """A correction or full resubmission waiting for the rest of the expected changes.

    While the vendor is ``action_needed``, every check runs again only once each fix
    item on the pending email's list is in (``onboarding.expected``). A correction sent
    before the requested documents is kept here, not as a version, so every version
    stays a verification run. The run that takes it fills ``submission``.
    """

    class Kind(models.TextChoices):
        CORRECTION = "correction", "Correction"
        FULL_RESUBMISSION = "full_resubmission", "Full resubmission"

    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="staged_corrections")
    decision = models.ForeignKey(
        Decision, on_delete=models.PROTECT, related_name="staged_corrections",
        help_text="The action-needed decision this answers.",
    )
    kind = models.CharField(max_length=24, choices=Kind.choices)
    values = models.JSONField(encoder=DjangoJSONEncoder, help_text="Every submission field, as sent.")
    changed_fields = models.JSONField(default=list, blank=True)
    grant = models.ForeignKey(
        ResubmissionRequest, on_delete=models.PROTECT, null=True, blank=True, related_name="staged",
        help_text="The resubmission request whose full form sent this.",
    )
    submission = models.ForeignKey(
        Submission, on_delete=models.PROTECT, null=True, blank=True, related_name="staged_corrections",
        help_text="The verification run that took it, once every expected change was in.",
    )
    created_at = models.DateTimeField(default=clock.now, editable=False)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.vendor.reference} staged {self.kind}"


class Renewal(models.Model):
    """An approved vendor's dated document coming up for renewal (issue 5.4).

    Opened by the daily job 30 days before ``expires_on``. ``notices`` counts the renewal
    emails sent (1 at 30 days, 2 at 7). The vendor enters ``new_expiry`` on the renewal
    link and emails the new file; the run that takes both fills ``submission`` (done).
    Still open on the expiry date, it lapses and the checks run on the old date.
    """

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        DONE = "done", "Renewed"
        LAPSED = "lapsed", "Lapsed"

    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="renewals")
    doc_type = models.CharField(max_length=16, choices=DocumentType.choices)
    expires_on = models.DateField(help_text="The expiry date on record when the renewal opened.")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN, db_index=True)
    notices = models.PositiveSmallIntegerField(default=0, help_text="Renewal emails sent: 1 at 30 days, 2 at 7.")
    new_expiry = models.DateField(null=True, blank=True, help_text="Entered by the vendor on the renewal link.")
    date_entered_at = models.DateTimeField(null=True, blank=True)
    submission = models.ForeignKey(
        Submission, on_delete=models.PROTECT, null=True, blank=True, related_name="renewals",
        help_text="The renewal run that took the new date and file.",
    )
    created_at = models.DateTimeField(default=clock.now, editable=False)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["vendor", "doc_type", "expires_on"], name="unique_renewal_per_expiry"),
        ]

    def __str__(self):
        return f"{self.vendor.reference} {self.doc_type} renewal ({self.expires_on})"


# --- Reference lists (issue #88) ------------------------------------------------


class ReferenceList(models.Model):
    """One dated version of a reference list, imported by ``onboarding.reference``.

    Only the current version keeps its rows; a superseded one keeps this header, so the
    version a check recorded in its evidence can still be named.
    """

    class Kind(models.TextChoices):
        OFAC = "ofac", "OFAC SDN"
        IFSC = "ifsc", "RBI IFSC"
        GST = "gst", "GST registry (simulated)"

    class Status(models.TextChoices):
        CURRENT = "current", "Current"
        SUPERSEDED = "superseded", "Superseded"

    kind = models.CharField(max_length=8, choices=Kind.choices)
    source = models.CharField(max_length=300, help_text="Where this version came from: a URL or a repo file.")
    source_version = models.CharField(
        max_length=100, help_text="What says the source changed: a release tag or the content's SHA-256.")
    published_on = models.DateField(null=True, blank=True, help_text="The list's own date.")
    rows = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.CURRENT)
    created_at = models.DateTimeField(default=clock.now, editable=False, help_text="Imported at.")
    checked_at = models.DateTimeField(default=clock.now, help_text="The last refresh that found the source unchanged.")

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["kind"], condition=models.Q(status="current"),
                                    name="one_current_reference_list"),
        ]

    def __str__(self):
        return self.label

    @property
    def label(self) -> str:
        """E.g. "RBI IFSC v2.0.62 (2026-09-01)", "OFAC SDN 2026-12-01" or "GST registry (simulated) 2026-12-03"."""
        name = self.get_kind_display()
        date = self.published_on.isoformat() if self.published_on else ""
        if self.kind == self.Kind.IFSC:
            return f"{name} {self.source_version}" + (f" ({date})" if date else "")
        return f"{name} {date}".strip()


class SanctionEntry(models.Model):
    """A name or alias on the OFAC SDN list, matched by its normalised key."""

    list = models.ForeignKey(ReferenceList, on_delete=models.CASCADE, related_name="sanction_entries")
    ent_num = models.CharField(max_length=20)
    type = models.CharField(max_length=40)
    program = models.CharField(max_length=200, blank=True)
    name = models.CharField(max_length=500)
    alias = models.BooleanField(default=False)
    key = models.CharField(max_length=500, help_text="rules.sanctions.key(name): normalised words, sorted.")

    class Meta:
        indexes = [models.Index(fields=["list", "key"], name="sanction_list_key_idx")]

    def __str__(self):
        return self.name


class GstinEntry(models.Model):
    """One GSTIN on the simulated GST registry (issue #99): a CSV standing in for GSTN's register."""

    list = models.ForeignKey(ReferenceList, on_delete=models.CASCADE, related_name="gstin_entries")
    gstin = models.CharField(max_length=15)
    legal_name = models.CharField(max_length=300)
    trade_name = models.CharField(max_length=300, blank=True)
    state = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=20, help_text="Active, Cancelled or Suspended.")
    registered_on = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["list", "gstin"], name="unique_gstin_per_list")]

    def __str__(self):
        return self.gstin


class IfscEntry(models.Model):
    """One bank branch from the RBI IFSC list: only the columns checks and reviewers need."""

    list = models.ForeignKey(ReferenceList, on_delete=models.CASCADE, related_name="ifsc_entries")
    ifsc = models.CharField(max_length=11)
    bank = models.CharField(max_length=200, blank=True)
    branch = models.CharField(max_length=300, blank=True)
    city = models.CharField(max_length=200, blank=True)
    state = models.CharField(max_length=100, blank=True)
    micr = models.CharField(max_length=20, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["list", "ifsc"], name="unique_ifsc_per_list")]

    def __str__(self):
        return self.ifsc


# --- Audit ----------------------------------------------------------------------


class AuditEvent(AppendOnlyModel):
    """One action by the system, a team member or a vendor, with before/after values."""

    class Actor(models.TextChoices):
        SYSTEM = "system", "System"
        REVIEWER = "reviewer", "Reviewer"
        VENDOR = "vendor", "Vendor"

    actor_type = models.CharField(max_length=16, choices=Actor.choices)
    actor_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="audit_events",
    )
    vendor = models.ForeignKey(
        Vendor, on_delete=models.PROTECT, null=True, blank=True, related_name="audit_events"
    )
    action = models.CharField(max_length=64)
    content_type = models.ForeignKey(ContentType, on_delete=models.PROTECT, null=True, blank=True)
    object_id = models.CharField(max_length=64, blank=True)
    target = GenericForeignKey("content_type", "object_id")
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["vendor", "created_at"], name="audit_vendor_time_idx")]

    def __str__(self):
        return f"{self.actor_type} {self.action}"
