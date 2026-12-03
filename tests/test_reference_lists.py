"""Issue #88: reference lists (OFAC SDN, RBI IFSC) stored in Postgres as
dated versions, refreshed by the daily job, read by the checks. Fixed inputs only, never the network."""

import io
from datetime import date, timedelta
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.urls import reverse

from onboarding import daily, reference, samples
from onboarding.models import AuditEvent, IfscEntry, Outcome, ReferenceList, SanctionEntry, Vendor
from onboarding.reference import sources
from onboarding.rules.sanctions import Entry

from .lists import clear_lists, install_ifsc
from .test_risk import india, make_vendor, results

K = ReferenceList.Kind
S = Vendor.Status
pytestmark = pytest.mark.django_db

IFSC_CSV = (
    "BANK,IFSC,BRANCH,CENTRE,DISTRICT,STATE,ADDRESS,CONTACT,IMPS,RTGS,CITY,ISO3166,NEFT,MICR,UPI,SWIFT\n"
    "HDFC Bank,HDFC0001234,PARK STREET,JAIPUR,JAIPUR,RAJASTHAN,3 PARK STREET,,true,true,JAIPUR,IN-RJ,true,302240007,true,\n"
    ",AANB0000001,RTGS-HO,SURAT,SURAT,GUJARAT,\"2ND FLOOR, SURAT\",,true,true,SURAT,IN-GJ,true,,false,\n"
    "Broken,SHORT,,,,,,,,,,,,,,\n"
)


def release(kind, version, rows, published_on=date(2026, 12, 1)):
    return sources.Release(f"test:{kind}", version, published_on, rows)


@pytest.fixture
def feeds(monkeypatch):
    """Each source answers with what the test puts in ``feeds[kind]``: a Release, None (unchanged)
    or an exception to raise."""
    answers = {}

    def source(kind):
        def latest(current):
            answer = answers.get(kind)  # unset: unchanged (or nothing to import)
            if isinstance(answer, Exception):
                raise answer
            if answer is not None and current is not None and current.source_version == answer.source_version:
                return None
            return answer
        return latest

    for kind in K.values:
        monkeypatch.setattr(sources, kind, source(kind))
    return answers


# --- Sources -------------------------------------------------------------------------------


def test_ifsc_rows_keep_only_what_checks_need():
    rows = list(sources.parse_ifsc(io.StringIO(IFSC_CSV)))
    assert rows == [
        sources.IfscRow("HDFC0001234", "HDFC Bank", "PARK STREET", "JAIPUR", "RAJASTHAN", "302240007"),
        sources.IfscRow("AANB0000001", "AANB", "RTGS-HO", "SURAT", "GUJARAT", ""),  # no bank name: the code
    ]


def test_the_ifsc_source_imports_only_a_new_release(monkeypatch):
    monkeypatch.undo()  # the real source functions, with the network faked below
    answer = {"tag_name": "v2.0.63", "published_at": "2026-11-20T10:00:00Z",
              "assets": [{"name": "IFSC.csv", "browser_download_url": "https://example.invalid/IFSC.csv"}]}
    monkeypatch.setattr(sources, "latest_ifsc_release", lambda: answer)
    monkeypatch.setattr(sources, "_open", lambda url, accept="*/*": io.BytesIO(IFSC_CSV.encode()))
    current = ReferenceList.objects.get(kind=K.IFSC)
    found = sources.ifsc(current)
    assert found.source_version == "v2.0.63" and found.published_on == date(2026, 11, 20)
    assert [r.ifsc for r in found.rows] == ["HDFC0001234", "AANB0000001"]
    current.source_version = "v2.0.63"
    assert sources.ifsc(current) is None  # same tag: nothing downloaded


def _http_error(code, location=None):
    import urllib.error
    from email.message import Message

    headers = Message()
    if location:
        headers["Location"] = location
    return urllib.error.HTTPError("https://example.invalid/", code, "", headers, None)


