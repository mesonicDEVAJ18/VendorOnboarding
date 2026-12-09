"""Issue 0.6: base UI theme, templates, email layout, admin restyle and style guide."""

import re
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.urls import reverse

from onboarding.emails import render_email
from onboarding.models import Decision, Vendor
from onboarding.templatetags.ui import VARIANTS, pill_label, pill_variant

STYLESHEETS = ["css/tokens.css", "css/theme.css", "css/chrome.css", "css/admin.css"]
FONTS = ["fonts/Geist-Variable.woff2", "fonts/GeistMono-Variable.woff2"]


def _css(path: str) -> str:
    """Stylesheet text without comments and @font-face blocks (their weight ranges aren't usage)."""
    text = Path(finders.find(path)).read_text(encoding="utf-8")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"@font-face\s*\{[^}]*\}", "", text)


# --- Static files -------------------------------------------------------------------


@pytest.mark.parametrize("path", STYLESHEETS + FONTS + ["fonts/OFL.txt", "img/mark.svg"])
def test_static_file_is_found(path):
    assert finders.find(path), f"{path} missing from static/"


@pytest.mark.parametrize("path", STYLESHEETS)
def test_no_box_shadow(path):
    values = re.findall(r"box-shadow\s*:\s*([^;}]+)", _css(path))
    assert all(v.strip() == "none" for v in values), values


@pytest.mark.parametrize("path", STYLESHEETS)
def test_no_font_weight_above_500(path):
    css = _css(path)
    weights = re.findall(r"font-weight\s*:\s*([^;}]+)", css)
    weights += re.findall(r"(?<![-\w])font\s*:\s*(\d{3})\b", css)
    for w in weights:
        w = w.strip()
        assert w not in {"bold", "bolder"}, w
        if w.isdigit():
            assert int(w) <= 500, w


def test_tokens_has_drop_in_tokens_verbatim():
    css = Path(finders.find("css/tokens.css")).read_text(encoding="utf-8")
    for token in [
        '--font-sans:"Geist",system-ui,sans-serif', '--font-mono:"Geist Mono",ui-monospace,monospace',
        "--ink:#171717", "--graphite:#2d2d2d", "--muted:#b8b8b8", "--mid:#858585", "--n50:#f5f5f5",
        "--cream:#f3f2ef", "--line:rgba(0,0,0,.10)", "--accent-blue:#005eff", "--signal-red:#ef4a4a",
        "--red-ink:#a32d2d", "--pink:#ff98d9", "--olive:#5c6a4a", "--radius-pill:999px",
        "--radius-card:16px", "--radius:10px", "--track-display:-0.035em", "--track-mono:0.06em",
    ]:
        assert token in css, token


@pytest.mark.parametrize("path", ["css/theme.css", "css/chrome.css", "css/admin.css"])
def test_honours_reduced_motion(path):
    assert "prefers-reduced-motion: reduce" in _css(path)


def test_tokens_has_no_element_rules():
    """tokens.css loads in the admin too, so it may only hold @font-face and :root."""
    css = re.sub(r":root\s*\{[^}]*\}", "", _css("css/tokens.css"))
    assert css.strip() == ""


# --- Status pills -------------------------------------------------------------------


@pytest.mark.parametrize("status, variant", [
    ("approved", "approved"),
    ("under_review", "review"),
    ("action_needed", "pending"),
    ("invited", "pending"),
    ("submitted", "pending"),
    ("rejected", "rejected"),
    ("auto_closed", "rejected"),
])
def test_pill_variant(status, variant):
    assert pill_variant(status) == variant


def test_every_status_has_a_pill():
    for status in set(Vendor.Status.values) | set(Decision.Status.values):
        assert pill_variant(status) in VARIANTS
        assert pill_label(status) != status  # has a real label
    assert pill_variant(Vendor.Status.APPROVED) == "approved"  # enum members work too


def test_status_pill_template():
    html = render_to_string("components/status_pill.html", {"status": "under_review"})
    assert 'class="pill pill--review"' in html and "Review" in html


# --- Page templates -----------------------------------------------------------------


CREDIT_LINKS = ["https://github.com/mesonicDEVAJ18", "https://www.linkedin.com/in/devajrathore"]


def _request(path="/"):
    return RequestFactory().get(path)


def _team_user():
    return get_user_model()(email="asha@example.com", first_name="Asha", role="admin")


