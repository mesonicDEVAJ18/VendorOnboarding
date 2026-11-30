"""Shared fixtures: a vendor and the fake Gmail mailbox."""

import pytest

from onboarding.gmail.fake import FakeGmailService
from onboarding.models import Vendor


@pytest.fixture(autouse=True)
def _isolate_global_state():
    """The fake mailbox is process-wide; start every test clean."""
    FakeGmailService.reset()
    yield
    FakeGmailService.reset()


@pytest.fixture
def vendor(db):
    return Vendor.objects.create(name="Acme Technologies", invited_email="ops@acme.example")


@pytest.fixture
def fake_gmail(settings):
    """Route get_gmail_service() to the in-memory fake. Returns the class: use
    ``fake_gmail.outbox(to=...)`` and ``fake_gmail.fail.add("send")``."""
    settings.GMAIL_SERVICE = "onboarding.gmail.fake.FakeGmailService"
    settings.GMAIL_SENDER = "onboarding@example.com"
    settings.GMAIL_SENDER_NAME = "Vendor Onboarding"
    return FakeGmailService
