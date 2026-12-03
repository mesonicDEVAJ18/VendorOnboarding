"""Issue 1.5: Flow 1 end to end, plus the cross-cutting auth guarantees.

The unit tests for each piece live in test_roles.py (1.1), test_team.py (1.2),
test_vendor_links.py (1.3) and test_new_link.py (1.4).
"""

import re
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from onboarding import access
from onboarding.access import Purpose
from onboarding.models import AccessToken, AuditEvent

from .conftest import PASSWORD

User = get_user_model()

SITE = "https://onboarding.example"
NEW_PASSWORD = "Ledger-river-42"


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


def first_path(message, prefix):
    match = re.search(re.escape(SITE) + rf"({prefix}[^\s\"<]+)", message.text)
    assert match, message.text
    return match.group(1)


# --- Team: Flow 1 end to end ---------------------------------------------------------


@pytest.mark.urls("config.urls")
def test_admin_invites_a_reviewer_who_logs_in_with_a_scoped_view(
    client, team_admin, site, django_capture_on_commit_callbacks
):
    # The admin logs in by email and adds a reviewer.
    assert client.post(reverse("login"), {"username": "LEAD@example.com", "password": PASSWORD}).status_code == 302
    with django_capture_on_commit_callbacks(execute=True):
        client.post("/admin/accounts/user/add/", {
            "email": "neha@example.com", "first_name": "Neha", "last_name": "", "role": "reviewer",
        })
    client.post(reverse("logout"))

    # The reviewer sets a password from the email, then logs in.
    form_url = client.get(first_path(site.outbox(to="neha@example.com")[0], "/password/set/"))["Location"]
    client.post(form_url, {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
    response = client.post(reverse("login"), {"username": "neha@example.com", "password": NEW_PASSWORD})
    assert response["Location"] == reverse("tracker")

    # Role-scoped: the tracker is readable; the Django admin is for admins only (#98).
    header = client.get(reverse("tracker")).content.decode()
    assert ">neha@example.com</span>" in header and 'site-header__role">Reviewer<' in header
    assert 'href="/admin/"' not in header
    for path in ["/admin/", "/admin/onboarding/vendor/", "/admin/accounts/user/", "/admin/onboarding/vendor/add/"]:
        assert client.get(path).status_code == 403, path

    actions = list(AuditEvent.objects.order_by("pk").values_list("action", flat=True))
    for action in ["team.logged_in", "admin.user.created", "team.password_link_sent",
                   "team.logged_out", "team.password_set"]:
        assert action in actions, action


# --- Team: no way around the role ----------------------------------------------------


@pytest.mark.urls("config.urls")
@pytest.mark.parametrize("path", ["/admin/", "/admin/onboarding/vendor/", "/admin/accounts/user/", "/ui/", "/ui/email/"])
def test_every_team_page_needs_a_login(client, db, path):
    response = client.get(path)
    assert response.status_code == 302
    assert response["Location"].startswith("/login/") or response["Location"].startswith("/admin/login/")


@pytest.mark.urls("config.urls")
def test_admin_form_cannot_grant_superuser_staff_or_groups(team_admin_client, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        team_admin_client.post("/admin/accounts/user/add/", {
            "email": "sneaky@example.com", "first_name": "", "last_name": "", "role": "reviewer",
            "is_superuser": "on", "groups": "1", "user_permissions": "1",
        })
    member = User.objects.get(email="sneaky@example.com")
    assert not member.is_superuser
    assert not member.groups.exists() and not member.user_permissions.exists()


@pytest.mark.urls("config.urls")
def test_reviewer_cannot_promote_themselves(reviewer_client, reviewer):
    response = reviewer_client.post(f"/admin/accounts/user/{reviewer.pk}/change/", {
        "first_name": "Ravi", "last_name": "", "role": "admin", "is_active": "on",
    })
    assert response.status_code == 403
    assert User.objects.get(pk=reviewer.pk).role == "reviewer"


@pytest.mark.urls("config.urls")
def test_deactivation_ends_an_open_session(reviewer_client, reviewer):
    assert reviewer_client.get("/tracker/").status_code == 200
    User.objects.filter(pk=reviewer.pk).update(is_active=False)
    response = reviewer_client.get("/tracker/")
    assert response.status_code == 302 and "/login/" in response["Location"]


@pytest.mark.urls("config.urls")
def test_password_change_ends_other_sessions(reviewer_client, reviewer):
    reviewer.set_password(NEW_PASSWORD)
    reviewer.save()
    assert reviewer_client.get("/tracker/").status_code == 302


# --- Vendors: Flow 1 end to end ------------------------------------------------------


@pytest.mark.urls("tests.vendor_link_urls")
def test_vendor_link_lifecycle(client, vendor, site, clock):
    # Invite-style form link: opens, is spent by the submission, then offers a status link.
    form = access.issue(vendor, Purpose.FORM)
    form_path = form.url.removeprefix(SITE)
    assert client.get(form_path).status_code == 200
    access.consume(form.token)
    assert client.get(form_path).status_code == 410
    client.post(reverse("vendor_new_link", args=[form.raw]))
    status_path = first_path(site.outbox(to=vendor.invited_email)[0], "/v/status/")

    # The status link is reusable (Refresh) until it expires, then a new one can be asked for.
    for _ in range(3):
        assert client.get(status_path).status_code == 200
    clock.advance(timedelta(days=5))
    assert client.get(status_path).status_code == 410
    raw = status_path.split("/")[3]
    client.post(reverse("vendor_new_link", args=[raw]))
    newest = first_path(site.outbox(to=vendor.invited_email)[-1], "/v/status/")
    assert client.get(newest).status_code == 200

    # Every message went to the invited address and nowhere else.
    assert {tuple(m.to) for m in site.outbox()} == {("ops@acme.example",)}


@pytest.mark.urls("tests.vendor_link_urls")
def test_vendor_links_never_log_anyone_in(client, vendor):
    link = access.issue(vendor, Purpose.STATUS)
    client.get(link.url.removeprefix(SITE))
    assert "_auth_user_id" not in client.session
    assert client.get("/admin/").status_code == 302


@pytest.mark.urls("tests.vendor_link_urls")
def test_no_token_or_hash_ever_reaches_the_audit_log(client, vendor, site, clock):
    raws = []
    link = access.issue(vendor, Purpose.FORM)
    raws.append(link.raw)
    access.consume(link.token)
    raws.append(access.issue(vendor, Purpose.FORM).raw)
    raws.append(access.issue(vendor, Purpose.FORM).raw)  # supersedes
    clock.advance(timedelta(days=6))
    client.post(reverse("vendor_new_link", args=[raws[-1]]))

    hashes = list(AccessToken.objects.values_list("token_hash", flat=True))
    log = " ".join(str(e) for e in AuditEvent.objects.values_list("before", "after"))
    assert AuditEvent.objects.filter(action__startswith="access_token.").count() >= 5
    for secret in raws + hashes:
        assert secret not in log
    assert "token_hash" not in log
