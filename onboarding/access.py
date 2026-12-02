"""Vendor links: signed, expiring, hashed, single-purpose (issue 1.3, AGENTS.md invariant 7).

Vendors have no accounts. Every email carries a link scoped to one vendor and one
purpose (form, correction or status):

    link = access.issue(vendor, AccessToken.Purpose.FORM, actor=request.user)
    link.url        # https://…/v/form/<token>/  (put it in the email; never store it)

    @access.vendor_link(AccessToken.Purpose.FORM)
    def vendor_form(request):            # request.vendor, request.access_token
        ...
        with transaction.atomic():
            submission = ...
            access.consume(request.access_token)   # form/correction links are single-use

Rules:
- A link lives ``settings.VENDOR_LINK_TTL`` (5 days), measured with ``clock.now()``.
- Form and correction links are spent when the vendor submits (``consume``). Status
  links can be opened until they expire, so the status page's Refresh works.
- Issuing a form or correction link expires the vendor's earlier live ones for that
  purpose. Status links never supersede each other: each stays usable until it expires.
- The token is random, signed with a purpose-specific salt (a form token does not
  even verify on a status URL), and stored only as a SHA-256 hash.
"""

import hashlib
import secrets
from dataclasses import dataclass
from functools import wraps

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.shortcuts import render
from django.urls import reverse
from django.utils import translation
from django.views.decorators.cache import never_cache

from . import clock
from .audit import record, snapshot
from .models import AccessToken, Vendor

Purpose = AccessToken.Purpose

SINGLE_USE = frozenset({Purpose.FORM, Purpose.CORRECTION, Purpose.RENEWAL})

# Where each purpose's page lives. Issues 2.3 (form), 3.2 (correction) and 2.8 (status)
# register these routes and wrap their views with @vendor_link(purpose).
PATHS = {
    Purpose.FORM: "/v/form/{token}/",
    Purpose.CORRECTION: "/v/fix/{token}/",
    Purpose.STATUS: "/v/status/{token}/",
    Purpose.RENEWAL: "/v/renew/{token}/",
}

FINAL_STATUSES = frozenset({Vendor.Status.APPROVED, Vendor.Status.REJECTED, Vendor.Status.AUTO_CLOSED})


class LinkError(Exception):
    """Base for links that cannot be used."""

    token: AccessToken | None = None


class LinkInvalid(LinkError):
    """Tampered, unknown, or opened on the wrong page. The vendor is unknown."""


class LinkExpired(LinkError):
    def __init__(self, token):
        super().__init__(f"{token} expired")
        self.token = token


class LinkUsed(LinkError):
    def __init__(self, token):
        super().__init__(f"{token} already used")
        self.token = token


@dataclass(frozen=True)
class IssuedLink:
    raw: str  # the token as it appears in the URL; shown once, never stored
    url: str
    token: AccessToken

    @property
    def path(self) -> str:
        """The site-relative URL, for redirects and links on our own pages."""
        return link_path(self.token.purpose, self.raw)


# --- Tokens ----------------------------------------------------------------------------


def _signer(purpose) -> signing.Signer:
    return signing.Signer(salt=f"vendor-link.{purpose}", sep=".")


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def link_path(purpose, raw: str) -> str:
    return PATHS[purpose].format(token=raw)


def link_url(purpose, raw: str) -> str:
    return settings.SITE_URL + link_path(purpose, raw)


def issue(vendor, purpose, *, actor=None) -> IssuedLink:
    """Create a link for ``vendor`` and ``purpose``. Earlier live form/correction links expire."""
    purpose = Purpose(purpose)
    raw = _signer(purpose).sign(secrets.token_urlsafe(32))
    with transaction.atomic():
        now = clock.now()
        # A new form or correction link replaces the old one (only one can be filled in).
        # Status links are read-only, so each email's link keeps working until it expires:
        # an approval email must not break the status page the vendor already has open.
        live = AccessToken.objects.none() if purpose not in SINGLE_USE else (
            AccessToken.objects.select_for_update().filter(
                vendor=vendor, purpose=purpose, expires_at__gt=now, used_at__isnull=True
            )
        )
        for old in live:
            before = snapshot(old, ["expires_at"])
            old.expires_at = now
            old.save(update_fields=["expires_at"])
            record("access_token.superseded", actor=actor, target=old, before=before,
                   after=snapshot(old, ["expires_at"]))
        token = AccessToken.objects.create(
            vendor=vendor, purpose=purpose, token_hash=_hash(raw), expires_at=now + settings.VENDOR_LINK_TTL
        )
        record("access_token.issued", actor=actor, target=token,
               after=snapshot(token, ["purpose", "expires_at"]))
    return IssuedLink(raw=raw, url=link_url(purpose, raw), token=token)


def find(raw: str, purpose=None) -> AccessToken | None:
    """The stored token for a correctly signed ``raw``, whether or not it is still usable.

    With ``purpose``, only that purpose's signature is accepted; without it, any.
    """
    purposes = [Purpose(purpose)] if purpose is not None else list(Purpose)
    for candidate in purposes:
        try:
            _signer(candidate).unsign(raw)
        except signing.BadSignature:
            continue
        return (
            AccessToken.objects.select_related("vendor")
            .filter(token_hash=_hash(raw), purpose=candidate)
            .first()
        )
    return None


