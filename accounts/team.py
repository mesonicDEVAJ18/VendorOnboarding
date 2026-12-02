"""Managing team members from the team UI (issue 7.5); the Django admin's rules, audited.

Admins add members (who get a set-password email), change names and roles, switch
members off and email set-password links. Nobody is deleted, so the audit trail keeps
every name. Break-glass superusers are managed only from the command line, so no one
but another superuser can change them or send them a link.
"""

from django.db import transaction

from onboarding.audit import diff, record, snapshot

from . import passwords
from .models import User

FIELDS = ("email", "first_name", "last_name", "role", "is_active")


def can_manage(actor, member) -> bool:
    return not member.is_superuser or actor.is_superuser


def add_member(form, *, actor) -> User:
    """Save a valid AddMemberForm; the set-password email goes out after the commit."""
    with transaction.atomic():
        member = form.save(commit=False)
        member.set_unusable_password()
        member.save()
        record("team.member_added", actor=actor, target=member, after=snapshot(member, FIELDS))
        passwords.send_password_link_on_commit(member, reason=passwords.INVITE, actor=actor)
    return member


def change_member(form, *, actor) -> User:
    """Save a valid ChangeMemberForm; audits only what changed (nothing changed, nothing recorded)."""
    with transaction.atomic():
        before = snapshot(User.objects.select_for_update().get(pk=form.instance.pk), FIELDS)
        member = form.save()
        old, new = diff(before, snapshot(member, FIELDS))
        if old or new:
            record("team.member_changed", actor=actor, target=member, before=old, after=new)
    return member


def send_link(member, *, actor):
    """Email a set-password link: a reset if they have a password, else the invite again.

    Returns the EmailLog, or None when the member is inactive or a superuser the actor
    can't manage. Call outside ``atomic()``.
    """
    if not member.is_active or not can_manage(actor, member):
        return None
    reason = passwords.RESET if member.has_usable_password() else passwords.INVITE
    return passwords.send_password_link(member, reason=reason, actor=actor)