def test_a_rate_limited_ifsc_api_falls_back_to_the_release_redirect(monkeypatch):
    """#16: Render's shared IPs use up GitHub's 60 unauthenticated API calls an hour."""
    monkeypatch.undo()

    def api_refuses(url, accept="*/*"):
        if url == sources.IFSC_RELEASES:
            raise _http_error(403)
        return io.BytesIO(IFSC_CSV.encode())

    class Opener:
        def open(self, request, timeout=None):
            assert request.full_url == sources.IFSC_LATEST and request.get_method() == "HEAD"
            raise _http_error(302, "https://github.com/razorpay/ifsc/releases/tag/v2.0.64")

    monkeypatch.setattr(sources, "_open", api_refuses)
    monkeypatch.setattr(sources.urllib.request, "build_opener", lambda *handlers: Opener())
    found = sources.ifsc(ReferenceList.objects.get(kind=K.IFSC))
    assert found.source_version == "v2.0.64" and found.published_on is None
    assert found.source == "https://github.com/razorpay/ifsc/releases/download/v2.0.64/IFSC.csv"
    assert [r.ifsc for r in found.rows] == ["HDFC0001234", "AANB0000001"]


def test_other_ifsc_api_errors_are_not_hidden(monkeypatch):
    monkeypatch.undo()

    def api_fails(url, accept="*/*"):
        raise _http_error(500)

    monkeypatch.setattr(sources, "_open", api_fails)
    with pytest.raises(sources.urllib.error.HTTPError):
        sources.latest_ifsc_release()


def test_the_ofac_source_compares_the_downloads_hash(monkeypatch):
    monkeypatch.undo()
    sdn = b'36,"AEROCARIBBEAN AIRLINES",-0- ,"CUBA",-0- ,-0- \n'
    alt = b'36,12,"aka","AERO-CARIBBEAN",-0- \n'
    monkeypatch.setattr(sources, "fetch", lambda url: sdn if url == sources.SDN_URL else alt)
    found = sources.ofac(None)
    assert [(e.name, e.alias) for e in found.rows] == [("AEROCARIBBEAN AIRLINES", False), ("AERO-CARIBBEAN", True)]
    current = ReferenceList(kind=K.OFAC, source_version=found.source_version)
    assert sources.ofac(current) is None


# --- Import --------------------------------------------------------------------------------


def test_a_changed_source_becomes_the_new_version_and_the_old_rows_go(feeds, clock):
    old = ReferenceList.objects.get(kind=K.OFAC)
    feeds[K.OFAC] = release(K.OFAC, "sha-new", [Entry("1", "entity", "SDGT", "Orion Shadow Holdings")])
    assert reference.refresh(K.OFAC) == "imported OFAC SDN 2026-12-01"
    old.refresh_from_db()
    assert old.status == ReferenceList.Status.SUPERSEDED and not old.sanction_entries.exists()
    new = reference.current(K.OFAC)
    assert new.rows == 1 and new.sanction_entries.get().key == "holdings orion shadow"
    event = AuditEvent.objects.get(action="reference_list.imported")
    assert event.after["version"] == "OFAC SDN 2026-12-01" and event.before["version"] == old.label


def test_an_unchanged_source_only_moves_checked_at(feeds, clock):
    feeds[K.IFSC] = release(K.IFSC, "v-test", [])
    before = reference.current(K.IFSC)
    clock.advance(timedelta(hours=3))
    assert reference.refresh(K.IFSC).startswith("unchanged")
    after = reference.current(K.IFSC)
    assert after.pk == before.pk and after.checked_at > before.checked_at
    assert not AuditEvent.objects.filter(action__startswith="reference_list.").exists()


