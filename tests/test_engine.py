"""Issue 2.4: the rules engine framework, versioning and the status decision."""

import pytest

from onboarding import pipeline
from onboarding.models import (
    AppendOnlyError, AuditEvent, CheckResult, Decision, Document, DocumentType, Outcome, Stage,
    Submission, Vendor,
)
from onboarding.rules import engine
from onboarding.rules.engine import Result, decide

S = Decision.Status


@pytest.fixture
def registry(monkeypatch):
    """An empty registry the test fills with its own checks."""
    checks = []
    monkeypatch.setattr(engine, "REGISTRY", checks)
    return checks


def add(registry, code, stage, result, *, needs_documents=False):
    registry.append(engine.Check(code, stage, lambda ctx: result, code.title(), needs_documents))


def make_submission(vendor, version=1, **values):
    return Submission.objects.create(vendor=vendor, version=version, legal_name="Acme", country="IN", **values)


def give_documents(vendor, *types):
    for doc_type in types or [DocumentType.PAN]:
        Document.objects.create(vendor=vendor, doc_type=doc_type, filename=f"{doc_type}_a.pdf",
                                gmail_message_id="m1", gmail_attachment_id="a1", sha256=f"{vendor.pk}{doc_type}".ljust(64, "0"))


@pytest.mark.parametrize("outcomes, expected", [
    ([], S.APPROVED),
    ([Outcome.PASS, Outcome.WARN], S.APPROVED),
    ([Outcome.PASS, Outcome.FIX], S.ACTION_NEEDED),
    ([Outcome.FIX, Outcome.REVIEW], S.UNDER_REVIEW),
    ([Outcome.FIX, Outcome.REVIEW, Outcome.REJECT, Outcome.PASS], S.REJECTED),
    ([Outcome.REJECT], S.REJECTED),
])
def test_decision_precedence(outcomes, expected):
    assert decide(outcomes) == expected


def test_run_stores_one_result_per_check_in_stage_order(vendor, registry):
    add(registry, "LATE", Stage.RISK, engine.passed("ok"))
    add(registry, "EARLY", Stage.COMPLETENESS, engine.fix("Add your PAN.", "PAN missing", fields=["tax_ids"]))
    give_documents(vendor)
    submission = make_submission(vendor)

    run = engine.run(submission, trigger="test")
    assert [r.code for r in run.results] == ["EARLY", "LATE"]
    early = CheckResult.objects.get(code="EARLY")
    assert (early.stage, early.outcome, early.fields) == (Stage.COMPLETENESS, Outcome.FIX, ["tax_ids"])
    assert early.vendor_message == "Add your PAN." and early.internal_note == "PAN missing"
    assert early.duration_us >= 1

    assert run.decision.status == S.ACTION_NEEDED and run.decision.decided_by is None
    vendor.refresh_from_db()
    assert vendor.status == Vendor.Status.ACTION_NEEDED
    made = AuditEvent.objects.get(action="decision.made")
    assert made.after["status"] == S.ACTION_NEEDED and made.after["counts"]["fix"] == 1
    ran = AuditEvent.objects.get(action="pipeline.ran")
    assert ran.after["trigger"] == "test" and ran.after["waiting_for_documents"] is False
    changed = AuditEvent.objects.get(action="vendor.status_changed")
    assert changed.actor_type == "system" and changed.after == {"status": "action_needed"}


def test_review_and_reject_never_carry_a_vendor_message(vendor, registry):
    add(registry, "R", Stage.CROSS_FIELD, Result(Outcome.REVIEW, "leaky", "names differ"))
    add(registry, "X", Stage.RISK, Result(Outcome.REJECT, "leaky", "duplicate bank"))
    give_documents(vendor)
    engine.run(make_submission(vendor), trigger="test")
    assert set(CheckResult.objects.values_list("vendor_message", flat=True)) == {""}
    assert Decision.objects.get().status == S.REJECTED


def test_without_documents_the_run_waits(vendor, registry):
    add(registry, "FIELDS", Stage.COMPLETENESS, engine.passed())
    add(registry, "DOCS", Stage.DOCUMENTS, engine.passed(), needs_documents=True)
    run = engine.run(make_submission(vendor), trigger="form")

    assert [r.code for r in run.results] == ["FIELDS"]
    assert [c.code for c in run.waiting] == ["DOCS"]
    assert run.waiting_for_documents and run.decision is None
    assert not Decision.objects.exists()
    vendor.refresh_from_db()
    assert vendor.status == Vendor.Status.SUBMITTED


def test_held_documents_do_not_count_as_received(vendor, registry):
    Document.objects.create(vendor=vendor, doc_type=DocumentType.PAN, filename="PAN.pdf",
                            gmail_message_id="m", gmail_attachment_id="a", held=True)
    run = engine.run(make_submission(vendor), trigger="test")
    assert run.waiting_for_documents


