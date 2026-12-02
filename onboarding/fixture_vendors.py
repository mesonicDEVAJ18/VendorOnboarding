"""Fixture vendors (issue 2.1): one clean vendor per pack plus one per edge case.

Each one is driven through the real services (invite -> form -> emailed documents →
inbox intake -> pipeline -> decision -> emails -> archive) with the fake Gmail swapped
in, so every record, email log and audit event is what production would write.
All data is fictional, with valid-format IDs (onboarding.samples).

Records are append-only, so vendors are never deleted: a fixture whose invited
address already exists is skipped. For a clean slate run ``manage.py flush`` first.
"""

from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.test import override_settings

from . import access, clock, holds, intake, invites, pipeline, samples
from .audit import record
from .gmail.fake import FakeGmailService
from .models import Vendor



@dataclass
class Fixture:
    key: str
    name: str
    email: str
    summary: str
    values: dict | None = None  # form values; None = invited only
    documents: tuple[str, ...] = ()
    sender: str | None = None  # documents sent from another address (edge case 4)
    decline_sender: bool = False  # the invited address then declines that sender (4.4)
    # Flow 3: after the first decision, request a full resubmission (sections, reason, changed values),
    # then email these documents.
    resubmission: dict | None = None
    later_documents: tuple[str, ...] = ()
    expected: str = ""
    then: list[str] = field(default_factory=list)  # what later flows add


def fixtures() -> list[Fixture]:
    india = samples.india_company
    return [
        Fixture(
            "clean", "Acme Technologies", "ops@acme-tech.example",
            "Clean Indian company: every stage passes.",
            india(**samples.india_ids(1)), samples.INDIA_DOCUMENTS, expected=Vendor.Status.APPROVED,
        ),
        Fixture(
            "clean_generic", "Beispiel Software", "finance@beispiel.example",
            "Clean German GmbH on the generic pack (IBAN, SWIFT, tax residency certificate).",
            samples.german_gmbh(trc_expiry=clock.now().date() + timedelta(days=300)),
            samples.GENERIC_DOCUMENTS, expected=Vendor.Status.APPROVED,
        ),
        Fixture(
            "edge1_pan_gstin", "Kestrel Logistics", "accounts@kestrel.example",
            "Edge 1: PAN and GSTIN both valid, but the PAN inside the GSTIN is another one.",
            india(legal_name="Kestrel Logistics Pvt Ltd", trade_name="", account_holder_name="Kestrel Logistics Pvt Ltd",
                  **{**samples.india_ids(2, initial="K"), "tax_ids": [
                      {"type": "PAN", "value": samples.india_ids(3, initial="K")["tax_ids"][0]["value"]},
                      samples.india_ids(2, initial="K")["tax_ids"][1]]}),
            samples.INDIA_DOCUMENTS, expected=Vendor.Status.UNDER_REVIEW,
        ),
        Fixture(
            "edge2a_suffixes", "Harbor Foods", "billing@harborfoods.example",
            "Edge 2a: bank says HARBOR FOODS PRIVATE LIMITED, form says Harbor Foods Pvt. Ltd.: passes.",
            india(legal_name="Harbor Foods Pvt. Ltd.", trade_name="", account_holder_name="HARBOR FOODS PRIVATE LIMITED",
                  **samples.india_ids(4, initial="H")),
            samples.INDIA_DOCUMENTS, expected=Vendor.Status.APPROVED,
        ),
        Fixture(
            "edge2b_individual", "Lotus Interiors", "hello@lotusinteriors.example",
            "Edge 2b: the account is held by an individual, Rahul Sharma.",
            india(legal_name="Lotus Interiors Pvt Ltd", trade_name="", account_holder_name="Rahul Sharma",
                  **samples.india_ids(5, initial="L")),
            samples.INDIA_DOCUMENTS, expected=Vendor.Status.UNDER_REVIEW,
        ),
        Fixture(
            "edge3_bank_swap", "Orbit Packaging", "ap@orbitpack.example",
            "Edge 3: pending for a missing GST certificate; the full resubmission also swaps the bank account "
            "and waits for the certificate, then one run takes both.",
            india(legal_name="Orbit Packaging Pvt Ltd", trade_name="", account_holder_name="Orbit Packaging Pvt Ltd",
                  **samples.india_ids(6, initial="O")),
            ("PAN_orbit.pdf", "BANK_orbit.pdf"), expected=Vendor.Status.UNDER_REVIEW,
            resubmission={
                "sections": ["bank", "documents"],
                "reason": "We moved our payments to a new account; the GST certificate follows by email.",
                "values": {"account_number": samples.india_ids(16)["account_number"],
                           "account_number_confirm": samples.india_ids(16)["account_number"]},
            },
            later_documents=("GST_orbit.pdf", "BANK_orbit_new_account.pdf"),
        ),
        Fixture(
            "edge4_unknown_sender", "Saffron Textiles", "owner@saffrontextiles.example",
            "Edge 4: documents arrive from an address that wasn't invited; they are held.",
            india(legal_name="Saffron Textiles Pvt Ltd", trade_name="", account_holder_name="Saffron Textiles Pvt Ltd",
                  **samples.india_ids(7, initial="S")),
            samples.INDIA_DOCUMENTS, sender="assistant@gmail.example", expected=Vendor.Status.SUBMITTED,
            then=["Confirm or decline on the status page: confirmed -> processed; declined or 5 days -> review"],
        ),
        Fixture(
            "edge4_declined", "Marigold Exports", "accounts@marigold.example",
            "Edge 4, declined: documents from an unknown address are held; the invited address says it doesn't "
            "know the sender, then sends its own documents. The run goes to review.",
            india(legal_name="Marigold Exports Pvt Ltd", trade_name="", account_holder_name="Marigold Exports Pvt Ltd",
                  **samples.india_ids(9, initial="M")),
            samples.INDIA_DOCUMENTS, sender="billing@marigold-payments.example", decline_sender=True,
            later_documents=samples.INDIA_DOCUMENTS, expected=Vendor.Status.UNDER_REVIEW,
        ),
        Fixture(
            "dup_bank", "Copper Leaf Traders", "finance@copperleaf.example",
            "Hard fraud signal: the bank account already belongs to Acme Technologies (the clean fixture). "
            "Rejected without review; generic email; archived.",
            india(legal_name="Copper Leaf Traders Pvt Ltd", trade_name="", account_holder_name="Copper Leaf Traders Pvt Ltd",
                  **{**samples.india_ids(10, initial="C"), **{k: samples.india_ids(1)[k] for k in
                                                 ("account_number", "account_number_confirm", "bank_id_value")}}),
            samples.INDIA_DOCUMENTS, expected=Vendor.Status.REJECTED,
        ),
        Fixture(
            "expiring", "Cedar Insurance Brokers", "ops@cedarbrokers.example",
            "Approved, with an insurance certificate that expires in 20 days: the daily job sends the renewal "
            "notice (5.4).",
            india(legal_name="Cedar Insurance Brokers Pvt Ltd", trade_name="",
                  account_holder_name="Cedar Insurance Brokers Pvt Ltd",
                  insurance_expiry=clock.now().date() + timedelta(days=20), **samples.india_ids(11, initial="C")),
            (*samples.INDIA_DOCUMENTS, "INSURANCE_cedar.pdf"), expected=Vendor.Status.APPROVED,
            then=["manage.py daily_job: renewal notice; --at the expiry date: action needed"],
        ),
        Fixture(
            "invited_only", "Nimbus Analytics", "team@nimbus.example",
            "Invited, nothing back yet: every stage waits.", expected=Vendor.Status.INVITED,
            then=["manage.py daily_job --at +5 days: reminder; --at +14 days: auto-closed"],
        ),
    ]


