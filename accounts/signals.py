"""Audit every team login, logout and failed login (AGENTS.md invariant 6)."""

from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from onboarding.audit import record


@receiver(user_logged_in, dispatch_uid="audit_team_logged_in")
def audit_logged_in(sender, request, user, **kwargs):
    record("team.logged_in", actor=user, target=user)


@receiver(user_logged_out, dispatch_uid="audit_team_logged_out")
def audit_logged_out(sender, request, user, **kwargs):
    if user is not None and user.pk is not None:
        record("team.logged_out", actor=user, target=user)


@receiver(user_login_failed, dispatch_uid="audit_team_login_failed")
def audit_login_failed(sender, credentials, request=None, **kwargs):
    # Django has already masked the password; keep only the address that was tried.
    attempted = str(credentials.get("username") or credentials.get("email") or "")[:254]
    record("team.login_failed", after={"email": attempted.strip().lower()})
