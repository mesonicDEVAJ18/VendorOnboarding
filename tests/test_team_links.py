"""Issue 7.5: admins manage vendor links on the Team page: list, expire, email a new one."""

import re
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.urls import reverse

from onboarding import access, pipeline, samples
from onboarding.models import AccessToken, AuditEvent, EmailLog, Vendor

SITE = "https://onboarding.example"

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


def test_admin_sees_every_link_with_its_state(team_admin_client, vendor, clock):
    live = access.issue(vendor, access.Purpose.STATUS)
    used = access.issue(vendor, access.Purpose.FORM)
    access.consume(used.token)
    old = access.issue(vendor, access.Purpose.STATUS)
    clock.advance(timedelta(days=6))
    fresh = access.issue(vendor, access.Purpose.STATUS)

    html = team_admin_client.get(reverse("team")).content.decode()
    assert "1 live link" in html and vendor.reference in html and vendor.invited_email in html
    assert html.count("<td>Live</td>") == 1 and "<td>Expired</td>" in html and "<td>Used " in html
    assert all(raw not in html for raw in (live.raw, used.raw, old.raw, fresh.raw))  # never the token

    only_live = team_admin_client.get(reverse("team"), {"state": "live"}).content.decode()
    assert only_live.count(reverse("team_link_expire", args=[fresh.token.pk])) == 1
    assert reverse("team_link_send", args=[live.token.pk]) not in only_live
    by_vendor = team_admin_client.get(reverse("team"), {"vendor": "VND-9999"}).content.decode()
    assert "No links match." in by_vendor


def test_expiring_a_link_stops_it_at_once(team_admin_client, team_admin, vendor, client):
    link = access.issue(vendor, access.Purpose.STATUS)
    assert client.get(f"/v/status/{link.raw}/").status_code == 200
    response = team_admin_client.post(reverse("team_link_expire", args=[link.token.pk]), follow=True)
    assert "Status link for VND-" in response.content.decode() and "no longer opens" in response.content.decode()
    assert client.get(f"/v/status/{link.raw}/").status_code == 410
    event = AuditEvent.objects.get(action="access_token.revoked")
    assert event.actor_user == team_admin and event.after["purpose"] == "status"

    again = team_admin_client.post(reverse("team_link_expire", args=[link.token.pk]), follow=True)
    assert "already used or expired" in again.content.decode()
    assert AuditEvent.objects.filter(action="access_token.revoked").count() == 1


def test_a_new_link_goes_only_to_the_invited_address(team_admin_client, team_admin, vendor, site, clock):
    old = access.issue(vendor, access.Purpose.FORM)
    response = team_admin_client.post(reverse("team_link_send", args=[old.token.pk]),
                                      {"next": "https://evil.example/"}, follow=True)
    assert response.redirect_chain[-1][0] == reverse("team")  # an off-site "next" is ignored
    assert f"New form link emailed to {vendor.invited_email}" in response.content.decode()

    [mail] = site.outbox()
    assert mail.to == [vendor.invited_email]
    raw = re.search(re.escape(SITE) + r"/v/form/([^\s\"<]+)/", mail.text).group(1)
    assert access.find(raw, access.Purpose.FORM).expires_at > clock.now()
    assert access.find(old.raw, access.Purpose.FORM).expires_at <= clock.now()  # superseded
    issued = AuditEvent.objects.filter(action="access_token.issued").latest("pk")
    assert issued.actor_user == team_admin
    event = AuditEvent.objects.get(action="access_token.resent")
    assert event.actor_user == team_admin and event.after == {
        "purpose": "form", "sent": True, "email_log": EmailLog.objects.get(kind=EmailLog.Kind.NEW_LINK).pk}

    # No throttle for the team: a second one goes out at once.
    team_admin_client.post(reverse("team_link_send", args=[old.token.pk]))
    assert len(site.outbox()) == 2


def test_a_new_link_follows_the_vendors_state(team_admin_client, vendor, site):
    form = access.issue(vendor, access.Purpose.FORM)
    pipeline.submit_form(vendor, {**samples.india_company(), "contact_email": vendor.invited_email}, token=form.token)
    team_admin_client.post(reverse("team_link_send", args=[form.token.pk]))
    [mail] = site.outbox()
    assert "/v/status/" in mail.text and "/v/form/" not in mail.text  # the form is in: a status link


def test_a_failed_send_is_reported(team_admin_client, vendor, site):
    link = access.issue(vendor, access.Purpose.STATUS)
    site.fail.add("send")
    response = team_admin_client.post(reverse("team_link_send", args=[link.token.pk]), follow=True)
    assert f"Couldn&#x27;t email {vendor.invited_email}" in response.content.decode()
    assert AuditEvent.objects.get(action="access_token.resent").after["sent"] is False


def test_reviewers_cannot_touch_vendor_links(reviewer_client, vendor, site):
    link = access.issue(vendor, access.Purpose.STATUS)
    assert reviewer_client.post(reverse("team_link_expire", args=[link.token.pk])).status_code == 403
    assert reviewer_client.post(reverse("team_link_send", args=[link.token.pk])).status_code == 403
    assert AccessToken.objects.get(pk=link.token.pk).expires_at == link.token.expires_at
    assert not site.outbox()


def test_anonymous_is_sent_to_login(client, vendor):
    link = access.issue(vendor, access.Purpose.STATUS)
    response = client.post(reverse("team_link_expire", args=[link.token.pk]))
    assert response.status_code == 302 and response["Location"].startswith(reverse("login"))


def test_only_admins_see_team_in_the_nav():
    User = get_user_model()
    request = RequestFactory().get("/team/")
    admin = render_to_string("team/base.html", {"user": User(email="asha@example.com", role="admin")}, request=request)
    reviewer = render_to_string("team/base.html", {"user": User(email="ravi@example.com", role="reviewer")},
                                request=request)
    assert '<a class="site-header__link" href="/team/" aria-current="page">Team</a>' in admin
    assert 'href="/team/"' not in reviewer


def test_vendor_status_is_untouched_by_link_actions(team_admin_client, vendor):
    link = access.issue(vendor, access.Purpose.STATUS)
    team_admin_client.post(reverse("team_link_expire", args=[link.token.pk]))
    team_admin_client.post(reverse("team_link_send", args=[link.token.pk]))
    vendor.refresh_from_db()
    assert vendor.status == Vendor.Status.INVITED
