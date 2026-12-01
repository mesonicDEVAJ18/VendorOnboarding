"""Shared fixtures: people, a vendor, the fake Gmail mailbox and the clock."""

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache

from onboarding import clock as clock_module
from onboarding.gmail.fake import FakeGmailService
from onboarding.models import Vendor

PASSWORD = "pw-123456!"


@pytest.fixture(autouse=True)
def _isolate_global_state():
    """The fake mailbox, the clock and the cache are process-wide; start every test clean."""
    FakeGmailService.reset()
    clock_module.unfreeze()
    cache.clear()  # intake throttles live in the cache
    yield
    FakeGmailService.reset()
    clock_module.unfreeze()
    cache.clear()


# --- People ------------------------------------------------------------------------


@pytest.fixture
def reviewer(db):
    return get_user_model().objects.create_user(
        email="rev@example.com", password=PASSWORD, first_name="Ravi", role="reviewer"
    )


@pytest.fixture
def team_admin(db):
    return get_user_model().objects.create_user(
        email="lead@example.com", password=PASSWORD, first_name="Asha", role="admin"
    )


@pytest.fixture
def reviewer_client(client, reviewer):
    client.force_login(reviewer)
    return client


@pytest.fixture
def team_admin_client(client, team_admin):
    client.force_login(team_admin)
    return client


# --- Vendors -----------------------------------------------------------------------


@pytest.fixture
def vendor(db):
    return Vendor.objects.create(name="Acme Technologies", invited_email="ops@acme.example")


# --- Gmail and time ----------------------------------------------------------------


@pytest.fixture
def fake_gmail(settings):
    """Route get_gmail_service() to the in-memory fake. Returns the class: use
    ``fake_gmail.outbox(to=...)`` and ``fake_gmail.fail.add("send")``."""
    settings.GMAIL_SERVICE = "onboarding.gmail.fake.FakeGmailService"
    settings.GMAIL_SENDER = "onboarding@example.com"
    settings.GMAIL_SENDER_NAME = "Vendor Onboarding"
    return FakeGmailService


class _Clock:
    """Test handle on onboarding.clock: ``clock.advance(timedelta(days=6))``."""

    now = staticmethod(clock_module.now)
    advance = staticmethod(clock_module.advance)
    freeze = staticmethod(clock_module.freeze)
    at = staticmethod(clock_module.at)


@pytest.fixture
def clock():
    """Freeze the clock at the real current time; move it with ``clock.advance()``."""
    clock_module.freeze(clock_module.now())
    return _Clock()