def test_context_has_latest_document_per_type_and_previous_version(vendor, registry):
    seen = {}

    def spy(ctx):
        seen.update(docs=ctx.documents, previous=ctx.previous, pack=ctx.pack.code, unrecognised=ctx.unrecognised)
        return engine.passed()

    registry.append(engine.Check("SPY", Stage.INTAKE, spy, "Spy"))
    give_documents(vendor, DocumentType.PAN, DocumentType.UNKNOWN)
    newer = Document.objects.create(vendor=vendor, doc_type=DocumentType.PAN, filename="PAN_new.pdf",
                                    gmail_message_id="m2", gmail_attachment_id="a2")
    v1 = make_submission(vendor)
    v2 = make_submission(vendor, version=2)
    engine.run(v2, trigger="test")
    assert seen["docs"] == {DocumentType.PAN: newer}
    assert seen["previous"] == v1 and seen["pack"] == "IN" and len(seen["unrecognised"]) == 1


def test_a_version_runs_once(vendor, registry):
    add(registry, "A", Stage.INTAKE, engine.passed())
    submission = make_submission(vendor)
    engine.run(submission, trigger="test")
    with pytest.raises(ValueError):
        engine.run(submission, trigger="again")


def test_results_and_decisions_are_append_only(vendor, registry):
    add(registry, "A", Stage.INTAKE, engine.passed())
    give_documents(vendor)
    engine.run(make_submission(vendor), trigger="test")
    with pytest.raises(AppendOnlyError):
        CheckResult.objects.update(outcome="fix")
    with pytest.raises(AppendOnlyError):
        Decision.objects.get().delete()


def test_bad_check_return_rolls_back_the_run(vendor, registry):
    registry.append(engine.Check("BAD", Stage.INTAKE, lambda ctx: "pass", "Bad"))
    submission = make_submission(vendor)
    with pytest.raises(TypeError):
        engine.run(submission, trigger="test")
    assert not CheckResult.objects.exists() and not AuditEvent.objects.filter(action="pipeline.ran").exists()


CATALOGUE = {"rule": "Always passes.", "authority": "Tests", "kind": "Policy", "outcomes": ("pass",)}


def test_duplicate_codes_are_refused(registry):
    engine.check("ONE", Stage.INTAKE, title="One", **CATALOGUE)(lambda ctx: engine.passed())
    with pytest.raises(ValueError):
        engine.check("ONE", Stage.FORMAT, title="Again", **CATALOGUE)(lambda ctx: engine.passed())


def test_handlers_run_after_commit(vendor, registry, monkeypatch, django_capture_on_commit_callbacks):
    calls = []
    monkeypatch.setitem(engine.HANDLERS, S.APPROVED, [lambda v, d: calls.append((v.pk, d.status))])
    give_documents(vendor)
    with django_capture_on_commit_callbacks(execute=True):
        engine.run(make_submission(vendor), trigger="test")
    assert calls == [(vendor.pk, S.APPROVED)]


def test_stage_views(vendor, registry):
    add(registry, "F", Stage.FORMAT, engine.fix("x", "y"))
    add(registry, "P", Stage.FORMAT, engine.passed())
    add(registry, "D", Stage.DOCUMENTS, engine.passed(), needs_documents=True)
    assert all(view.waiting for view in engine.stage_views(None))

    submission = make_submission(vendor)
    engine.run(submission, trigger="form")
    views = {v.stage: v for v in engine.stage_views(submission)}
    assert len(views) == 6 and views[Stage.FORMAT].counter == "3/6"
    assert views[Stage.FORMAT].outcome == Outcome.FIX and not views[Stage.FORMAT].waiting
    assert views[Stage.DOCUMENTS].waiting and views[Stage.DOCUMENTS].outcome is None
    assert not views[Stage.RISK].has_checks


# --- Versions -------------------------------------------------------------------------------


def test_new_version_records_changed_fields(vendor, registry):
    base = {name: "" for name in pipeline.SUBMISSION_FIELDS}
    base.update(tax_ids=[], gst_registered=True, gst_declaration=False, insurance_expiry=None, trc_expiry=None)
    v1 = pipeline.new_version(vendor, kind=Submission.Kind.INITIAL,
                              values={**base, "legal_name": "Acme", "account_number": "1"}, actor="vendor")
    assert v1.version == 1 and set(v1.changed_fields) == {"legal_name", "account_number", "gst_registered"}
    v2 = pipeline.new_version(vendor, kind=Submission.Kind.FULL_RESUBMISSION,
                              values={**base, "legal_name": "Acme", "account_number": "2"}, actor="vendor")
    assert v2.version == 2 and v2.changed_fields == ["account_number"]
    assert AuditEvent.objects.filter(action="submission.created").count() == 2


def test_form_submit_waits_for_documents(client, vendor, settings, fake_gmail):
    from onboarding import access

    link = access.issue(vendor, access.Purpose.FORM)
    client.post(link.path, {"country": "IN", "legal_name": "Acme"})
    assert not AuditEvent.objects.filter(action="pipeline.ran").exists()  # no run on the form alone
    assert AuditEvent.objects.get(action="pipeline.waiting").after == {"trigger": "form", "waiting": ["documents"]}
    vendor.refresh_from_db()
    assert vendor.status == Vendor.Status.SUBMITTED and not Decision.objects.exists()
