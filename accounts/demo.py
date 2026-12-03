"""Demo logins: one admin and one reviewer whose credentials the public home page shows.

    demo.logins()        # [Login(role="admin", email=…, password=…), Login(role="reviewer", …)], or []
    demo.sync()          # the seed step: create / re-activate them, or deactivate them when off

Only while ``settings.DEMO_LOGINS`` is on. The demo admin is an ordinary admin (role admin,
never a superuser), so it can't change the break-glass admin. The passwords are derived from
``SECRET_KEY``: the same on every start, never in the repo, and different on every deploy that
has its own key. Each start sets them again, so the passwords on the home page always work,
even if a visitor changed one.
"""

import base64
import hashlib
import hmac
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction

ACCOUNTS = (("admin", "demo-admin@example.com"), ("reviewer", "demo-reviewer@example.com"))


@dataclass(frozen=True)
class Login:
    role: str
    email: str
    password: str


def password_for(email: str) -> str:
    digest = hmac.new(settings.SECRET_KEY.encode(), f"demo-login:{email}".encode(), hashlib.sha256).digest()
    return "demo-" + base64.b32encode(digest).decode()[:12].lower()


def logins() -> list[Login]:
    """The logins to show, or none while DEMO_LOGINS is off."""
    if not settings.DEMO_LOGINS:
        return []
    return [Login(role, email, password_for(email)) for role, email in ACCOUNTS]


def sync() -> str:
    """Make the demo accounts match DEMO_LOGINS. Idempotent; every change is audited."""
    from onboarding.audit import record, snapshot

    from .models import User
    from .team import FIELDS

    done = []
    for role, email in ACCOUNTS:
        with transaction.atomic():
            user = User.objects.select_for_update().filter(email__iexact=email).first()
            if not settings.DEMO_LOGINS:
                if user and user.is_active:
                    before = snapshot(user, FIELDS)
                    user.is_active = False
                    user.save(update_fields=["is_active"])
                    record("team.member_changed", target=user, before=before, after={"is_active": False})
                    done.append(f"deactivated {email}")
                continue
            password = password_for(email)
            if user is None:
                user = User.objects.create_user(email, password, role=role)
                record("team.member_added", target=user, after=snapshot(user, FIELDS))
                done.append(f"created {email}")
                continue
            before = snapshot(user, FIELDS)
            changed = {}
            if not user.is_active:
                user.is_active = changed["is_active"] = True
            if user.role != role or user.is_superuser:
                user.role, user.is_superuser = role, False
                changed["role"] = role
            if changed:
                user.save()
                record("team.member_changed", target=user, before={k: before[k] for k in changed}, after=changed)
            if not user.check_password(password):
                user.set_password(password)
                user.save(update_fields=["password"])
                record("team.password_reset", target=user)
                changed["password"] = True
            done.append(f"{'updated' if changed else 'kept'} {email}")
    return ", ".join(done) or "off"
