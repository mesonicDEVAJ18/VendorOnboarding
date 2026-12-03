"""Shared fixtures: people, a vendor, the fake Gmail mailbox, the clock and the fixture vendors."""

import dataclasses

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache

from onboarding import clock as clock_module
from onboarding.gmail.fake import FakeGmailService
from onboarding.models import Vendor

PASSWORD = "pw-123456!"
SITE = "https://onboarding.example"


def pytest_collection_modifyitems(items):
    """Within each module, run the tests on the fixture vendors last: their module-wide load
    (``fixture_vendor_rows``) stays until the module ends, and the other tests expect an empty
    database. Modules keep their order, and so do the tests within each group."""
    modules = {}
    for item in items:
        modules.setdefault(item.nodeid.split("::")[0], len(modules))
    items.sort(key=lambda item: (modules[item.nodeid.split("::")[0]],
                                 "fixture_vendor_rows" in getattr(item, "fixturenames", ())))


@pytest.fixture(autouse=True, scope="session")
def _fast_password_hasher():
    """Django's default PBKDF2 takes ~0.3 s a hash; tests only need passwords to check."""
    from django.conf import settings
    from django.contrib.auth import hashers

    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    hashers.get_hashers.cache_clear()
    hashers.get_hashers_by_algorithm.cache_clear()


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


@pytest.fixture(autouse=True)
def _no_list_downloads(monkeypatch):
    """Reference list sources never touch the network in tests: each reports the installed
    version unchanged (so the daily job's ``lists`` step is quiet). test_reference_lists and
    test_gst_registry patch them with fixed inputs."""
    from onboarding.reference import sources

    def offline(*args, **kwargs):
        raise OSError("No network in tests.")

    def unchanged(current):
        if current is None:
            raise OSError("No network in tests.")
        return None

    monkeypatch.setattr(sources, "_open", offline)
    for kind in ("ofac", "ifsc"):
        monkeypatch.setattr(sources, kind, unchanged)
    # The simulated GST registry is a repo file, not the network; tests run without it unless a
    # test installs one (tests/lists.install_gst), so ad-hoc GSTINs aren't asked to be fixed.
    monkeypatch.setattr(sources, "gst", lambda current: None)


@pytest.fixture(autouse=True)
def _reference_lists(request):
    """Every test with database access runs against fixed small reference lists (#88)."""
    if not ({"db", "transactional_db"} & set(request.fixturenames) or request.node.get_closest_marker("django_db")):
        return
    request.getfixturevalue("transactional_db" if "transactional_db" in request.fixturenames else "db")
    from .lists import install_lists

    install_lists()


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


@pytest.fixture(scope="module")
def fixture_vendor_rows(django_db_setup, django_db_blocker):
    """The 11 fixture vendors, run through the pipeline once per test module (~5 s a load).

    They live in a transaction held open for the module: each test's ``db`` fixture nests a
    savepoint inside it, so a test's own writes still roll back, and the load rolls back at the
    end of the module. Tests take vendors through ``fixture_vendors_by_key`` (fresh instances)."""
    from django.db import transaction
    from django.test import TestCase, override_settings

    from onboarding import fixture_vendors

    from .lists import install_gst, install_lists, registry_entries

    fake = {"GMAIL_SERVICE": "onboarding.gmail.fake.FakeGmailService",
            "GMAIL_SENDER": "onboarding@example.com", "GMAIL_SENDER_NAME": "Vendor Onboarding"}
    with django_db_blocker.unblock(), override_settings(SITE_URL=SITE, **fake), transaction.atomic():
        install_lists()
        # As on the live site, with the simulated GST registry (#99): the fixtures' own rows.
        install_gst(registry_entries(f.values for f in fixture_vendors.fixtures() if f.values))
        with TestCase.captureOnCommitCallbacks(execute=True):
            rows = fixture_vendors.load()
        FakeGmailService.reset()
        clock_module.unfreeze()
        cache.clear()
        yield rows
        transaction.set_rollback(True)


@pytest.fixture
def fixture_vendors_loaded(fixture_vendor_rows, db, settings, fake_gmail):
    """{fixture key: fixture_vendors.Loaded} for the module's fixture vendors, each vendor re-read
    for this test, so no test sees an instance another test changed."""
    settings.SITE_URL = SITE
    return {row.fixture.key: dataclasses.replace(row, vendor=Vendor.objects.get(pk=row.vendor.pk))
            for row in fixture_vendor_rows}


@pytest.fixture
def fixture_vendors_by_key(fixture_vendors_loaded):
    """{fixture key: Vendor} for the module's fixture vendors."""
    return {key: row.vendor for key, row in fixture_vendors_loaded.items()}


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