def test_base_links_stylesheets_and_preloads_fonts():
    html = render_to_string("base.html", request=_request())
    css = [m for m in re.findall(r'href="/static/css/([^"]+)"', html)]
    assert css == ["tokens.css", "theme.css", "chrome.css"]
    for font in FONTS:
        assert f'rel="preload" href="/static/{font}"' in html
    assert '<html lang="en">' in html


def test_global_header_and_footer_on_every_shell():
    for template in ["base.html", "team/base.html", "vendor/base.html"]:
        html = render_to_string(template, request=_request())
        assert 'class="site-header"' in html and 'class="site-footer"' in html, template
        assert "Devaj Rathore" in html, template
        for link in CREDIT_LINKS:
            assert f'href="{link}"' in html, (template, link)


def test_team_header_for_anonymous_shows_mark_only():
    html = render_to_string("team/base.html", request=_request())
    assert "Review queue" not in html and "Log out" not in html and "Invite vendor" not in html


def test_team_nav_links_built_pages_and_marks_the_rest_soon():
    request = _request("/audit/")
    html = render_to_string("team/base.html", {"user": _team_user()}, request=request)
    # Tracker and Audit trail are real pages (2.11), Review queue (4.3) and Analytics (4.6) too.
    assert '<a class="site-header__link" href="/tracker/">Tracker</a>' in html
    assert '<a class="site-header__link" href="/review/">Review queue</a>' in html
    assert '<a class="site-header__link" href="/analytics/">Analytics</a>' in html
    assert '<a class="site-header__link" href="/audit/" aria-current="page">Audit trail</a>' in html
    assert 'title="Not built yet"' not in html
    assert ">asha@example.com</span>" in html and 'site-header__role">Admin<' in html and "Log out" in html
    assert '<a class="site-header__cta" href="/invite/">Invite vendor</a>' in html
    # Footer columns are for logged-in team members.
    assert 'aria-label="Footer"' in html and "Style guide" in html


def test_reviewer_does_not_see_invite_vendor():
    user = get_user_model()(email="ravi@example.com", role="reviewer")
    html = render_to_string("team/base.html", {"user": user}, request=_request())
    assert "Invite vendor" not in html


def test_vendor_shell_has_no_team_links():
    html = render_to_string(
        "vendor/base.html", {"vendor": {"reference": "VND-0042"}, "user": _team_user()}, request=_request()
    )
    for text in ["Review queue", "Invite vendor", "/admin/", "Style guide", "Log out"]:
        assert text not in html, text
    assert "VND-0042" in html
    assert "css/theme.css" in html


# --- Email layout ---------------------------------------------------------------------


def test_render_email():
    email = render_email("ui/email_sample", {
        "vendor": {"reference": "VND-0042", "name": "Acme Technologies Pvt Ltd"},
        "fix_items": [{"field": "IFSC", "reason": "IFSC code should be 11 characters."}],
        "cta_url": "https://example.com/fix",
        "cta_label": "Fix 1 field",
    })
    assert email.subject == "VND-0042 · Action needed: three fields to fix"
    assert "\n" not in email.subject
    # Inline styles only: clients strip <style> and never load /static.
    assert "<style" not in email.html and "<link" not in email.html and "/static/" not in email.html
    assert "https://example.com/fix" in email.html and "Fix 1 field" in email.html
    assert "VND-0042" in email.html
    assert "IFSC: IFSC code should be 11 characters." in email.text
    assert "Fix 1 field: https://example.com/fix" in email.text
    assert "\n\n\n" not in email.text
    assert "<" not in email.text


def test_render_email_without_subject_template(tmp_path, settings):
    (tmp_path / "plain.txt").write_text("Hello")
    (tmp_path / "plain.html").write_text("<p>Hello</p>")
    settings.TEMPLATES = [{**settings.TEMPLATES[0], "DIRS": [tmp_path]}]
    email = render_email("plain")
    assert email.subject == "" and email.text == "Hello\n"


# --- Style guide and admin -----------------------------------------------------------


@pytest.fixture
def staff_client(client, db):
    user = get_user_model().objects.create_superuser("admin@example.com", "pw-123456!")
    client.force_login(user)
    return client


@pytest.mark.django_db
@pytest.mark.parametrize("name", ["styleguide", "styleguide_email"])
def test_styleguide_is_team_only(client, name):
    response = client.get(reverse(name))
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("login"))