@dataclass
class Loaded:
    fixture: Fixture
    vendor: Vendor
    created: bool
    status_url: str


def load(*, only=None) -> list[Loaded]:
    """Create every fixture vendor that doesn't exist yet. Returns one row per fixture."""
    sender = settings.GMAIL_SENDER or "onboarding@example.com"
    loaded = []
    with override_settings(GMAIL_SERVICE="onboarding.gmail.fake.FakeGmailService", GMAIL_SENDER=sender):
        for fixture in fixtures():
            if only and fixture.key not in only:
                continue
            existing = Vendor.objects.filter(invited_email=fixture.email).order_by("-created_at", "-pk").first()
            vendor, created = (existing, False) if existing else (_load_one(fixture), True)
            status = access.issue(vendor, access.Purpose.STATUS, actor="system")
            loaded.append(Loaded(fixture, vendor, created, status.url))
    return loaded


def _load_one(fixture: Fixture) -> Vendor:
    vendor, _ = invites.invite(name=fixture.name, email=fixture.email, language="en", actor=None)
    with transaction.atomic():
        record("fixture.loaded", target=vendor, after={"fixture": fixture.key, "summary": fixture.summary})
    if fixture.values is None:
        return vendor

    form = vendor.access_tokens.filter(purpose=access.Purpose.FORM, used_at__isnull=True).latest("created_at", "pk")
    values = {**fixture.values, "contact_email": vendor.invited_email}
    submission = pipeline.submit_form(vendor, values, token=form)

    from .views import send_form_received

    send_form_received(vendor, submission)
    if fixture.documents:
        _email_documents(vendor, fixture.documents, sender=fixture.sender)
    if fixture.decline_sender:
        holds.decline(vendor, vendor.sender_holds.get().pk)
    if fixture.resubmission:
        _resubmit(vendor, fixture.resubmission)
    if fixture.later_documents:
        _email_documents(vendor, fixture.later_documents)
    vendor.refresh_from_db()
    return vendor


def _email_documents(vendor, names, *, sender=None):
    """Fictional documents with a real text layer, printing the vendor's details as they stand (epic #84)."""
    vendor.refresh_from_db()  # its status decides whether a staged correction is "as they stand"
    FakeGmailService.deliver(
        sender=sender or vendor.invited_email,
        subject=f"Re: {vendor.reference} · Details received: now send your documents",
        # Each vendor's files are its own: the same bytes on two vendors is RISK_DOCUMENT_REUSED.
        attachments=samples.document_files(pipeline.current_values(vendor), names,
                                           tag=f"{vendor.reference} {sender or ''} {len(names)}"),
    )
    intake.poll(reference=vendor.reference, throttle=False)


def _resubmit(vendor, plan):
    """Flow 3: the pending email's correction link → resubmission request (auto-granted) → full form."""
    token = vendor.access_tokens.filter(
        purpose=access.Purpose.CORRECTION, used_at__isnull=True, expires_at__gt=clock.now()).last()
    if token is None:  # the pending email goes out on commit; inside a test transaction it hasn't yet
        token = access.issue(vendor, access.Purpose.CORRECTION, actor="system").token
    pipeline.request_resubmission(vendor, sections=plan["sections"], reason=plan["reason"])
    latest = pipeline.latest_submission(vendor)
    values = {name: getattr(latest, name) for name in pipeline.SUBMISSION_FIELDS}
    pipeline.submit_resubmission(vendor, {**values, **plan["values"]}, token=token)

