"""Issue 6.1: vendor pages in the vendor's language, the switcher, and a team UI that stays English."""

import re
from datetime import timedelta

import pytest

from onboarding import access
from onboarding.forms import InviteForm
from onboarding.models import AuditEvent, Vendor


@pytest.fixture
def hindi(db):
    return Vendor.objects.create(name="Acme Technologies", invited_email="ops@acme.example", language="hi")


def lang_of(html):
    return re.search(r'<html lang="([^"]+)"', html).group(1)


def test_invite_offers_every_language():
    choices = dict(InviteForm().fields["language"].choices)
    assert choices == {"en": "English", "hi": "Hindi", "ta": "Tamil", "de": "German"}


@pytest.mark.parametrize("purpose", [access.Purpose.FORM, access.Purpose.STATUS])
def test_vendor_pages_render_in_the_vendors_language(client, hindi, purpose):
    response = client.get(access.issue(hindi, purpose).path)
    assert response.status_code == 200 and response["Content-Language"] == "hi"
    assert lang_of(response.content.decode()) == "hi"


def test_the_browser_language_never_picks(client, vendor):
    response = client.get(access.issue(vendor, access.Purpose.STATUS).path, HTTP_ACCEPT_LANGUAGE="de")
    assert response["Content-Language"] == "en" and lang_of(response.content.decode()) == "en"


def test_an_unknown_stored_language_falls_back_to_english(client, db):
    odd = Vendor.objects.create(name="Odd", invited_email="odd@example.com", language="xx")
    response = client.get(access.issue(odd, access.Purpose.STATUS).path)
    assert response.status_code == 200 and response["Content-Language"] == "en"


def test_team_pages_stay_english(reviewer_client, hindi):
    response = reviewer_client.get(f"/tracker/{hindi.reference}/", HTTP_ACCEPT_LANGUAGE="hi")
    html = response.content.decode()
    assert response.status_code == 200 and lang_of(html) == "en"
    assert "<dt>Language</dt><dd>Hindi</dd>" in html


def test_expired_link_page_is_in_the_vendors_language(client, hindi, clock):
    path = access.issue(hindi, access.Purpose.STATUS).path
    clock.advance(timedelta(days=6))
    response = client.get(path)
    assert response.status_code == 410 and response["Content-Language"] == "hi"
    assert 'name="language"' not in response.content.decode()  # no switcher on a dead link


def test_header_shows_the_switcher_in_each_languages_own_name(client, hindi):
    link = access.issue(hindi, access.Purpose.STATUS)
    html = client.get(link.path).content.decode()
    assert f'action="/v/language/{link.raw}/"' in html
    assert '<option value="hi" lang="hi" selected>' in html
    for name in ("English", "Deutsch", "தமிழ்"):
        assert name in html
    assert "<script" not in html  # the status page stays script-free; "Change" works without JS


@pytest.mark.parametrize("purpose", list(access.Purpose))
def test_switching_saves_and_audits_from_any_live_link(client, vendor, purpose):
    link = access.issue(vendor, purpose)
    response = client.post(f"/v/language/{link.raw}/", {"language": "ta", "next": link.path})
    assert response.status_code == 302 and response["Location"] == link.path
    vendor.refresh_from_db()
    assert vendor.language == "ta"
    event = AuditEvent.objects.get(action="vendor.language_changed")
    assert event.actor_type == "vendor"
    assert event.before == {"language": "en"} and event.after == {"language": "ta"}
    assert lang_of(client.get(link.path).content.decode()) == "ta"


def test_switching_to_the_same_language_records_nothing(client, vendor):
    link = access.issue(vendor, access.Purpose.STATUS)
    client.post(f"/v/language/{link.raw}/", {"language": "en"})
    assert not AuditEvent.objects.filter(action="vendor.language_changed").exists()


def test_unknown_language_changes_nothing(client, vendor):
    link = access.issue(vendor, access.Purpose.STATUS)
    response = client.post(f"/v/language/{link.raw}/", {"language": "fr", "next": link.path})
    assert response.status_code == 302
    vendor.refresh_from_db()
    assert vendor.language == "en"
    assert not AuditEvent.objects.filter(action="vendor.language_changed").exists()


@pytest.mark.parametrize("target", ["https://evil.example/v/x/", "//evil.example/v/", "/tracker/", ""])
def test_next_must_be_a_vendor_page_on_this_site(client, vendor, target):
    link = access.issue(vendor, access.Purpose.STATUS)
    response = client.post(f"/v/language/{link.raw}/", {"language": "de", "next": target})
    assert response["Location"] == link.path  # the link's own page instead


def test_tampered_link_cannot_switch(client, vendor):
    link = access.issue(vendor, access.Purpose.STATUS)
    response = client.post(f"/v/language/{link.raw}x/", {"language": "de"})
    assert response.status_code == 404
    vendor.refresh_from_db()
    assert vendor.language == "en"


def test_spent_link_cannot_switch(client, vendor):
    link = access.issue(vendor, access.Purpose.FORM)
    access.consume(access.resolve(link.raw, access.Purpose.FORM))
    response = client.post(f"/v/language/{link.raw}/", {"language": "de"})
    assert response.status_code == 410
    vendor.refresh_from_db()
    assert vendor.language == "en"


def test_switching_needs_a_post(client, vendor):
    link = access.issue(vendor, access.Purpose.STATUS)
    assert client.get(f"/v/language/{link.raw}/").status_code == 405


def test_forms_keep_typed_values_across_a_switch(client, vendor):
    html = client.get(access.issue(vendor, access.Purpose.FORM).path).content.decode()
    assert "data-keep-on-switch" in html and "js/language.js" in html
