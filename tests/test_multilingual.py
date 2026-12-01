"""Issue 6.3: vendor pages and emails in the vendor's language; rules and the team UI stay English."""

import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils.html import escape
from django.utils import translation

from accounts.passwords import send_password_link
from onboarding import access, followup, intake, invites, pipeline, samples
from onboarding.models import CheckResult, EmailLog, Outcome, Submission, Vendor

from .test_happy_path import FORM

SITE = "https://onboarding.example"
PDF = b"%PDF-1.4 multilingual "
S = Vendor.Status
INDIC = re.compile(r"[ऀ-ॿ஀-௿]")  # Devanagari, Tamil

INVITE_SUBJECT = {
    "en": "Start your vendor onboarding",
    "hi": "अपनी विक्रेता ऑनबोर्डिंग शुरू करें",
    "ta": "உங்கள் விற்பனையாளர் ஆன்போர்டிங்கைத் தொடங்கவும்",
    "de": "Starten Sie Ihr Lieferanten-Onboarding",
}
ENGLISH_LETTERS = {
    "hi": "अंग्रेज़ी अक्षरों में दर्ज करें",
    "ta": "ஆங்கில எழுத்துகளில் உள்ளிடவும்",
    "de": "in lateinischen Buchstaben (A–Z) ein",
}


@pytest.fixture(autouse=True)
def site(settings, fake_gmail):
    settings.SITE_URL = SITE
    return fake_gmail


@pytest.fixture
def run(django_capture_on_commit_callbacks):
    def call(func, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return func(*args, **kwargs)

    return call


def invite(team_admin, language, run, name="Acme Technologies", email="ops@acme.example"):
    vendor, _ = run(invites.invite, name=name, email=email, language=language, actor=team_admin)
    return vendor


def link(message, kind):
    match = re.search(re.escape(SITE) + rf"(/v/{kind}/[^\s\"<]+/)", message.text)
    assert match, message.text
    return match.group(1)


def send_documents(vendor, fake_gmail, run, files=samples.INDIA_DOCUMENTS):
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}",
                       attachments={name: PDF + name.encode() for name in files})
    run(intake.poll, throttle=False)
    vendor.refresh_from_db()


def lang_of(html):
    return re.search(r'<html lang="([^"]+)"', html).group(1)


# --- Emails -----------------------------------------------------------------------------------


@pytest.mark.parametrize("language", ["en", "hi", "ta", "de"])
def test_the_invite_is_in_the_chosen_language(team_admin, site, run, language):
    vendor = invite(team_admin, language, run)
    [mail] = site.outbox()
    assert mail.subject == f"{vendor.reference} · {INVITE_SUBJECT[language]}"
    assert vendor.reference in mail.text and "/v/form/" in mail.text and "/v/status/" in mail.text
    assert f'<html lang="{language}">' in mail.html
    assert "PAN_acme.pdf" in mail.text  # file-name examples stay as typed


def test_fix_items_are_emailed_in_the_vendors_language_and_notes_stay_english(
        client, team_admin, site, run):
    vendor = invite(team_admin, "hi", run)
    run(client.post, link(site.outbox()[-1], "form"), {**FORM, "phone": "98765 43210"})
    send_documents(vendor, site, run, files=("PAN_acme.pdf", "BANK_acme.pdf"))
    assert vendor.status == S.ACTION_NEEDED

    pending = site.outbox()[-1]
    assert pending.subject == f"{vendor.reference} · 2 चीज़ें ठीक करनी हैं"
    phone = CheckResult.objects.get(code="FORMAT_PHONE", submission__vendor=vendor)
    assert phone.vendor_message.startswith("फ़ोन नंबर अंतरराष्ट्रीय प्रारूप में दें")
    assert phone.vendor_message in pending.text
    for result in CheckResult.objects.filter(submission__vendor=vendor):
        assert not INDIC.search(result.internal_note), result.internal_note  # the team reads English


def test_a_reminder_follows_the_vendors_language(team_admin, site, clock, run):
    vendor = invite(team_admin, "ta", run)
    clock.advance(timedelta(days=5, minutes=1))
    run(followup.send_reminders)
    reminder = site.outbox(to=vendor.invited_email)[-1]
    assert reminder.subject == f"{vendor.reference} · நினைவூட்டல்: உங்கள் ஆன்போர்டிங் படிவம் காத்திருக்கிறது"


def test_switching_language_changes_the_next_email(client, team_admin, site, run):
    vendor = invite(team_admin, "en", run)
    invite_mail = site.outbox()[-1]
    form = link(invite_mail, "form")
    client.post(f"/v/language/{form.split('/')[3]}/", {"language": "de", "next": form})
    run(client.post, form, FORM)
    received = site.outbox()[-1]
    assert received.subject == f"{vendor.reference} · Angaben erhalten: Senden Sie jetzt Ihre Dokumente"
    assert invite_mail.subject.endswith(INVITE_SUBJECT["en"])  # what was already sent stays as it was


