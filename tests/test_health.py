"""The full health check (`/health/`, config/health.py): every dependency, one named check each."""

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from config import health
from onboarding import audit, reference
from onboarding.models import ReferenceList

from .lists import install_gst

pytestmark = pytest.mark.django_db

URL = reverse("health")


def _ok_ocr(check):
    check.summary = "tesseract test reads a sample image."


@pytest.fixture(autouse=True)
def offline(monkeypatch, settings, fake_gmail):
    """No network, no Tesseract dependence; settings a production site would have."""
    settings.SITE_URL = "https://onboarding.example.com"
    settings.DAILY_JOB_TOKEN = "token"
    calls = []
    tag = reference.current(ReferenceList.Kind.IFSC).source_version  # probes run in threads: no DB there

    def head(url, timeout=health.HEAD_TIMEOUT, *, follow=True):
        calls.append(url)
        if "razorpay" in url:
            return 302, f"https://github.com/razorpay/ifsc/releases/tag/{tag}"
        return 200, ""

    monkeypatch.setattr(health, "_head", head)
    monkeypatch.setattr(health, "_get_json", lambda url, timeout=5: render_status())
    monkeypatch.delenv("RENDER", raising=False)
    probes = tuple((k, label, _ok_ocr if k == "ocr" else f) for k, label, f in health.PROBES)
    monkeypatch.setattr(health, "PROBES", probes)
    return calls


def render_status(*, web="operational", incidents=(), region="Singapore"):
    """Render's Statuspage summary, trimmed to what the check reads."""
    group = {"id": "g1", "name": region, "status": "operational", "group": True, "group_id": None}
    parts = [{"id": f"c{i}", "name": name, "status": web if name.startswith("Web") else "operational",
              "group": False, "group_id": "g1"} for i, name in enumerate(health.RENDER_COMPONENTS)]
    return {"status": {"description": "All Systems Operational"}, "components": [group, *parts],
            "incidents": [{"name": name, "status": "investigating"} for name in incidents]}


@pytest.fixture
def daily_ran():
    audit.record("job.daily_ran", after={"started": None, "skipped": False, "steps": {}, "errors": {}})


def _checks(client, **params):
    return client.get(URL, {"format": "json", **params}).json()


def test_everything_ok_for_a_healthy_site(team_admin, reviewer, reviewer_client, daily_ran):
    install_gst()  # tests leave the GST registry out by default
    data = _checks(reviewer_client)
    states = {key: check["state"] for key, check in data["checks"].items()}
    assert set(states) == set(health.ORDER)
    # the fake Gmail, and not running on Render
    assert states == {**{key: "ok" for key in health.ORDER}, "gmail": "off", "render_service": "off"}
    assert data["status"] == "ok"


def test_anonymous_sees_states_only(client, reviewer):
    response = client.get(URL)
    assert response.status_code == 200
    html = response.content.decode()
    assert "Gmail API" in html and "Degraded" in html
    assert "Fake Gmail in use" not in html and "admin(s)" not in html and " ms<" not in html
    data = _checks(client)
    assert set(data) == {"status", "checked_at", "checks"}
    assert all(isinstance(state, str) for state in data["checks"].values())


def test_team_sees_what_each_check_found(reviewer_client):
    html = reviewer_client.get(URL).content.decode()
    assert "Fake Gmail in use" in html and "Check again" in html
    data = _checks(reviewer_client)
    assert data["checks"]["gmail"]["detail"]["backend"] == "FakeGmailService"
    assert "rules_version" in data["facts"]


def test_accept_header_gives_json(client):
    response = client.get(URL, HTTP_ACCEPT="application/json")
    assert response["Content-Type"] == "application/json"


def test_critical_check_down_is_503(client, monkeypatch):
    def broken(check):
        raise RuntimeError("connection refused")

    local = tuple((k, label, broken if k == "database" else f, crit) for k, label, f, crit in health.LOCAL)
    monkeypatch.setattr(health, "LOCAL", local)
    response = client.get(URL, {"format": "json"})
    assert response.status_code == 503
    assert response.json()["checks"]["database"] == "down"
    assert client.get(reverse("healthz")).status_code == 200  # the liveness probe is separate


def test_gmail_failure_is_down_but_the_site_only_degraded(reviewer_client, fake_gmail):
    fake_gmail.fail.add("profile")
    response = reviewer_client.get(URL, {"format": "json"})
    assert response.status_code == 200
    data = response.json()
    assert data["checks"]["gmail"]["state"] == "down"
    assert "profile failed" in data["checks"]["gmail"]["summary"]
    assert data["status"] == "degraded"


def test_ocr_missing_is_degraded(reviewer_client, monkeypatch):
    monkeypatch.setattr(health, "PROBES", tuple(
        (k, label, health.probe_ocr if k == "ocr" else f) for k, label, f in health.PROBES))
    monkeypatch.setattr("onboarding.reader.ocr.command", lambda: None)
    check = _checks(reviewer_client)["checks"]["ocr"]
    assert check["state"] == "degraded" and "isn't installed" in check["summary"]


def test_slow_probe_times_out(reviewer_client, monkeypatch):
    import time

    monkeypatch.setattr(health, "PROBE_TIMEOUT", 0.2)
    monkeypatch.setattr(health, "PROBES", tuple(
        (k, label, (lambda check: time.sleep(1)) if k == "ofac_source" else f) for k, label, f in health.PROBES))
    check = _checks(reviewer_client)["checks"]["ofac_source"]
    assert check["state"] == "down" and "Timed out" in check["summary"]


