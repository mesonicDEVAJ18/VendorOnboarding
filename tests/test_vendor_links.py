"""Issue 1.3: signed, expiring, hashed vendor links scoped to one vendor and purpose."""

from datetime import timedelta

import pytest
from django.urls import reverse

from onboarding import access
from onboarding.access import LinkExpired, LinkInvalid, LinkUsed, Purpose
from onboarding.models import AccessToken, AuditEvent, Vendor

pytestmark = pytest.mark.urls("tests.vendor_link_urls")

SITE = "https://onboarding.example"


@pytest.fixture(autouse=True)
def site(settings):
    settings.SITE_URL = SITE


@pytest.fixture
def other_vendor(db):
    return Vendor.objects.create(name="Other Traders", invited_email="ap@other.example")


def path_of(link):
    return link.url.removeprefix(SITE)


# --- Issuing -------------------------------------------------------------------------


def test_issue_stores_only_a_hash(vendor, clock):
    link = access.issue(vendor, Purpose.FORM)
    token = AccessToken.objects.get()
    assert link.token == token
    assert link.url == f"{SITE}/v/form/{link.raw}/"
    assert token.token_hash != link.raw and len(token.token_hash) == 64
    assert link.raw not in token.token_hash
    assert token.expires_at == clock.now() + timedelta(days=5)
    assert token.vendor == vendor and token.purpose == Purpose.FORM and token.used_at is None


def test_each_link_is_unique(vendor):
    first, second = access.issue(vendor, Purpose.STATUS), access.issue(vendor, Purpose.STATUS)
    assert first.raw != second.raw


def test_issue_is_audited_without_the_token(vendor, team_admin):
    link = access.issue(vendor, Purpose.FORM, actor=team_admin)
    event = AuditEvent.objects.get(action="access_token.issued")
    assert event.actor_user == team_admin and event.vendor == vendor
    assert event.after["purpose"] == "form"
    text = str(event.before) + str(event.after)
    assert link.raw not in text and link.token.token_hash not in text and "token_hash" not in text


def test_new_link_supersedes_the_old_one(vendor, clock):
    old = access.issue(vendor, Purpose.FORM)
    status = access.issue(vendor, Purpose.STATUS)
    new = access.issue(vendor, Purpose.FORM)
    with pytest.raises(LinkExpired):
        access.resolve(old.raw, Purpose.FORM)
    assert access.resolve(new.raw, Purpose.FORM) == new.token
    assert access.resolve(status.raw, Purpose.STATUS) == status.token  # other purposes untouched
    assert AuditEvent.objects.filter(action="access_token.superseded").count() == 1


def test_superseding_is_per_vendor(vendor, other_vendor):
    mine = access.issue(vendor, Purpose.FORM)
    access.issue(other_vendor, Purpose.FORM)
    assert access.resolve(mine.raw, Purpose.FORM) == mine.token


# --- Resolving -----------------------------------------------------------------------


def test_resolve_finds_the_token(vendor):
    link = access.issue(vendor, Purpose.STATUS)
    assert access.resolve(link.raw, Purpose.STATUS).vendor == vendor


@pytest.mark.parametrize("tamper", [
    lambda raw: raw[:-1] + ("A" if raw[-1] != "A" else "B"),  # signature
    lambda raw: ("A" if raw[0] != "A" else "B") + raw[1:],  # random part
    lambda raw: raw.split(".")[0],  # signature removed
    lambda raw: "",
    lambda raw: "not-a-token",
])
def test_tampered_link_is_invalid(vendor, tamper):
    link = access.issue(vendor, Purpose.FORM)
    with pytest.raises(LinkInvalid):
        access.resolve(tamper(link.raw), Purpose.FORM)


def test_link_works_only_for_its_purpose(vendor):
    link = access.issue(vendor, Purpose.FORM)
    for purpose in (Purpose.STATUS, Purpose.CORRECTION):
        with pytest.raises(LinkInvalid):
            access.resolve(link.raw, purpose)


def test_signed_but_unknown_token_is_invalid(vendor):
    link = access.issue(vendor, Purpose.STATUS)
    AccessToken.objects.all().delete()
    with pytest.raises(LinkInvalid):
        access.resolve(link.raw, Purpose.STATUS)


def test_link_expires_after_five_days(vendor, clock):
    link = access.issue(vendor, Purpose.STATUS)
    clock.advance(timedelta(days=5) - timedelta(seconds=1))
    assert access.resolve(link.raw, Purpose.STATUS)
    clock.advance(timedelta(seconds=1))
    with pytest.raises(LinkExpired) as exc:
        access.resolve(link.raw, Purpose.STATUS)
    assert exc.value.token == link.token


def test_ttl_comes_from_settings(vendor, clock, settings):
    settings.VENDOR_LINK_TTL = timedelta(hours=1)
    link = access.issue(vendor, Purpose.STATUS)
    clock.advance(timedelta(hours=1))
    with pytest.raises(LinkExpired):
        access.resolve(link.raw, Purpose.STATUS)


