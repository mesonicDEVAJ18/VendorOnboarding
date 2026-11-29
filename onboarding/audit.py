"""The one way to write the audit trail (AGENTS.md invariant 6).

Every action by the system, a team member or a vendor calls ``record()``.
Call it inside the same ``transaction.atomic()`` as the action it describes,
so the change and its audit row commit or roll back together::

    with transaction.atomic():
        before = snapshot(vendor, ["status"])
        vendor.status = Vendor.Status.APPROVED
        vendor.save()
        record("vendor.approved", actor=request.user, target=vendor,
               before=before, after=snapshot(vendor, ["status"]))

Action names are dotted, lowercase ``noun.verb`` (``vendor.invited``,
``submission.created``, ``admin.vendor.changed``), so analytics can count them.
"""

import json
import re

from django.contrib.auth import get_user_model
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import FileField

from .models import AuditEvent, Vendor

ACTION_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
ACTION_MAX_LENGTH = AuditEvent._meta.get_field("action").max_length

# Never written to the audit log, even as hashes.
SECRET_FIELDS = frozenset({"password", "token_hash"})


def record(action, *, actor=None, target=None, vendor=None, before=None, after=None):
    """Write one AuditEvent and return it.

    actor:  None or "system" for the system, "vendor" for a vendor (vendors have
            no accounts), or a team member's User (recorded as reviewer).
    target: the saved object acted on. The vendor is inferred from it when not given.
    before/after: JSON-able values (dates, Decimals and UUIDs are converted).
    """
    if not isinstance(action, str) or len(action) > ACTION_MAX_LENGTH or not ACTION_RE.match(action):
        raise ValueError(f"Audit action must be a dotted lowercase noun.verb name, got {action!r}.")

    actor_type, actor_user = _resolve_actor(actor)

    if target is not None and target.pk is None:
        raise ValueError("Audit target must be saved before it is recorded.")

    event = AuditEvent(
        action=action,
        actor_type=actor_type,
        actor_user=actor_user,
        before=_jsonable(before),
        after=_jsonable(after),
    )
    if target is not None:
        event.target = target

    if vendor is not None:
        event.vendor = vendor
    elif isinstance(target, Vendor):
        event.vendor = target
    elif getattr(target, "vendor_id", None) is not None:
        event.vendor_id = target.vendor_id

    event.save()
    return event


def snapshot(instance, fields=None):
    """The instance's field values as a JSON-safe dict.

    Foreign keys give their id and files their name. Secret fields are skipped.
    ``fields`` limits the result to the named fields.
    """
    values = {}
    for field in instance._meta.concrete_fields:
        if field.name in SECRET_FIELDS or (fields is not None and field.name not in fields):
            continue
        value = field.value_from_object(instance)
        if isinstance(field, FileField):
            value = value.name or ""
        values[field.name] = value
    return _jsonable(values)


def diff(before, after):
    """Only the keys whose values differ, as (before_subset, after_subset)."""
    keys = [k for k in {**before, **after} if before.get(k) != after.get(k)]
    return {k: before.get(k) for k in keys}, {k: after.get(k) for k in keys}


def _resolve_actor(actor):
    if actor is None or actor == AuditEvent.Actor.SYSTEM:
        return AuditEvent.Actor.SYSTEM, None
    if actor == AuditEvent.Actor.VENDOR:
        return AuditEvent.Actor.VENDOR, None
    if isinstance(actor, get_user_model()) and actor.is_authenticated and actor.pk is not None:
        return AuditEvent.Actor.REVIEWER, actor
    raise ValueError(f"Audit actor must be 'system', 'vendor' or a team member, got {actor!r}.")


def _jsonable(value):
    if value is None:
        return None
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder))