def test_a_failed_refresh_keeps_the_last_good_version_and_is_audited(feeds):
    kept = reference.current(K.IFSC)
    feeds[K.OFAC] = release(K.OFAC, "sha-new", [Entry("1", "entity", "SDGT", "Orion Shadow Holdings")])
    feeds[K.IFSC] = OSError("GitHub unreachable")
    result = reference.refresh_all()
    assert result.failed == {K.IFSC: "OSError: GitHub unreachable"}
    assert result.done[K.OFAC].startswith("imported")
    assert reference.current(K.IFSC) == kept and kept.ifsc_entries.exists()
    event = AuditEvent.objects.get(action="reference_list.refresh_failed")
    assert event.after == {"kind": "ifsc", "error": "OSError: GitHub unreachable", "kept": kept.label}


def test_an_import_that_breaks_half_way_changes_nothing(feeds):
    kept = reference.current(K.IFSC)

    def rows():
        yield sources.IfscRow("HDFC0009999", "HDFC Bank", "X", "Y", "Z", "")
        raise OSError("connection reset")

    feeds[K.IFSC] = release(K.IFSC, "v9", rows())
    assert K.IFSC in reference.refresh_all().failed
    assert reference.current(K.IFSC) == kept
    assert not IfscEntry.objects.filter(ifsc="HDFC0009999").exists()


def test_seed_imports_only_missing_lists_and_falls_back_to_the_repo_ofac_file(feeds):
    clear_lists(K.OFAC)
    feeds[K.OFAC] = OSError("Treasury unreachable")
    result = reference.seed()
    assert result.failed == {}
    assert result.done[K.OFAC].endswith("from the repo file") and result.done[K.IFSC].startswith("kept")
    ofac = reference.current(K.OFAC)
    assert ofac.source.startswith("repo:") and ofac.rows > 10_000
    assert SanctionEntry.objects.filter(list=ofac, name="BANCO NACIONAL DE CUBA").exists()


def test_seed_reports_a_list_it_could_not_get(feeds):
    clear_lists(K.IFSC)
    feeds[K.IFSC] = OSError("GitHub unreachable")
    assert reference.seed().failed == {K.IFSC: "OSError: GitHub unreachable"}
    assert reference.current(K.IFSC) is None


def test_the_command_refreshes_and_fails_loudly(feeds):
    feeds.update({K.OFAC: None, K.IFSC: None})
    out = StringIO()
    call_command("refresh_lists", stdout=out)
    assert "ofac: unchanged" in out.getvalue() and "ifsc: unchanged" in out.getvalue()
    feeds[K.IFSC] = ValueError("no IFSC.csv in the release")
    with pytest.raises(CommandError):
        call_command("refresh_lists", "ifsc", stdout=StringIO(), stderr=StringIO())
    with pytest.raises(CommandError, match="Unknown list"):
        call_command("refresh_lists", "nope")


# --- Daily job -----------------------------------------------------------------------------


def test_the_daily_job_refreshes_the_lists_first(feeds, fake_gmail):
    assert daily.STEPS[0][0] == "lists"
    feeds.update({K.OFAC: None, K.IFSC: release(K.IFSC, "v2", [sources.IfscRow(
        "HDFC0001234", "HDFC Bank", "PARK STREET", "JAIPUR", "RAJASTHAN", "")])})
    result = daily.run()
    assert result.ok and result.steps["lists"][K.IFSC] == "imported RBI IFSC v2 (2026-12-01)"


def test_a_failed_list_is_a_step_error_and_the_rest_still_run(feeds, fake_gmail):
    feeds.update({K.OFAC: OSError("down"), K.IFSC: None})
    result = daily.run()
    assert "lists" in result.errors and "ofac: OSError: down" in result.errors["lists"]
    assert "inbox" in result.steps


# --- Checks --------------------------------------------------------------------------------


def test_an_ifsc_on_the_list_passes_with_its_branch():
    vendor = make_vendor(**samples.india_company())
    result = results(vendor)["FORMAT_BANK_ID"]
    assert result.outcome == Outcome.PASS
    assert result.evidence["bank"] == "HDFC Bank" and result.evidence["branch"] == "PARK STREET"
    assert result.evidence["ifsc_list"] == "RBI IFSC v-test (2026-11-30)"