def test_styleguide_renders_every_component(staff_client):
    response = staff_client.get(reverse("styleguide"))
    assert response.status_code == 200
    html = response.content.decode()
    for variant in VARIANTS:
        assert f"pill--{variant}" in html
    for label in ["In pipeline", "Auto-approved", "Needs judgement", "Median time to decision"]:
        assert label in html
    for cls in ['class="card', 'class="table"', 'class="stages"', 'class="kpis', 'class="btn"', "link-arrow"]:
        assert cls in html, cls
    assert "Invite vendor" in html  # superuser has the admin role


def test_styleguide_email_preview(staff_client):
    response = staff_client.get(reverse("styleguide_email"))
    assert response.status_code == 200
    assert response["X-Frame-Options"] == "SAMEORIGIN"
    assert b"Three fields need a fix" in response.content


@pytest.mark.django_db
def test_login_page_is_themed(client):
    # The admin's own login page redirects to the themed team login (issue 1.1).
    response = client.get(reverse("admin:login"), follow=True)
    assert response.redirect_chain[-1][0].startswith(reverse("login"))
    html = response.content.decode()
    assert "css/theme.css" in html and "css/chrome.css" in html
    assert 'class="site-header"' in html and 'class="site-footer"' in html
    assert "Review queue" not in html  # anonymous: mark only
    for link in CREDIT_LINKS:
        assert link in html
    assert "dark_mode.css" not in html


def test_admin_index_is_themed(staff_client):
    response = staff_client.get(reverse("admin:index"))
    assert response.status_code == 200
    html = response.content.decode()
    assert "css/admin.css" in html and "Raw data" in html
    # admin.css comes after the admin's own stylesheets so it wins.
    assert html.index("admin/css/base.css") < html.index("css/admin.css")
    # The global header replaces the admin's, with the team nav (Tracker is the real page now).
    assert 'id="header"' not in html
    assert '<a class="site-header__link" href="/tracker/">Tracker</a>' in html
    assert '<a class="site-header__link" href="/admin/" aria-current="page">Admin</a>' in html
    assert "Devaj Rathore" in html


def test_only_admins_see_admin_and_records():
    """#98: the Admin nav item and the footer's admin Records links show to admins only."""
    admin_html = render_to_string("team/base.html", {"user": _team_user()}, request=_request())
    assert '<a class="site-header__link" href="/admin/">Admin</a>' in admin_html and "Records" in admin_html
    reviewer = get_user_model()(email="ravi@example.com", role="reviewer")
    html = render_to_string("team/base.html", {"user": reviewer}, request=_request())
    assert "/admin/" not in html and "Records" not in html


def test_the_credit_reads_built_by():
    """#98: "Built by Devaj Rathore 👾", the name a cat button on team pages, plain on vendor pages."""
    html = render_to_string("team/base.html", {"user": _team_user()}, request=_request())
    assert "Built by <button" in html and "👾" in html and "Designed and built" not in html
    vendor_html = render_to_string("vendor/base.html", {"vendor": {"reference": "VND-0042"}}, request=_request())
    assert "Built by Devaj Rathore" in vendor_html and "👾" in vendor_html and "data-cat-trigger" not in vendor_html


def test_footer_shows_no_clock():
    """#58: the footer shows facts only; the time changed on every load."""
    html = render_to_string("team/base.html", {"user": _team_user()}, request=_request())
    footer = html[html.index('class="site-footer"'):]
    assert not re.search(r"\d{1,2}:\d{2}", footer) and " IST" not in footer


@pytest.mark.parametrize("email, modifier", [
    ("asha@example.com", ""),
    ("procurement.lead@example.com", "site-header__email--sm"),
    ("procurement.operations.lead@acme-vendors.example", "site-header__email--xs"),
])
def test_header_shows_the_whole_email_smaller_as_it_grows(email, modifier):
    """#59: never truncated; the font steps down with the address's length."""
    user = get_user_model()(email=email, role="reviewer")
    html = render_to_string("team/base.html", {"user": user}, request=_request())
    assert f'<span class="site-header__email {modifier}">{email}</span>' in html
    css = _css("css/chrome.css")
    meta = re.search(r"\.site-header__meta\s*\{[^}]*\}", css).group(0)
    assert "ellipsis" not in meta and "overflow" not in meta


@pytest.mark.parametrize("kind, label", [
    ("initial", "Form submitted"), ("documents", "Documents received"), ("correction", "Correction"),
    ("full_resubmission", "Full resubmission"), ("renewal", "Document renewal"),
])
def test_run_label(kind, label):
    """#61: a version is shown as a verification run, captioned by what arrived."""
    from onboarding.templatetags.ui import run_label

    assert str(run_label(kind)) == label
