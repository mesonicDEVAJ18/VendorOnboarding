"""The one Gmail service (AGENTS.md invariant 12). Send and read all email here.

    from onboarding.gmail import get_gmail_service

    log = get_gmail_service().send(to=vendor.invited_email, subject=..., text=...,
                                   kind=EmailLog.Kind.INVITE, vendor=vendor)
    if log.status == EmailLog.Status.FAILED: ...

``settings.GMAIL_SERVICE`` names the backend class, so tests and local runs can
swap in a fake without touching callers.
"""

from django.conf import settings
from django.utils.module_loading import import_string

from .base import GmailError, GmailService
from .message import InboundAttachment, InboundMessage

__all__ = [
    "GmailError", "GmailService", "InboundAttachment", "InboundMessage", "get_gmail_service",
]


def get_gmail_service() -> GmailService:
    return import_string(settings.GMAIL_SERVICE)()