def test_an_ifsc_that_does_not_exist_is_a_fix():
    vendor = make_vendor(**samples.india_company(bank_id_value="HDFC0999999"))
    result = results(vendor)["FORMAT_BANK_ID"]
    assert result.outcome == Outcome.FIX and result.fields == ["bank_id_value"]
    assert "HDFC0999999" in result.vendor_message and "RBI" in result.vendor_message
    assert vendor.status == S.ACTION_NEEDED


def test_without_an_ifsc_list_a_well_formed_ifsc_passes_noted():
    clear_lists(K.IFSC)
    result = results(make_vendor(**samples.india_company(bank_id_value="HDFC0999999")))["FORMAT_BANK_ID"]
    assert result.outcome == Outcome.PASS and result.evidence["ifsc_list"] is None
    assert "no list imported" in result.internal_note


def test_a_run_reads_the_versions_pinned_when_it_started():
    pinned = reference.snapshot()
    install_ifsc({})  # a new, empty version arrives mid-run
    assert pinned.ifsc("HDFC0001234") is None  # the pinned version's rows went with it
    assert pinned.label(K.IFSC) == "RBI IFSC v-test (2026-11-30)"


def account(number):
    return {"account_number": number, "account_number_confirm": number}


def test_the_same_account_at_another_branch_of_the_same_bank_is_a_duplicate():
    first = make_vendor(**india(1, **account("501009990"), bank_id_value="HDFC0001234"))
    assert first.status == S.APPROVED
    copy = make_vendor(**india(2, **account("00501009990"), bank_id_value="HDFC0000001"))  # leading zeros
    result = results(copy)["RISK_DUPLICATE_BANK"]
    assert result.outcome == Outcome.REJECT and copy.status == S.REJECTED
    assert result.evidence["bank"] == "HDFC"
    assert result.evidence["other_bank_details"] == [f"{first.reference}: IFSC HDFC0001234, account 501009990"]


def test_the_same_number_at_another_bank_is_not_a_duplicate():
    make_vendor(**india(1, **account("501009990"), bank_id_value="HDFC0001234"))
    other = make_vendor(**india(2, **account("501009990"), bank_id_value="ICIC0001234"))
    assert results(other)["RISK_DUPLICATE_BANK"].outcome == Outcome.PASS


def test_a_rejected_vendors_account_at_another_branch_is_reviewed():
    rejected = make_vendor(S.REJECTED, **india(1, **account("501007770"), bank_id_value="HDFC0001234"))
    assert rejected.status == S.REJECTED
    again = make_vendor(invited_later=True, **india(2, **account("501007770"), bank_id_value="HDFC0001000"))
    result = results(again)["RISK_PREVIOUSLY_REJECTED"]
    assert result.outcome == Outcome.REVIEW and result.evidence["bank"] == "HDFC"


# --- Pages ---------------------------------------------------------------------------------


def test_the_review_page_shows_the_ifscs_bank_and_branch(reviewer_client):
    vendor = make_vendor(**samples.india_company(account_holder_name="Rahul Sharma"))  # CROSS_HOLDER_NAME: review
    assert vendor.status == S.UNDER_REVIEW
    page = reviewer_client.get(reverse("review_detail", args=[vendor.reference])).content.decode()
    assert "HDFC Bank, PARK STREET, JAIPUR, RAJASTHAN" in page and "MICR 302240007" in page
    assert "RBI IFSC v-test (2026-11-30)" in page


def test_analytics_shows_each_list_and_warns_when_overdue(reviewer_client, clock):
    page = reviewer_client.get(reverse("analytics")).content.decode()
    assert "Reference lists" in page and "RBI IFSC" in page and "OFAC SDN" in page
    assert "Overdue" not in page
    clock.advance(timedelta(days=3))
    clear_lists(K.OFAC)
    page = reviewer_client.get(reverse("analytics")).content.decode()
    assert "Overdue" in page and "Missing" in page
    status = {s.kind: s for s in reference.status()}
    assert status[K.IFSC].overdue and status[K.OFAC].version is None
