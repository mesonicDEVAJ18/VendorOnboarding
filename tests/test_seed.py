"""Seed on deploy (issue #16): admin, reference lists and fixture vendors, each idempotent."""

import importlib

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError

from onboarding import fixture_vendors, reference, seed
from onboarding.models import AuditEvent, Vendor

pytestmark = pytest.mark.django_db

User = get_user_model()


@pytest.fixture
def admin_env(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "Owner@Example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "seed-pass-1234!")


@pytest.fixture
def loads(monkeypatch):
    """Record fixture loads instead of running the 11 fixture vendors (AGENTS.md: tests never call load())."""
    calls = []
    monkeypatch.setattr(fixture_vendors, "load", lambda **kw: calls.append(kw) or [])
    return calls


def test_admin_created_from_env(admin_env, loads):
    result = seed.run()
    assert result.ok, result.errors
    assert result.steps["admin"] == "created owner@example.com"
    user = User.objects.get(email="owner@example.com")
    assert user.is_superuser and user.is_staff and user.is_active
    assert user.role == User.Role.ADMIN
    assert user.check_password("seed-pass-1234!")
    event = AuditEvent.objects.get(action="team.member_added")
    assert event.actor_type == "system" and event.after["email"] == "owner@example.com"


def test_admin_kept_and_password_never_reset(admin_env, loads, monkeypatch):
    seed.run()
    monkeypatch.setenv("ADMIN_PASSWORD", "a-different-pass-99!")
    result = seed.run()
    assert result.steps["admin"] == "kept (owner@example.com)"
    assert User.objects.count() == 1
    assert User.objects.get().check_password("seed-pass-1234!")
    assert AuditEvent.objects.filter(action="team.member_added").count() == 1


def test_admin_skipped_without_env(monkeypatch, loads):
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    result = seed.run()
    assert result.steps["admin"].startswith("skipped")
    assert not User.objects.exists()


def test_reviewer_created_from_env(loads, monkeypatch):
    monkeypatch.setenv("REVIEWER_EMAIL", "Rev@Example.com")
    monkeypatch.setenv("REVIEWER_PASSWORD", "review-pass-1234!")
    assert seed.run().steps["reviewer"] == "created rev@example.com"
    user = User.objects.get(email="rev@example.com")
    assert user.role == User.Role.REVIEWER and not user.is_superuser and user.is_staff and user.is_active
    assert user.check_password("review-pass-1234!")
    assert AuditEvent.objects.get(action="team.member_added", after__email="rev@example.com").after["role"] == "reviewer"
    monkeypatch.setenv("REVIEWER_PASSWORD", "a-different-pass-99!")
    assert seed.run().steps["reviewer"] == "kept (rev@example.com)"
    assert User.objects.get(email="rev@example.com").check_password("review-pass-1234!")


def test_reviewer_skipped_without_env(loads, monkeypatch):
    monkeypatch.delenv("REVIEWER_EMAIL", raising=False)
    monkeypatch.delenv("REVIEWER_PASSWORD", raising=False)
    assert seed.run().steps["reviewer"].startswith("skipped")


def test_lists_kept_when_installed(loads):
    # conftest installs the small test lists for every db test.
    result = seed.run()
    assert "ofac kept" in result.steps["lists"] and "ifsc kept" in result.steps["lists"]


def test_fixtures_loaded_only_on_an_empty_database(loads):
    assert seed.run().steps["fixtures"] == "loaded 0 fixture vendors"
    assert loads == [{}]
    Vendor.objects.create(name="Existing Co", invited_email="existing@example.com")
    assert seed.run().steps["fixtures"] == "kept (1 vendors)"
    assert len(loads) == 1


def test_failing_step_reported_and_the_rest_still_run(admin_env, loads, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("network down")

    monkeypatch.setattr(reference, "seed", broken)
    result = seed.run()
    assert result.errors == {"lists": "OSError: network down"}
    assert result.steps["admin"].startswith("created") and "fixtures" in result.steps
    with pytest.raises(CommandError):
        call_command("seed")


def test_command_prints_each_step(admin_env, loads, capsys):
    call_command("seed")
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "seed: started"
    assert out[1] == "seed admin: created owner@example.com"
    assert out[2].startswith("seed reviewer: ")
    assert out[3].startswith("seed demo: ")
    assert out[4].startswith("seed lists: ") and out[5].startswith("seed fixtures: ")


def test_each_step_is_reported_as_it_finishes(admin_env, loads, monkeypatch):
    seen = []
    monkeypatch.setattr(reference, "seed", lambda: (_ for _ in ()).throw(OSError("network down")))
    seed.run(report=lambda name, outcome, failed: seen.append((name, failed)))
    assert seen == [("admin", False), ("reviewer", False), ("demo", False), ("lists", True), ("fixtures", False)]


def test_https_settings(monkeypatch):
    """Production is HTTPS with HSTS; SECURE_SSL_REDIRECT=False (docker-compose) turns the lot off."""
    import config.settings as settings_module

    monkeypatch.setenv("DEBUG", "False")
    monkeypatch.delenv("SECURE_SSL_REDIRECT", raising=False)
    try:
        prod = importlib.reload(settings_module)
        assert prod.SECURE_SSL_REDIRECT and prod.SESSION_COOKIE_SECURE and prod.CSRF_COOKIE_SECURE
        assert prod.SECURE_HSTS_SECONDS == 3600 and prod.SECURE_HSTS_INCLUDE_SUBDOMAINS

        monkeypatch.setenv("SECURE_SSL_REDIRECT", "False")
        local = importlib.reload(settings_module)
        assert not (local.SECURE_SSL_REDIRECT or local.SESSION_COOKIE_SECURE or local.CSRF_COOKIE_SECURE)
        assert local.SECURE_HSTS_SECONDS == 0
    finally:
        monkeypatch.undo()
        importlib.reload(settings_module)


# --- Demo logins (accounts.demo) --------------------------------------------------------------

def test_demo_logins_seeded_and_shown_on_home(settings, loads, client):
    from accounts import demo

    settings.DEMO_LOGINS = True
    assert seed.run().steps["demo"] == "created demo-admin@example.com, created demo-reviewer@example.com"
    admin = User.objects.get(email="demo-admin@example.com")
    reviewer = User.objects.get(email="demo-reviewer@example.com")
    assert admin.role == User.Role.ADMIN and not admin.is_superuser  # never the break-glass admin
    assert reviewer.role == User.Role.REVIEWER
    html = client.get("/").content.decode()
    for login in demo.logins():
        assert login.email in html and login.password in html
        assert client.login(username=login.email, password=login.password)
    # Idempotent; a password a visitor changed is set back, so the home page stays right.
    reviewer.set_password("changed-by-a-visitor")
    reviewer.save()
    assert seed.run().steps["demo"] == "kept demo-admin@example.com, updated demo-reviewer@example.com"
    assert User.objects.get(pk=reviewer.pk).check_password(demo.password_for(reviewer.email))
    assert seed.run().steps["demo"] == "kept demo-admin@example.com, kept demo-reviewer@example.com"


def test_demo_logins_off_hidden_and_deactivated(settings, loads, client):
    settings.DEMO_LOGINS = True
    seed.run()
    settings.DEMO_LOGINS = False
    assert "demo-admin@example.com" not in client.get("/").content.decode()
    assert seed.run().steps["demo"] == "deactivated demo-admin@example.com, deactivated demo-reviewer@example.com"
    assert not User.objects.filter(email__startswith="demo-", is_active=True).exists()
    assert seed.run().steps["demo"] == "off"


def test_demo_passwords_follow_the_secret_key(settings):
    from accounts import demo

    first = demo.password_for("demo-admin@example.com")
    settings.SECRET_KEY = "another-deploy-key"
    assert demo.password_for("demo-admin@example.com") != first
