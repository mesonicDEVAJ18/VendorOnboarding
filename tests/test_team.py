"""Issue 1.2: admins manage team members; set-password and forgot-password emails.

Issue 7.5: members are managed on the team UI's Team page (/team/); the Django admin stays the raw data view.
"""

import re
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from onboarding.models import AuditEvent, EmailLog

from .conftest import PASSWORD

User = get_user_model()

SITE = "https://onboarding.example"
NEW_PASSWORD = "Ledger-river-42"


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


def link_in(message) -> str:
    """The set-password path from an email (text and HTML must carry the same link)."""
    match = re.search(re.escape(SITE) + r"(/password/set/[^\s\"<]+)", message.text)
    assert match, message.text
    assert match.group(0) in message.html
    return match.group(1)


def add_member(client, captured, **data):
    payload = {"email": "new@example.com", "first_name": "Neha", "last_name": "Rao", "role": "reviewer", **data}
    with captured(execute=True):
        return client.post(reverse("team"), payload)


def change_member(client, member, **data):
    payload = {"first_name": member.first_name, "last_name": member.last_name, "role": member.role,
               "is_active": "on" if member.is_active else "", **data}
    if payload["is_active"] in (False, ""):
        payload.pop("is_active")
    return client.post(reverse("team_member", args=[member.pk]), payload)


# --- Adding a member -----------------------------------------------------------------


def test_admin_adds_member_who_gets_a_set_password_email(
    team_admin_client, team_admin, site, django_capture_on_commit_callbacks
):
    response = add_member(team_admin_client, django_capture_on_commit_callbacks, email="New@Example.com")
    assert response.status_code == 302

    member = User.objects.get(email="new@example.com")
    assert member.role == User.Role.REVIEWER and member.is_active and member.is_staff
    assert not member.has_usable_password()

    [message] = site.outbox(to="new@example.com")
    assert message.subject == "Set your Vendor Onboarding password"
    assert "Asha added you to Vendor Onboarding as reviewer" in message.text
    assert EmailLog.objects.get(kind=EmailLog.Kind.ACCOUNT).recipients == ["new@example.com"]

    created = AuditEvent.objects.get(action="team.member_added")
    assert created.actor_user == team_admin and created.after["email"] == "new@example.com"
    assert "password" not in created.after
    sent = AuditEvent.objects.get(action="team.password_link_sent")
    assert sent.after["reason"] == "invite" and sent.after["email_status"] == "sent"