# --- Vendor pages -----------------------------------------------------------------------------


@pytest.mark.parametrize("language", ["hi", "ta", "de"])
def test_the_form_explains_english_letters_in_the_vendors_language(client, team_admin, site, run, language):
    vendor = invite(team_admin, language, run)
    html = client.get(link(site.outbox()[-1], "form")).content.decode()
    assert lang_of(html) == language and ENGLISH_LETTERS[language] in html
    assert vendor.reference in html


def test_choice_labels_are_translated_on_the_form(client, vendor):
    vendor.language = "de"
    vendor.save()
    html = client.get(access.issue(vendor, access.Purpose.FORM).path).content.decode()
    assert ">Einzelunternehmen<" in html and ">Unternehmen<" in html
    assert 'value="sole_proprietor"' in html  # stored values never change


def test_the_status_page_is_in_the_vendors_language(client, vendor):
    vendor.language = "hi"
    vendor.save()
    html = client.get(access.issue(vendor, access.Purpose.STATUS).path).content.decode()
    assert "आपके फ़ॉर्म का इंतज़ार है।" in html and "Waiting for your form." not in html
    assert "रीफ़्रेश करें" in html


# --- Language-neutral rules --------------------------------------------------------------------


def test_identifiers_in_another_script_fail_the_format_check(client, team_admin, site, run):
    vendor = invite(team_admin, "hi", run)
    run(client.post, link(site.outbox()[-1], "form"), {**FORM, "pan": "अबकडे१२३४फ"})
    send_documents(vendor, site, run)
    pan = CheckResult.objects.get(code="FORMAT_PAN", submission__vendor=vendor)
    assert pan.outcome == Outcome.FIX
    assert pan.vendor_message.startswith("आपका PAN 10 अक्षरों का होना चाहिए")


def test_the_same_details_decide_the_same_in_every_language(client, team_admin, site, run):
    """Stages 0-4 read only the submission; stage 5 compares vendors, so it is left out."""
    outcomes = {}
    for index, language in enumerate(["en", "hi", "ta", "de"]):
        email = f"ops{index}@acme.example"
        vendor = invite(team_admin, language, run, name=f"Acme {index}", email=email)
        form = link(site.outbox(to=email)[-1], "form")
        values = {**FORM, "account_number": f"5010012345678{index}", "account_number_confirm": f"5010012345678{index}",
                  "pan": f"AAACA123{index}F", "gstin": f"27AAACA123{index}F1Z"}
        run(client.post, form, values)
        send_documents(vendor, site, run, files=(f"PAN_{index}.pdf", f"GST_{index}.pdf", f"BANK_{index}.pdf"))
        submission = Submission.objects.get(vendor=vendor)
        outcomes[language] = sorted(submission.check_results.exclude(stage=5).values_list("code", "outcome"))
    assert len(set(map(repr, outcomes.values()))) == 1, outcomes


# --- The team stays English --------------------------------------------------------------------


@pytest.fixture
def hindi_under_review(team_admin, reviewer, site, run):
    vendor = invite(team_admin, "hi", run)
    token = access.issue(vendor, access.Purpose.FORM).token
    run(pipeline.submit_form, vendor, {**samples.india_company(account_holder_name="Rahul Sharma"),
                                       "contact_email": vendor.invited_email}, token=token)
    send_documents(vendor, site, run)
    assert vendor.status == S.UNDER_REVIEW
    return vendor


def test_the_team_alert_is_english_for_a_hindi_vendor(hindi_under_review, reviewer, site):
    [alert] = site.outbox(to=reviewer.email)
    assert alert.subject == f"{hindi_under_review.reference} · Needs review: {hindi_under_review.name}"
    assert not INDIC.search(alert.text) and not INDIC.search(alert.html)
    assert '<html lang="en">' in alert.html


@pytest.mark.parametrize("page", ["tracker", "vendor_detail", "review_detail"])
def test_team_pages_are_english_for_a_hindi_vendor(reviewer_client, hindi_under_review, page):
    args = [] if page == "tracker" else [hindi_under_review.reference]
    response = reviewer_client.get(reverse(page, args=args), HTTP_ACCEPT_LANGUAGE="hi")
    html = response.content.decode()
    assert response.status_code == 200 and lang_of(html) == "en"
    assert 'data-status="under_review">Review</span>' in html
    # The email log quotes each subject as sent (in Hindi): that is the record, not the UI.
    for log in EmailLog.objects.filter(vendor=hindi_under_review):
        html = html.replace(escape(log.subject), "")
    assert not INDIC.search(html)


def test_team_password_email_is_english_whatever_language_is_active(reviewer, site):
    with translation.override("de"):
        log = send_password_link(reviewer)
    mail = site.outbox(to=reviewer.email)[-1]
    assert log.status == "sent" and mail.subject == "Set your Vendor Onboarding password"
    assert '<html lang="en">' in mail.html
