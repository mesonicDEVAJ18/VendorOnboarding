"""Set-password links for team members (issue 1.2), sent through the Gmail service.

One link serves both cases:
- invite: an admin added the member, who has no password yet;
- reset:  the member asked on /password/forgot/, or an admin re-sent it.

Links use Django's password-reset tokens: they stop working once the password
is set (or the member logs in) and after PASSWORD_RESET_TIMEOUT.
"""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.db import connection, transaction
from django.urls import reverse
from django.utils import translation
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from onboarding import clock
from onboarding.audit import record
from onboarding.emails import render_email
from onboarding.gmail import get_gmail_service
from onboarding.models import EmailLog

INVITE, RESET = "invite", "reset"

# At most one set-password email per address in this window (forgot-password spam guard).
THROTTLE = timedelta(minutes=10)


def link_lifetime_days() -> int:
    return max(1, settings.PASSWORD_RESET_TIMEOUT // 86400)


def password_link_url(user) -> str:
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    return settings.SITE_URL + reverse("password_set", args=[uid, token])


def recently_sent(email: str) -> bool:
    """A reset email went to ``email`` within THROTTLE. Invites don't count."""
    return EmailLog.objects.filter(
        direction=EmailLog.Direction.OUT,
        kind=EmailLog.Kind.PASSWORD_RESET,
        status=EmailLog.Status.SENT,
        recipients__contains=[email],
        created_at__gte=clock.now() - THROTTLE,
    ).exists()


def send_password_link(user, *, reason=INVITE, actor=None) -> EmailLog:
    """Email ``user`` a set-password link and audit it. Returns the EmailLog.

    Call outside ``atomic()`` (or use ``send_password_link_on_commit``): the
    Gmail service sends immediately. A send failure does not raise; check
    ``log.status``.
    """
    if reason not in (INVITE, RESET):
        raise ValueError(f"Unknown reason {reason!r}.")
    with translation.override("en"):  # team email: always English, whatever is active
        email = render_email("email/team_password", {
            "user": user,
            "reason": reason,
            "invited_by": actor if reason == INVITE and getattr(actor, "pk", None) else None,
            "cta_url": password_link_url(user),
            "cta_label": "Set your password" if reason == INVITE else "Choose a new password",
            "days": link_lifetime_days(),
        })
    log = get_gmail_service().send(
        to=user.email, subject=email.subject, text=email.text, html=email.html,
        kind=EmailLog.Kind.ACCOUNT if reason == INVITE else EmailLog.Kind.PASSWORD_RESET,
    )
    with transaction.atomic():
        record(
            "team.password_link_sent", actor=actor, target=user,
            after={"reason": reason, "email_log": log.pk, "email_status": log.status},
        )
    return log


def send_password_link_on_commit(user, *, reason=INVITE, actor=None) -> None:
    """Send once the surrounding transaction commits (immediately if there is none)."""
    if connection.in_atomic_block:
        transaction.on_commit(lambda: send_password_link(user, reason=reason, actor=actor))
    else:
        send_password_link(user, reason=reason, actor=actor)