def test_find_ignores_expiry_and_use(vendor, clock):
    link = access.issue(vendor, Purpose.FORM)
    access.consume(link.token)
    clock.advance(timedelta(days=30))
    assert access.find(link.raw) == link.token
    assert access.find(link.raw, Purpose.STATUS) is None
    assert access.find("junk") is None


# --- Single use ----------------------------------------------------------------------


@pytest.mark.parametrize("purpose", [Purpose.FORM, Purpose.CORRECTION])
def test_form_and_correction_links_are_single_use(vendor, purpose):
    link = access.issue(vendor, purpose)
    access.resolve(link.raw, purpose)
    access.resolve(link.raw, purpose)  # opening does not spend it; submitting does
    access.consume(link.token)
    assert AccessToken.objects.get().used_at is not None
    with pytest.raises(LinkUsed):
        access.resolve(link.raw, purpose)
    with pytest.raises(LinkUsed):
        access.consume(link.token)
    event = AuditEvent.objects.get(action="access_token.used")
    assert event.actor_type == AuditEvent.Actor.VENDOR and event.vendor == vendor
    assert event.before == {"used_at": None} and event.after["used_at"]


def test_status_link_is_reusable(vendor):
    link = access.issue(vendor, Purpose.STATUS)
    for _ in range(3):
        access.resolve(link.raw, Purpose.STATUS)
        access.consume(link.token)
    assert AccessToken.objects.get().used_at is None
    assert not AuditEvent.objects.filter(action="access_token.used").exists()


def test_expired_link_cannot_be_consumed(vendor, clock):
    link = access.issue(vendor, Purpose.FORM)
    clock.advance(timedelta(days=6))
    with pytest.raises(LinkExpired):
        access.consume(link.token)


def test_used_link_is_not_superseded_again(vendor):
    first = access.issue(vendor, Purpose.FORM)
    access.consume(first.token)
    access.issue(vendor, Purpose.FORM)
    assert not AuditEvent.objects.filter(action="access_token.superseded").exists()


# --- The view decorator --------------------------------------------------------------


def test_view_sees_only_the_links_vendor(client, vendor, other_vendor):
    access.issue(other_vendor, Purpose.CORRECTION)
    link = access.issue(vendor, Purpose.CORRECTION)
    response = client.get(f"/v/test/correction/{link.raw}/")
    assert response.status_code == 200
    assert response.content.decode() == f"correction:{vendor.reference}:{link.token.pk}"
    assert response["Referrer-Policy"] == "no-referrer"
    assert "no-cache" in response["Cache-Control"] and "no-store" in response["Cache-Control"]


def test_form_link_on_status_page_is_invalid(client, vendor):
    link = access.issue(vendor, Purpose.FORM)
    response = client.get(f"/v/status/{link.raw}/")
    assert response.status_code == 404
    assert "open this link" in response.content.decode()
    assert vendor.reference not in response.content.decode()


def test_tampered_link_page_reveals_nothing(client, vendor):
    link = access.issue(vendor, Purpose.STATUS)
    response = client.get(f"/v/status/{link.raw[:-2]}xx/")
    html = response.content.decode()
    assert response.status_code == 404
    assert vendor.reference not in html and "acme" not in html.lower()
    assert response["Referrer-Policy"] == "no-referrer"


def test_expired_link_shows_the_expired_page(client, vendor, clock):
    link = access.issue(vendor, Purpose.STATUS)
    clock.advance(timedelta(days=6))
    response = client.get(path_of(link))
    html = response.content.decode()
    assert response.status_code == 410
    assert "This link has expired" in html and "Links work for 5 days" in html
    assert vendor.reference in html
    assert "ops@acme.example" not in html


def test_used_form_link_shows_the_used_page(client, vendor):
    link = access.issue(vendor, Purpose.FORM)
    assert client.get(path_of(link)).status_code == 200
    access.consume(link.token)
    response = client.get(path_of(link))
    assert response.status_code == 410
    assert "This link has done its job" in response.content.decode()


def test_vendor_pages_have_no_team_links(client, vendor, clock):
    link = access.issue(vendor, Purpose.STATUS)
    clock.advance(timedelta(days=6))
    html = client.get(path_of(link)).content.decode()
    for text in ["Review queue", "/admin/", "Log out", "Invite vendor"]:
        assert text not in html, text


# --- Helpers and admin ---------------------------------------------------------------


@pytest.mark.parametrize(("email", "masked"), [
    ("ravi@acme.example", "r•••@acme.example"),
    ("a@b.example", "a•••@b.example"),
    ("broken", "•••"),
])
def test_mask_email(email, masked):
    assert access.mask_email(email) == masked


def test_admin_never_shows_the_hash(admin_client, vendor):
    link = access.issue(vendor, Purpose.FORM)
    html = admin_client.get(reverse("admin:onboarding_accesstoken_change", args=[link.token.pk])).content.decode()
    assert link.token.token_hash not in html
    assert admin_client.get(reverse("admin:onboarding_accesstoken_add")).status_code == 403