def resolve(raw: str, purpose) -> AccessToken:
    """The usable token for this page, or LinkInvalid / LinkUsed / LinkExpired."""
    token = find(raw, purpose)
    if token is None:
        raise LinkInvalid("Not a link for this page.")
    if token.purpose in SINGLE_USE and token.used_at is not None:
        raise LinkUsed(token)
    if token.expires_at <= clock.now():
        raise LinkExpired(token)
    return token


def consume(token: AccessToken, *, actor="vendor") -> AccessToken:
    """Spend a form or correction link (call inside the submission's transaction).

    Status links are never spent: this returns them unchanged.
    """
    if token.purpose not in SINGLE_USE:
        return token
    with transaction.atomic():
        locked = AccessToken.objects.select_for_update().get(pk=token.pk)
        if locked.used_at is not None:
            raise LinkUsed(locked)
        if locked.expires_at <= clock.now():
            raise LinkExpired(locked)
        before = snapshot(locked, ["used_at"])
        locked.used_at = clock.now()
        locked.save(update_fields=["used_at"])
        record("access_token.used", actor=actor, target=locked, before=before,
               after=snapshot(locked, ["used_at"]))
    token.used_at = locked.used_at
    return token


def state(token: AccessToken) -> str:
    """live, used or expired (a superseded or revoked link counts as expired)."""
    if token.purpose in SINGLE_USE and token.used_at is not None:
        return "used"
    return "expired" if token.expires_at <= clock.now() else "live"


def expire(token: AccessToken, *, actor) -> bool:
    """Stop a live link now (an admin on the Team page, issue 7.5). False if it wasn't live."""
    with transaction.atomic():
        locked = AccessToken.objects.select_for_update().get(pk=token.pk)
        if state(locked) != "live":
            return False
        before = snapshot(locked, ["expires_at"])
        locked.expires_at = clock.now()
        locked.save(update_fields=["expires_at"])
        record("access_token.revoked", actor=actor, target=locked, before=before,
               after={**snapshot(locked, ["expires_at"]), "purpose": locked.purpose})
    token.expires_at = locked.expires_at
    return True


# --- Views -----------------------------------------------------------------------------


def mask_email(email: str) -> str:
    """r•••@acme.example: enough for the vendor to recognise the address, not to learn it."""
    local, _, domain = email.partition("@")
    return f"{local[:1]}•••@{domain}" if domain else "•••"


# The token is in the URL: never send it to another site. "same-origin", not "no-referrer":
# under no-referrer browsers send ``Origin: null`` on form POSTs, and Django's CSRF check
# rejects every vendor form ("Origin checking failed - null does not match").
REFERRER_POLICY = "same-origin"


def _no_referrer(response):
    response["Referrer-Policy"] = REFERRER_POLICY
    return response


def vendor_language(vendor) -> str:
    """The language a vendor's pages render in: theirs if we offer it, else the default (6.1)."""
    codes = {code for code, _ in settings.LANGUAGES}
    return vendor.language if vendor.language in codes else settings.LANGUAGE_CODE


def in_vendor_language(vendor, render_page):
    """Call ``render_page()`` under the vendor's language and label the response with it.

    There is no LocaleMiddleware: the browser's Accept-Language never picks the language,
    so team pages stay English and vendor pages follow ``vendor.language`` only.
    """
    language = vendor_language(vendor)
    with translation.override(language):
        response = render_page()
    response["Content-Language"] = language
    return response


def render_link_error(request, error: LinkError, raw: str):
    """The page for a link that cannot be used (issue 1.4).

    The invalid page names no vendor, so it stays in the default language; the
    expired/used page is in the link's vendor's language.
    """
    if isinstance(error, LinkInvalid) or error.token is None:
        return _no_referrer(render(request, "vendor/link_invalid.html", status=404))
    token = error.token
    return in_vendor_language(token.vendor, lambda: _render_expired(request, error, token, raw))


def _render_expired(request, error: LinkError, token: AccessToken, raw: str):
    return _no_referrer(render(request, "vendor/link_expired.html", {
        "vendor": token.vendor,
        "used": isinstance(error, LinkUsed),
        "purpose": token.purpose,
        "masked_email": mask_email(token.vendor.invited_email),
        "link_days": settings.VENDOR_LINK_TTL.days,
        "token": raw,
    }, status=410))


def vendor_link(purpose):
    """Decorate a vendor view that takes ``<token>`` from the URL.

    The view only ever sees the link's own vendor: ``request.vendor`` and
    ``request.access_token``. It renders in the vendor's language (6.1), and
    ``request.language_url`` is where the header's language switcher posts. Unusable
    links get the expired/used page (410) or the invalid page (404). Responses are
    never cached and never send a Referer to another site.
    """
    purpose = Purpose(purpose)

    def decorator(view):
        @wraps(view)
        @never_cache
        def wrapped(request, token, *args, **kwargs):
            try:
                access = resolve(token, purpose)
            except LinkError as error:
                return render_link_error(request, error, token)
            request.vendor = access.vendor
            request.access_token = access
            # The header's language switcher posts here (6.1).
            request.language_url = reverse("vendor_language", args=[token])
            return _no_referrer(in_vendor_language(access.vendor, lambda: view(request, *args, **kwargs)))

        return wrapped

    return decorator
