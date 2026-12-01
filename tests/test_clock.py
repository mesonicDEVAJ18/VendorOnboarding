"""The fake clock harness (issue 5.1): time travel for the daily job's tests."""

from datetime import UTC, datetime, timedelta

import pytest

from onboarding import access, clock as clock_module, pipeline, samples
from onboarding.audit import record
from onboarding.models import AuditEvent, Document, Submission

pytestmark = pytest.mark.django_db

MORNING = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def test_freeze_advance_and_unfreeze():
    clock_module.freeze(MORNING)
    assert clock_module.now() == MORNING and clock_module.is_frozen()
    assert clock_module.advance(timedelta(days=5)) == MORNING + timedelta(days=5)
    clock_module.unfreeze()
    assert not clock_module.is_frozen()
    assert abs(clock_module.now() - datetime.now(UTC)) < timedelta(minutes=1)


def test_freeze_needs_an_aware_time():
    with pytest.raises(ValueError):
        clock_module.freeze(datetime(2026, 12, 1, 9, 0))


def test_at_restores_a_running_clock():
    with clock_module.at(MORNING) as when:
        assert when == MORNING and clock_module.now() == MORNING
    assert not clock_module.is_frozen()


def test_at_restores_a_frozen_clock_even_after_an_error(clock):
    before = clock.now()
    with pytest.raises(RuntimeError), clock.at(MORNING):
        clock.advance(timedelta(days=3))
        raise RuntimeError
    assert clock.now() == before


def test_records_carry_the_clocks_time(vendor, clock):
    clock.freeze(MORNING)
    submission = pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, actor="vendor",
                                      values=samples.india_company())
    link = access.issue(vendor, access.Purpose.STATUS)
    clock.advance(timedelta(days=20))
    with clock.at(MORNING + timedelta(days=40)):
        event = record("test.travelled", target=vendor)
    assert submission.created_at == MORNING
    assert link.token.created_at == MORNING and link.token.expires_at == MORNING + timedelta(days=5)
    assert event.created_at == MORNING + timedelta(days=40)
    assert AuditEvent.objects.filter(action="submission.created").get().created_at == MORNING
    assert Document._meta.get_field("created_at").default is clock_module.now
