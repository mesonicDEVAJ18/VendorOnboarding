"""Issue 1.4: an expired or used link offers a new one, sent only to the invited address."""

import re
from datetime import timedelta

import pytest
from django.urls import reverse

from onboarding import access
from onboarding.access import Purpose
from onboarding.models import AccessToken, AuditEvent, EmailLog, Vendor

pytestmark = pytest.mark.urls("tests.vendor_link_urls")

SITE = "https://onboarding.example"


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


def path_of(link):
    return link.url.removeprefix(SITE)


def request_new_link(client, raw, **data):
    return client.post(reverse("vendor_new_link", args=[raw]), data)


def emailed_path(message):
    match = re.search(re.escape(SITE) + r"(/v/[a-z]+/[^\s\"<]+/)", message.text)
    assert match, message.text
    assert match.group(0) in message.html
    return match.group(1)


def test_expired_page_offers_a_new_link(client, vendor, clock):
    link = access.issue(vendor, Purpose.FORM)
    clock.advance(timedelta(days=6))
    html = client.get(path_of(link)).content.decode()
    assert "Email me a new link" in html
    assert f'action="{reverse("vendor_new_link", args=[link.raw])}"' in html
    assert "o•••@acme.example" in html and "ops@acme.example" not in html


def test_expired_form_link_gets_a_new_form_link(client, vendor, site, clock):
    old = access.issue(vendor, Purpose.FORM)
    clock.advance(timedelta(days=6))
    response = request_new_link(client, old.raw)
    assert response.status_code == 200
    html = response.content.decode()
    assert "Check your inbox" in html and "o•••@acme.example" in html

    [message] = site.outbox()
    assert message.to == ["ops@acme.example"]
    assert message.subject == f"{vendor.reference} · Your new onboarding link"
    assert "fill in the onboarding form for Acme Technologies" in message.text
    log = EmailLog.objects.get(kind=EmailLog.Kind.NEW_LINK)
    assert log.vendor == vendor and log.recipients == ["ops@acme.example"]

    new_path = emailed_path(message)
    assert new_path.startswith("/v/form/")
    assert client.get(new_path).status_code == 200
    assert AccessToken.objects.filter(vendor=vendor, purpose="form").count() == 2


def test_new_link_goes_only_to_the_invited_address(client, vendor, site, clock):
    old = access.issue(vendor, Purpose.STATUS)
    clock.advance(timedelta(days=6))
    request_new_link(client, old.raw, email="attacker@evil.example", to="attacker@evil.example")
    assert [m.to for m in site.outbox()] == [["ops@acme.example"]]


def test_used_form_link_gets_a_status_link(client, vendor, site):
    old = access.issue(vendor, Purpose.FORM)
    access.consume(old.token)
    html = client.get(path_of(old)).content.decode()
    assert "This link has done its job" in html and "Email me a new link" in html
    request_new_link(client, old.raw)
    path = emailed_path(site.outbox()[0])
    assert path.startswith("/v/status/")
    assert "follow the onboarding of Acme Technologies" in site.outbox()[0].text


@pytest.mark.parametrize("status", [Vendor.Status.APPROVED, Vendor.Status.REJECTED, Vendor.Status.AUTO_CLOSED])
def test_finished_onboarding_gets_a_status_link(client, vendor, site, clock, status):
    old = access.issue(vendor, Purpose.CORRECTION)
    Vendor.objects.filter(pk=vendor.pk).update(status=status)
    clock.advance(timedelta(days=6))
    request_new_link(client, old.raw)
    assert emailed_path(site.outbox()[0]).startswith("/v/status/")


def test_expired_correction_link_gets_a_correction_link(client, vendor, site, clock):
    Vendor.objects.filter(pk=vendor.pk).update(status=Vendor.Status.ACTION_NEEDED)
    old = access.issue(vendor, Purpose.CORRECTION)
    clock.advance(timedelta(days=6))
    request_new_link(client, old.raw)
    assert emailed_path(site.outbox()[0]).startswith("/v/fix/")


def test_new_link_is_throttled_to_one_per_ten_minutes(client, vendor, site, clock):
    old = access.issue(vendor, Purpose.STATUS)
    clock.advance(timedelta(days=6))
    first = request_new_link(client, old.raw)
    second = request_new_link(client, old.raw)
    assert len(site.outbox()) == 1
    assert first.content == second.content  # the same answer either way
    events = AuditEvent.objects.filter(action="access_token.requested").order_by("pk")
    assert [e.after["throttled"] for e in events] == [False, True]
    clock.advance(timedelta(minutes=11))
    request_new_link(client, old.raw)
    assert len(site.outbox()) == 2


def test_request_is_audited_as_the_vendor(client, vendor, clock):
    old = access.issue(vendor, Purpose.STATUS)
    clock.advance(timedelta(days=6))
    request_new_link(client, old.raw)
    event = AuditEvent.objects.get(action="access_token.requested")
    assert event.actor_type == AuditEvent.Actor.VENDOR and event.vendor == vendor
    assert event.target == old.token
    assert event.after == {"purpose": "status", "sent": True, "throttled": False}
    issued = AuditEvent.objects.filter(action="access_token.issued").latest("pk")
    assert issued.actor_type == AuditEvent.Actor.VENDOR


def test_failed_send_says_so(client, vendor, site, clock):
    old = access.issue(vendor, Purpose.STATUS)
    clock.advance(timedelta(days=6))
    site.fail.add("send")
    response = request_new_link(client, old.raw)
    assert response.status_code == 503
    assert "couldn't send the email" in response.content.decode()
    assert EmailLog.objects.get(kind=EmailLog.Kind.NEW_LINK).status == EmailLog.Status.FAILED
    # A failed send does not count towards the throttle.
    site.fail.clear()
    request_new_link(client, old.raw)
    assert len(site.outbox()) == 1


def test_invalid_token_cannot_request_a_link(client, vendor, site):
    link = access.issue(vendor, Purpose.STATUS)
    response = request_new_link(client, link.raw[:-2] + "xx")
    assert response.status_code == 404
    assert not site.outbox() and not AuditEvent.objects.filter(action="access_token.requested").exists()


def test_new_link_is_post_only(client, vendor):
    link = access.issue(vendor, Purpose.STATUS)
    assert client.get(reverse("vendor_new_link", args=[link.raw])).status_code == 405


def test_new_link_supersedes_the_old_one(client, vendor, site):
    old = access.issue(vendor, Purpose.FORM)
    request_new_link(client, old.raw)
    assert client.get(path_of(old)).status_code == 410
    assert client.get(emailed_path(site.outbox()[0])).status_code == 200


def test_status_links_do_not_supersede_each_other(client, vendor, site):
    old = access.issue(vendor, Purpose.STATUS)
    request_new_link(client, old.raw)
    assert client.get(path_of(old)).status_code == 200  # read-only: still works until it expires
    assert client.get(emailed_path(site.outbox()[0])).status_code == 200
