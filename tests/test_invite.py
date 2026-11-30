"""Issue 2.2: an admin invites a vendor; the invite emails a form link and a status link."""

import re

import pytest
from django.urls import reverse

from onboarding import access, invites
from onboarding.models import AccessToken, AuditEvent, EmailLog, Vendor

SITE = "https://onboarding.example"


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


def post_invite(client, **data):
    data = {"name": "Acme Technologies", "email": "Ops@Acme.example", "language": "en", **data}
    return client.post(reverse("invite_vendor"), data)


def links_in(message):
    return re.findall(re.escape(SITE) + r"(/v/[a-z]+/[^\s\"<]+/)", message.text)


def test_admin_invites_a_vendor(team_admin_client, team_admin, site):
    response = post_invite(team_admin_client)
    assert response.status_code == 302 and response["Location"] == reverse("invite_vendor")

    vendor = Vendor.objects.get()
    assert vendor.reference == f"VND-{vendor.pk:04d}"
    assert vendor.invited_email == "ops@acme.example"
    assert vendor.status == Vendor.Status.INVITED and vendor.invited_by == team_admin

    [message] = site.outbox()
    assert message.to == ["ops@acme.example"]
    assert message.subject == f"{vendor.reference} · Start your vendor onboarding"
    assert "PAN, GST and BANK" in message.text and "TRC" in message.text

    paths = links_in(message)
    [form_path] = [p for p in paths if p.startswith("/v/form/")]
    [status_path] = [p for p in paths if p.startswith("/v/status/")]
    assert access.resolve(form_path.split("/")[3], access.Purpose.FORM).vendor == vendor
    assert access.resolve(status_path.split("/")[3], access.Purpose.STATUS).vendor == vendor
    assert form_path in message.html and status_path in message.html

    log = EmailLog.objects.get(kind=EmailLog.Kind.INVITE)
    assert log.vendor == vendor and log.status == EmailLog.Status.SENT
    event = AuditEvent.objects.get(action="vendor.invited")
    assert event.actor_user == team_admin and event.vendor == vendor
    assert event.after["invited_email"] == "ops@acme.example"

    page = team_admin_client.get(reverse("invite_vendor")).content.decode()
    assert f"Invite emailed to ops@acme.example as {vendor.reference}" in page


def test_tokens_are_not_stored_raw(team_admin_client, site):
    post_invite(team_admin_client)
    [message] = site.outbox()
    for path in links_in(message):
        raw = path.split("/")[3]
        assert not AccessToken.objects.filter(token_hash=raw).exists()
        assert raw not in str(list(AuditEvent.objects.values_list("before", "after")))


def test_reviewer_cannot_invite(reviewer_client, site):
    assert reviewer_client.get(reverse("invite_vendor")).status_code == 403
    assert post_invite(reviewer_client).status_code == 403
    assert not Vendor.objects.exists() and not site.outbox()


def test_anonymous_is_sent_to_login(client, db):
    response = client.get(reverse("invite_vendor"))
    assert response.status_code == 302 and response["Location"].startswith(reverse("login"))


def test_same_address_cannot_be_invited_twice_while_in_progress(team_admin_client, site):
    post_invite(team_admin_client)
    response = post_invite(team_admin_client, name="Acme again", email="OPS@acme.example")
    assert response.status_code == 200
    assert "is already onboarding as VND-" in response.content.decode()
    assert Vendor.objects.count() == 1 and len(site.outbox()) == 1


def test_finished_vendor_can_be_invited_again(team_admin_client, vendor, site):
    Vendor.objects.filter(pk=vendor.pk).update(status=Vendor.Status.REJECTED)
    post_invite(team_admin_client, email=vendor.invited_email)
    assert Vendor.objects.count() == 2


def test_blank_name_and_bad_email_are_refused(team_admin_client, site):
    response = post_invite(team_admin_client, name="   ", email="not-an-email")
    assert response.status_code == 200
    assert not Vendor.objects.exists() and not site.outbox()


def test_failed_send_keeps_the_vendor_and_says_so(team_admin_client, site):
    site.fail.add("send")
    response = post_invite(team_admin_client, follow=False)
    vendor = Vendor.objects.get()
    assert EmailLog.objects.get(kind=EmailLog.Kind.INVITE).status == EmailLog.Status.FAILED
    page = team_admin_client.get(response["Location"]).content.decode()
    assert f"{vendor.reference} is saved, but the email" in page


def test_resend_replaces_the_links(team_admin_client, team_admin, site):
    post_invite(team_admin_client)
    vendor = Vendor.objects.get()
    [first] = site.outbox()
    [old_form] = [p.split("/")[3] for p in links_in(first) if p.startswith("/v/form/")]

    response = team_admin_client.post(reverse("resend_invite", args=[vendor.reference]), {"next": "https://evil.example/"})
    assert response.status_code == 302 and response["Location"] == reverse("invite_vendor")
    assert len(site.outbox()) == 2
    with pytest.raises(access.LinkExpired):
        access.resolve(old_form, access.Purpose.FORM)
    assert AuditEvent.objects.filter(action="vendor.invite_resent", actor_user=team_admin).exists()


def test_resend_refused_after_the_form_is_in(team_admin, vendor, site):
    Vendor.objects.filter(pk=vendor.pk).update(status=Vendor.Status.SUBMITTED)
    vendor.refresh_from_db()
    with pytest.raises(invites.InviteError):
        invites.resend_invite(vendor, actor=team_admin)
    assert not site.outbox()


def test_header_invite_pill_links_to_the_page(team_admin_client):
    html = team_admin_client.get(reverse("invite_vendor")).content.decode()
    assert f'href="{reverse("invite_vendor")}">Invite vendor' in html


def test_admin_add_form_is_gone(team_admin_client, db):
    assert team_admin_client.get("/admin/onboarding/vendor/add/").status_code == 403


def test_admin_resend_action(team_admin_client, vendor, site):
    response = team_admin_client.post("/admin/onboarding/vendor/", {
        "action": "resend_invites", "_selected_action": [vendor.pk],
    })
    assert response.status_code == 302
    [message] = site.outbox()
    assert message.to == [vendor.invited_email]