def test_daily_job(reviewer_client, settings, clock, daily_ran):
    assert _checks(reviewer_client)["checks"]["daily_job"]["state"] == "ok"
    clock.advance(health.DAILY_JOB_STALE + timedelta(minutes=1))
    check = _checks(reviewer_client, fresh="1")["checks"]["daily_job"]
    assert check["state"] == "degraded" and "more than a day" in check["summary"]
    settings.DAILY_JOB_TOKEN = ""
    assert _checks(reviewer_client, fresh="1")["checks"]["daily_job"]["state"] == "off"


def test_daily_job_never_ran(reviewer_client):
    check = _checks(reviewer_client)["checks"]["daily_job"]
    assert check["state"] == "degraded" and "never run" in check["summary"]


def test_overdue_reference_list_is_degraded(reviewer_client, clock):
    clock.advance(health.settings.REFERENCE_LIST_OVERDUE * 2)
    check = _checks(reviewer_client)["checks"]["reference_lists"]
    assert check["state"] == "degraded" and "overdue" in check["summary"]


def test_newer_ifsc_release_is_degraded(reviewer_client, monkeypatch):
    monkeypatch.setattr(health, "_head", lambda url, timeout=5, follow=True: (
        302, "https://github.com/razorpay/ifsc/releases/tag/v9.9.9"))
    check = _checks(reviewer_client)["checks"]["ifsc_source"]
    assert check["state"] == "degraded" and "v9.9.9" in check["summary"]


def test_missing_catalogue_is_degraded(reviewer_client, monkeypatch, tmp_path):
    monkeypatch.setattr(health, "locale_dir", lambda: tmp_path)
    check = _checks(reviewer_client)["checks"]["translations"]
    assert check["state"] == "degraded" and "hi, ta, de" in check["summary"]


def test_no_admin_is_down(reviewer_client):
    check = _checks(reviewer_client)["checks"]["team"]
    assert check["state"] == "down"


def test_report_is_cached_and_team_can_refresh(client, reviewer_client, offline):
    _checks(reviewer_client)
    probes = len(offline)
    _checks(reviewer_client)
    assert len(offline) == probes  # cached
    client.logout()
    _checks(client, fresh="1")
    assert len(offline) == probes  # anonymous can't skip the cache
    reviewer_client.force_login(get_user_model().objects.get(email="rev@example.com"))
    _checks(reviewer_client, fresh="1")
    assert len(offline) > probes


def test_footer_and_home_link_to_the_health_page(client):
    html = client.get("/").content.decode()
    assert f'href="{URL}"' in html


# --- Render -----------------------------------------------------------------------------


@pytest.mark.parametrize(("status", "expected", "words"), [
    (render_status(), "ok", "operational"),
    (render_status(web="degraded_performance"), "degraded", "Web Services - Free Tier degraded performance"),
    (render_status(incidents=["Slow deploys"]), "degraded", "Slow deploys"),
    (render_status(web="major_outage"), "down", "outage"),
    (render_status(region="Oregon"), "degraded", "no region named Singapore"),
])
def test_render_platform_status(reviewer_client, monkeypatch, status, expected, words):
    monkeypatch.setattr(health, "_get_json", lambda url, timeout=5: status)
    check = _checks(reviewer_client)["checks"]["render_platform"]
    assert check["state"] == expected and words in check["summary"]


@pytest.fixture
def on_render(monkeypatch, settings):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("RENDER_GIT_COMMIT", "4e9a2f7a8379abcdef")
    monkeypatch.setattr(health, "_memory", lambda: (200 * 1024 ** 2, 512 * 1024 ** 2))


def test_render_service_on_render(reviewer_client, on_render, offline):
    check = _checks(reviewer_client)["checks"]["render_service"]
    assert check["state"] == "ok", check["summary"]
    assert check["detail"]["commit"] == "4e9a2f7a8379" and check["detail"]["memory"] == "200 of 512 MB"
    assert "https://onboarding.example.com/healthz/" in offline  # through Render's edge


def test_render_service_memory_and_public_url(reviewer_client, on_render, monkeypatch):
    monkeypatch.setattr(health, "_memory", lambda: (480 * 1024 ** 2, None))
    check = _checks(reviewer_client)["checks"]["render_service"]
    assert check["state"] == "degraded" and "memory at 94%" in check["summary"]
    monkeypatch.setattr(health, "_head", lambda url, timeout=5, follow=True: (502, ""))
    check = _checks(reviewer_client, fresh="1")["checks"]["render_service"]
    assert check["state"] == "down" and "HTTP 502" in check["summary"]


def test_render_free_database_expiry(reviewer_client, on_render, clock):
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT min(applied) FROM django_migrations")
        (created,) = cursor.fetchone()
    clock.freeze(created + timedelta(days=20))
    check = _checks(reviewer_client)["checks"]["database"]
    assert check["state"] == "ok" and check["detail"]["days_left"] == 10
    clock.freeze(created + timedelta(days=25))
    check = _checks(reviewer_client, fresh="1")["checks"]["database"]
    assert check["state"] == "degraded" and "expires about" in check["summary"]
