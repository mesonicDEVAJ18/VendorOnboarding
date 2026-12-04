"""The home page's H1 is a playable dot-matrix wordmark, drawn in the browser by static/js/wordmark.js."""

import re

from django.test import Client


def _h1s(html):
    return re.findall(r"<h1[^>]*>(.*?)</h1>", html, flags=re.S)


def test_signed_out_home_has_the_wordmark(client, db):
    html = client.get("/").content.decode()
    assert _h1s(html) == ["Vendor Onboarding"]  # one H1: the wordmark's text, shown when the script can't run
    assert "data-wordmark" in html and 'aria-label="Vendor Onboarding"' in html
    assert re.search(r'<script src="[^"]*js/wordmark[^"]*\.js" defer></script>', html)


def test_signed_in_home_has_the_wordmark(reviewer_client):
    html = reviewer_client.get("/").content.decode()
    assert _h1s(html) == ["Vendor Onboarding"]
    assert "data-wordmark" in html and "Open tracker" in html


def test_wordmark_is_only_on_the_home_page(reviewer_client):
    assert "wordmark.js" not in reviewer_client.get("/tracker/").content.decode()
    assert "wordmark.js" not in Client().get("/login/").content.decode()
