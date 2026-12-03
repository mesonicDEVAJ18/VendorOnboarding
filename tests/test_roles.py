"""Issue 1.1: team login by email, and permissions from the role map only."""

import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser, Group, Permission
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import reverse

from accounts.access import admin_required, team_required
from accounts.roles import ADMIN, REVIEWER, ROLE_PERMISSIONS
from onboarding.models import AuditEvent

from .conftest import PASSWORD

User = get_user_model()

TRACKER_MODELS = [
    "vendor", "submission", "checkresult", "decision", "document",
    "emaillog", "resubmissionrequest", "auditevent", "senderhold", "referencelist", "documentreading", "archiveentry",
]


# --- The role map --------------------------------------------------------------------


def test_reviewer_sees_the_tracker_and_decides_reviews_only():
    assert REVIEWER == {f"onboarding.view_{m}" for m in TRACKER_MODELS} | {"onboarding.add_decision"}


def test_admin_adds_vendor_access_and_team_management():
    assert ADMIN - REVIEWER == {
        "onboarding.add_vendor", "onboarding.change_vendor", "onboarding.view_accesstoken",
        "accounts.view_user", "accounts.add_user", "accounts.change_user",
    }


def test_no_role_can_delete_anything():
    for perms in ROLE_PERMISSIONS.values():
        assert not [p for p in perms if ".delete_" in p]


def test_every_permission_in_the_map_exists(db):
    existing = {f"{a}.{c}" for a, c in Permission.objects.values_list("content_type__app_label", "codename")}
    for role, perms in ROLE_PERMISSIONS.items():
        assert perms <= existing, (role, perms - existing)


def test_backend_grants_exactly_the_role_map(reviewer, team_admin):
    assert reviewer.get_all_permissions() == set(REVIEWER)
    assert team_admin.get_all_permissions() == set(ADMIN)
    assert reviewer.has_perm("onboarding.view_vendor")
    assert not reviewer.has_perm("onboarding.add_vendor")
    assert team_admin.has_perm("accounts.add_user")
    assert reviewer.has_module_perms("onboarding") and not reviewer.has_module_perms("accounts")


def test_groups_and_user_permissions_are_ignored(reviewer):
    delete_vendor = Permission.objects.get(codename="delete_vendor")
    group = Group.objects.create(name="Sneaky")
    group.permissions.add(delete_vendor)
    reviewer.groups.add(group)
    reviewer.user_permissions.add(Permission.objects.get(codename="add_user"))
    reviewer = User.objects.get(pk=reviewer.pk)
    assert not reviewer.has_perm("onboarding.delete_vendor")
    assert not reviewer.has_perm("accounts.add_user")
    assert reviewer.get_all_permissions() == set(REVIEWER)


def test_inactive_member_has_no_permissions(reviewer):
    reviewer.is_active = False
    reviewer.save()
    assert reviewer.get_all_permissions() == set()
    assert not reviewer.has_perm("onboarding.view_vendor")


def test_role_change_applies_immediately(reviewer):
    reviewer.role = User.Role.ADMIN
    assert reviewer.has_perm("accounts.add_user")


def test_superuser_is_break_glass(db):
    root = User.objects.create_superuser("Root@Example.com", PASSWORD)
    assert root.role == User.Role.ADMIN and root.email == "root@example.com"
    assert root.has_perm("onboarding.delete_vendor")
    assert root.role_label == "Admin"


# --- The user model ------------------------------------------------------------------


def test_email_is_the_login_and_is_normalised(db):
    user = User.objects.create_user("  Ravi@Example.COM ", PASSWORD)
    assert user.email == "ravi@example.com"
    assert User.USERNAME_FIELD == "email"
    assert not hasattr(user, "username") or user.username is None
    assert User.objects.get_by_natural_key("RAVI@example.com") == user


def test_every_member_is_staff(db):
    user = User.objects.create_user("rev@example.com", PASSWORD, is_staff=False)
    assert user.is_staff
    user.is_staff = False
    user.save()
    assert User.objects.get(pk=user.pk).is_staff


def test_new_member_is_a_reviewer(reviewer, db):
    assert User.objects.create_user("x@example.com").role == User.Role.REVIEWER


# --- Admin lockdown ------------------------------------------------------------------


def test_groups_admin_is_gone():
    assert not admin.site.is_registered(Group)


@pytest.mark.parametrize("path", ["/admin/accounts/user/add/", "change"])
def test_member_form_shows_role_not_permissions(admin_client, reviewer, path):
    url = f"/admin/accounts/user/{reviewer.pk}/change/" if path == "change" else path
    html = admin_client.get(url).content.decode()
    assert 'name="role"' in html
    for name in ["groups", "user_permissions", "is_superuser", "is_staff", "username"]:
        assert f'name="{name}"' not in html, name


def test_vendor_status_is_read_only_in_admin(team_admin_client, vendor):
    html = team_admin_client.get(f"/admin/onboarding/vendor/{vendor.pk}/change/").content.decode()
    assert 'name="language"' in html and 'name="status"' not in html


@pytest.mark.parametrize("model", TRACKER_MODELS)
def test_only_admins_read_the_raw_data(reviewer_client, team_admin, model):
    """#98: the admin's tables are for admins; reviewers read the same records on the team pages."""
    assert reviewer_client.get(f"/admin/onboarding/{model}/").status_code == 403
    reviewer_client.force_login(team_admin)
    assert reviewer_client.get(f"/admin/onboarding/{model}/").status_code == 200