def test_set_password_link_works_once(client, team_admin_client, site, django_capture_on_commit_callbacks):
    add_member(team_admin_client, django_capture_on_commit_callbacks)
    path = link_in(site.outbox(to="new@example.com")[0])
    client.logout()

    form_url = client.get(path)["Location"]  # Django swaps the token into the session
    page = client.get(form_url)
    assert page.status_code == 200 and "Set your password" in page.content.decode()
    response = client.post(form_url, {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
    assert response["Location"] == reverse("login")

    member = User.objects.get(email="new@example.com")
    assert member.check_password(NEW_PASSWORD)
    assert AuditEvent.objects.filter(action="team.password_set", actor_user=member).exists()
    assert client.login(email="new@example.com", password=NEW_PASSWORD)

    client.logout()
    again = client.get(path, follow=True)
    assert "This link no longer works" in again.content.decode()


def test_set_password_refuses_a_weak_password(client, reviewer):
    from accounts.passwords import password_link_url

    path = password_link_url(reviewer).removeprefix(SITE)
    form_url = client.get(path)["Location"]
    response = client.post(form_url, {"new_password1": "12345678", "new_password2": "12345678"})
    assert response.status_code == 200
    assert User.objects.get(pk=reviewer.pk).check_password(PASSWORD)


def test_deactivated_member_cannot_use_a_link(client, reviewer):
    from accounts.passwords import password_link_url

    path = password_link_url(reviewer).removeprefix(SITE)
    reviewer.is_active = False
    reviewer.save()
    assert "This link no longer works" in client.get(path, follow=True).content.decode()


def test_duplicate_email_is_refused_whatever_its_case(
    team_admin_client, reviewer, site, django_capture_on_commit_callbacks
):
    response = add_member(team_admin_client, django_capture_on_commit_callbacks, email="REV@example.com")
    assert response.status_code == 200
    assert "already uses this email" in response.content.decode()
    assert not site.outbox()


def test_reviewer_cannot_add_or_change_members(reviewer_client, team_admin):
    assert reviewer_client.get(reverse("team")).status_code == 403
    assert reviewer_client.post(reverse("team"), {"email": "x@example.com", "role": "admin"}).status_code == 403
    assert reviewer_client.get(reverse("team_member", args=[team_admin.pk])).status_code == 403
    assert reviewer_client.post(reverse("team_member_link", args=[team_admin.pk])).status_code == 403
    assert reviewer_client.get("/admin/accounts/user/add/").status_code == 403
    assert reviewer_client.get(f"/admin/accounts/user/{team_admin.pk}/change/").status_code == 403


# --- Guards --------------------------------------------------------------------------


def test_admin_changes_another_members_role(team_admin_client, reviewer):
    response = change_member(team_admin_client, reviewer, role="admin")
    assert response.status_code == 302
    assert User.objects.get(pk=reviewer.pk).role == "admin"
    event = AuditEvent.objects.get(action="team.member_changed")
    assert (event.before, event.after) == ({"role": "reviewer"}, {"role": "admin"})


def test_admin_deactivates_a_member(team_admin_client, reviewer):
    response = change_member(team_admin_client, reviewer, is_active="")
    assert response.status_code == 302
    assert not User.objects.get(pk=reviewer.pk).is_active


def test_cannot_change_own_role(team_admin_client, team_admin, reviewer):
    response = change_member(team_admin_client, team_admin, role="reviewer")
    assert "can&#x27;t change your own role" in response.content.decode()
    assert User.objects.get(pk=team_admin.pk).role == "admin"


def test_cannot_deactivate_self(team_admin_client, team_admin):
    response = change_member(team_admin_client, team_admin, is_active="")
    assert "can&#x27;t deactivate yourself" in response.content.decode()
    assert User.objects.get(pk=team_admin.pk).is_active


def test_team_always_keeps_an_active_admin(client, team_admin):
    root = User.objects.create_superuser("root@example.com", PASSWORD)
    root.role = User.Role.REVIEWER  # break-glass account with a reviewer label: not counted as an admin
    root.save()
    client.force_login(root)
    response = change_member(client, team_admin, role="reviewer")
    assert response.status_code == 200
    assert "needs at least one active admin" in response.content.decode()
    response = change_member(client, team_admin, is_active="")
    assert "needs at least one active admin" in response.content.decode()
    assert User.objects.get(pk=team_admin.pk).role == "admin"


def test_members_are_never_deleted(team_admin_client, reviewer):
    assert "Delete" not in team_admin_client.get(reverse("team")).content.decode()
    assert team_admin_client.get(f"/admin/accounts/user/{reviewer.pk}/delete/").status_code == 403
    html = team_admin_client.get("/admin/accounts/user/").content.decode()
    assert "delete_selected" not in html


def test_admin_cannot_edit_a_superuser(team_admin_client, site):
    root = User.objects.create_superuser("root@example.com", PASSWORD)
    response = team_admin_client.post(reverse("team_member", args=[root.pk]), {"role": "reviewer"})
    assert response.status_code == 403
    assert team_admin_client.post(reverse("team_member_link", args=[root.pk])).status_code == 403
    assert team_admin_client.post(f"/admin/accounts/user/{root.pk}/change/", {"role": "reviewer"}).status_code == 403
    assert User.objects.get(pk=root.pk).role == "admin" and not site.outbox()


# --- Set-password links from the Team page -------------------------------------------


def test_team_page_emails_a_set_password_link(team_admin_client, team_admin, reviewer, site):
    response = team_admin_client.post(reverse("team_member_link", args=[reviewer.pk]), follow=True)
    assert "Set-password link emailed to rev@example.com" in response.content.decode()
    [message] = site.outbox()
    assert message.to == ["rev@example.com"] and message.subject == "Reset your Vendor Onboarding password"
    event = AuditEvent.objects.get(action="team.password_link_sent")
    assert event.actor_user == team_admin and event.after["reason"] == "reset"


def test_team_page_sends_no_link_to_a_member_who_is_off(team_admin_client, site):
    gone = User.objects.create_user("gone@example.com", PASSWORD, is_active=False)
    response = team_admin_client.post(reverse("team_member_link", args=[gone.pk]), follow=True)
    assert "gone@example.com is switched off" in response.content.decode()
    assert not site.outbox()


def test_team_page_reports_a_gmail_failure(team_admin_client, reviewer, site):
    site.fail.add("send")
    response = team_admin_client.post(reverse("team_member_link", args=[reviewer.pk]), follow=True)
    assert "Couldn&#x27;t email rev@example.com" in response.content.decode()


def test_saving_an_unchanged_member_records_nothing(team_admin_client, reviewer):
    assert change_member(team_admin_client, reviewer).status_code == 302
    assert not AuditEvent.objects.filter(action="team.member_changed").exists()


def test_the_team_page_lists_every_member(team_admin_client, team_admin, reviewer):
    User.objects.create_user("gone@example.com", PASSWORD, is_active=False)
    html = team_admin_client.get(reverse("team")).content.decode()
    assert "2 active members" in html
    assert "rev@example.com" in html and "gone@example.com" in html and 'class="is-inactive"' in html


# --- The Django admin (raw data view) still works ---------------------------------------


def test_admin_site_adds_a_member_with_the_same_guards(team_admin_client, site, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        response = team_admin_client.post("/admin/accounts/user/add/", {
            "email": "Raw@Example.com", "first_name": "Raw", "last_name": "View", "role": "reviewer"})
    assert response.status_code == 302
    assert User.objects.filter(email="raw@example.com").exists()
    assert AuditEvent.objects.filter(action="admin.user.created").exists()
    assert site.outbox(to="raw@example.com")
    duplicate = team_admin_client.post("/admin/accounts/user/add/", {"email": "RAW@example.com", "role": "reviewer"})
    assert "already uses this email" in duplicate.content.decode()


# --- Resend action (Django admin) -----------------------------------------------------


def test_resend_action_emails_active_members_only(team_admin_client, reviewer, site):
    inactive = User.objects.create_user("gone@example.com", PASSWORD, is_active=False)
    response = team_admin_client.post("/admin/accounts/user/", {
        "action": "send_password_links", "_selected_action": [reviewer.pk, inactive.pk],
    }, follow=True)
    html = response.content.decode()
    assert "Link emailed to rev@example.com" in html and "Skipped gone@example.com" in html
    [message] = site.outbox()
    assert message.to == ["rev@example.com"]
    assert message.subject == "Reset your Vendor Onboarding password"


def test_resend_action_reports_a_gmail_failure(team_admin_client, reviewer, site):
    site.fail.add("send")
    response = team_admin_client.post("/admin/accounts/user/", {
        "action": "send_password_links", "_selected_action": [reviewer.pk],
    }, follow=True)
    assert "Couldn&#x27;t email rev@example.com" in response.content.decode()
    assert EmailLog.objects.get(kind=EmailLog.Kind.PASSWORD_RESET).status == EmailLog.Status.FAILED


# --- Forgot password -----------------------------------------------------------------


def forgot(client, email):
    return client.post(reverse("password_forgot"), {"email": email})


def test_login_page_links_to_forgot_password(client, db):
    assert reverse("password_forgot") in client.get(reverse("login")).content.decode()


def test_forgot_password_emails_a_member(client, reviewer, site):
    response = forgot(client, "Rev@Example.com")
    assert response["Location"] == f"{reverse('password_forgot')}?sent=1"
    [message] = site.outbox(to="rev@example.com")
    assert "asked to reset the password for rev@example.com" in message.text
    event = AuditEvent.objects.get(action="team.password_reset_requested")
    assert event.after == {"email": "rev@example.com", "sent": True}

    form_url = client.get(link_in(message))["Location"]
    client.post(form_url, {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
    assert User.objects.get(pk=reviewer.pk).check_password(NEW_PASSWORD)


@pytest.mark.parametrize("email", ["nobody@example.com", "gone@example.com"])
def test_forgot_password_gives_the_same_answer_for_strangers(client, reviewer, site, email):
    User.objects.create_user("gone@example.com", PASSWORD, is_active=False)
    known = forgot(client, "rev@example.com")
    unknown = forgot(client, email)
    assert unknown["Location"] == known["Location"]
    assert site.outbox(to=email) == []
    page = client.get(unknown["Location"]).content.decode()
    assert "If that address belongs to an active team member" in page


def test_forgot_password_is_throttled(client, reviewer, site, clock):
    forgot(client, "rev@example.com")
    forgot(client, "rev@example.com")
    assert len(site.outbox(to="rev@example.com")) == 1
    assert AuditEvent.objects.filter(action="team.password_reset_requested", after__sent=False).count() == 1
    clock.advance(timedelta(minutes=11))
    forgot(client, "rev@example.com")
    assert len(site.outbox(to="rev@example.com")) == 2


def test_forgot_password_right_after_an_invite_is_sent(
    team_admin_client, client, site, django_capture_on_commit_callbacks
):
    add_member(team_admin_client, django_capture_on_commit_callbacks)
    forgot(client, "new@example.com")
    invite, reset = site.outbox(to="new@example.com")
    assert reset.subject == "Reset your Vendor Onboarding password"
    event = AuditEvent.objects.get(action="team.password_reset_requested")
    assert event.after == {"email": "new@example.com", "sent": True}
