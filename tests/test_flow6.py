"""Issue 6.3: Flow 6 end to end, over HTTP, with the fake Gmail.

Invited in Tamil → the form opens in Tamil → the vendor switches to German on the form →
form in → documents by email → Refresh → Approved, with every email after the switch in
German and the team's view in English throughout. The switch is audited.
"""

import re
from datetime import timedelta

import pytest
from django.urls import reverse

from onboarding.models import AuditEvent, EmailLog, Vendor

from .test_happy_path import FORM

SITE = "https://onboarding.example"


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


def link(message, kind):
    match = re.search(re.escape(SITE) + rf"(/v/{kind}/([^\s\"<]+)/)", message.text)
    assert match, message.text
    return match.group(1), match.group(2)


def test_flow6_switch_language_mid_onboarding(client, team_admin, site, clock, django_capture_on_commit_callbacks):
    def call(method, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return getattr(client, method)(*args, **kwargs)

    # 1. The admin invites the vendor in Tamil. The team's page stays English.
    client.force_login(team_admin)
    call("post", reverse("invite_vendor"), {"name": "Acme Technologies", "email": "ops@acme.example", "language": "ta"})
    vendor = Vendor.objects.get()
    assert vendor.language == "ta"
    team_html = client.get(reverse("vendor_detail", args=[vendor.reference])).content.decode()
    assert "<dt>Language</dt><dd>Tamil</dd>" in team_html and '<html lang="en">' in team_html
    client.logout()
    [invite] = site.outbox()
    assert "ஆன்போர்டிங்கைத் தொடங்கவும்" in invite.subject

    # 2. The form opens in Tamil, with the English-letters rule explained in Tamil.
    form_path, form_token = link(invite, "form")
    html = client.get(form_path).content.decode()
    assert '<html lang="ta">' in html and "ஆங்கில எழுத்துகளில் உள்ளிடவும்" in html
    assert '<option value="de" lang="de">Deutsch</option>' in html

    # 3. The vendor switches to German on the form; the same form link is still unspent.
    response = client.post(f"/v/language/{form_token}/", {"language": "de", "next": form_path})
    assert response["Location"] == form_path
    html = client.get(form_path).content.decode()
    assert '<html lang="de">' in html and "Erzählen Sie uns von Acme Technologies" in html

    # 4. The form goes in; the confirmation is in German.
    clock.advance(timedelta(hours=1))
    html = call("post", form_path, FORM).content.decode()
    assert '<html lang="de">' in html
    received = site.outbox()[-1]
    assert received.subject == f"{vendor.reference} · Angaben erhalten: Senden Sie jetzt Ihre Dokumente"
    status_path, _ = link(received, "status")

    # 5. Documents by email; Refresh runs every stage; the status page and approval are in German.
    clock.advance(timedelta(hours=1))
    site.deliver(sender=vendor.invited_email, subject=f"Re: {received.subject}",
                 attachments={"PAN_acme.pdf": b"%PDF-1.4 pan", "GST_acme.pdf": b"%PDF-1.4 gst", "BANK_cheque.pdf": b"%PDF-1.4 bank"})
    assert call("post", status_path).status_code == 302
    html = client.get(status_path).content.decode()
    assert "Genehmigt. Alle Prüfungen bestanden." in html and html.count("Bestanden.") == 6
    vendor.refresh_from_db()
    assert vendor.status == Vendor.Status.APPROVED
    approval = site.outbox()[-1]
    assert approval.subject == f"{vendor.reference} · Genehmigt" and '<html lang="de">' in approval.html

    # 6. The switch is in the audit trail, by the vendor, with before and after.
    event = AuditEvent.objects.get(action="vendor.language_changed")
    assert (event.actor_type, event.before, event.after) == ("vendor", {"language": "ta"}, {"language": "de"})
    kinds = list(EmailLog.objects.filter(vendor=vendor, direction="out").order_by("created_at", "pk")
                 .values_list("kind", flat=True))
    assert kinds == ["invite", "form_received", "approval"]

    # 7. The team still reads English about this vendor.
    client.force_login(team_admin)
    team_html = client.get(reverse("vendor_detail", args=[vendor.reference])).content.decode()
    assert "<dt>Language</dt><dd>German</dd>" in team_html
    assert 'data-status="approved">Approved</span>' in team_html