@pytest.mark.parametrize("path", [
    "/admin/onboarding/vendor/add/", "/admin/accounts/user/", "/admin/onboarding/accesstoken/",
])
def test_reviewer_is_refused_admin_pages(reviewer_client, path):
    assert reviewer_client.get(path).status_code == 403


@pytest.mark.parametrize("path", ["/admin/", "/admin/onboarding/vendor/", "/admin/onboarding/auditevent/"])
def test_the_admin_is_for_admins_only(reviewer_client, path):
    """#98: reviewers never get into the Django admin, not even its index (403, no login loop)."""
    assert reviewer_client.get(path, follow=True).status_code == 403


def test_admin_index_lists_only_what_the_role_allows(reviewer_client, team_admin):
    reviewer_client.force_login(team_admin)
    admin_html = reviewer_client.get("/admin/").content.decode()
    assert "/admin/accounts/user/" in admin_html and "/admin/auth/group/" not in admin_html


# --- Login and logout ----------------------------------------------------------------


def test_login_by_email_is_case_insensitive(client, reviewer):
    response = client.post(reverse("login"), {"username": "REV@example.com", "password": PASSWORD})
    assert response.status_code == 302
    assert response["Location"] == reverse("tracker")
    event = AuditEvent.objects.get(action="team.logged_in")
    assert event.actor_user == reviewer


def test_login_follows_next(client, reviewer):
    response = client.post(
        reverse("login"), {"username": reviewer.email, "password": PASSWORD, "next": "/review/"}
    )
    assert response["Location"] == "/review/"


def test_wrong_password_is_refused_and_audited(client, reviewer):
    response = client.post(reverse("login"), {"username": reviewer.email, "password": "nope"})
    assert response.status_code == 200
    assert "don&#x27;t match an active team member" in response.content.decode()
    event = AuditEvent.objects.get(action="team.login_failed")
    assert event.actor_type == AuditEvent.Actor.SYSTEM
    assert event.after == {"email": "rev@example.com"}
    assert "nope" not in str(event.before) + str(event.after)


def test_inactive_member_cannot_log_in(client, reviewer):
    reviewer.is_active = False
    reviewer.save()
    response = client.post(reverse("login"), {"username": reviewer.email, "password": PASSWORD})
    assert response.status_code == 200
    assert "_auth_user_id" not in client.session


def test_logout_is_post_only_and_audited(reviewer_client, reviewer):
    assert reviewer_client.get(reverse("logout")).status_code == 405
    response = reviewer_client.post(reverse("logout"))
    assert response["Location"] == reverse("login")
    assert AuditEvent.objects.filter(action="team.logged_out", actor_user=reviewer).exists()


def test_home_is_a_page_for_visitors(client, db):
    """#98: `/` is the home page, open to anyone: Log in, nothing internal."""
    response = client.get("/")
    assert response.status_code == 200
    html = response.content.decode()
    assert f'href="{reverse("login")}">Log in</a>' in html
    assert f'href="{reverse("review_queue")}"' not in html and "/admin/" not in html and "Open tracker" not in html


def test_home_for_a_member_links_their_pages_with_counts(reviewer_client, team_admin):
    html = reviewer_client.get("/").content.decode()
    assert f'href="{reverse("tracker")}">Open tracker</a>' in html
    assert "0 in pipeline" in html and "0 under review" in html
    assert 'href="/admin/"' not in html and 'href="/team/"' not in html  # admins only
    reviewer_client.force_login(team_admin)
    html = reviewer_client.get("/").content.decode()
    assert 'href="/admin/"' in html and 'href="/team/"' in html


def test_logged_in_member_skips_the_login_page(reviewer_client):
    assert reviewer_client.get(reverse("login"))["Location"] == reverse("tracker")


def test_admin_pages_redirect_anonymous_to_team_login(client, db):
    response = client.get("/admin/onboarding/vendor/", follow=True)
    assert response.redirect_chain[-1][0] == "/login/?next=%2Fadmin%2Fonboarding%2Fvendor%2F"
    assert response.context["next"] == "/admin/onboarding/vendor/"


def test_header_shows_the_email_and_role(reviewer_client):
    html = reviewer_client.get(reverse("tracker")).content.decode()
    assert ">rev@example.com</span>" in html and 'site-header__role">Reviewer<' in html


# --- Access guards for team views ----------------------------------------------------


def _ok(request):
    return HttpResponse("ok")


@pytest.mark.parametrize("guard", [team_required, admin_required])
def test_guards_send_anonymous_to_login(guard):
    request = RequestFactory().get("/team/page/")
    request.user = AnonymousUser()
    response = guard(_ok)(request)
    assert response.status_code == 302
    assert response["Location"] == "/login/?next=/team/page/"


def test_team_required_lets_any_member_in(reviewer, team_admin):
    for user in (reviewer, team_admin):
        request = RequestFactory().get("/")
        request.user = user
        assert team_required(_ok)(request).status_code == 200


def test_admin_required_refuses_reviewers(reviewer, team_admin):
    request = RequestFactory().get("/")
    request.user = reviewer
    with pytest.raises(PermissionDenied):
        admin_required(_ok)(request)
    request.user = team_admin
    assert admin_required(_ok)(request).status_code == 200


def test_guards_refuse_deactivated_members(reviewer):
    reviewer.is_active = False
    request = RequestFactory().get("/")
    request.user = reviewer
    with pytest.raises(PermissionDenied):
        team_required(_ok)(request)
