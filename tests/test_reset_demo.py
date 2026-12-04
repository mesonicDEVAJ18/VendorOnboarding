"""manage.py reset_demo: every vendor and its records go, team and reference lists stay, fixtures come back."""

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from onboarding import demo_reset, fixture_vendors
from onboarding.audit import record
from onboarding.models import AuditEvent, ReferenceList, Vendor

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def loads(monkeypatch):
    """Record fixture loads instead of running the 11 fixture vendors (AGENTS.md: tests never call load())."""
    calls = []

    def load(**kw):
        calls.append(kw)
        Vendor.objects.create(invited_email="fixture@vendor.example", name="Fixture")
        return [type("Row", (), {"created": True})()]

    monkeypatch.setattr(fixture_vendors, "load", load)
    return calls


def test_reset_clears_vendors_keeps_team_and_lists(vendor, team_admin, loads, capsys):
    record("vendor.invited", target=vendor)
    lists = ReferenceList.objects.count()
    assert lists  # conftest installs the small test lists

    call_command("reset_demo", "--yes")

    assert loads == [{}]
    [fresh] = Vendor.objects.all()
    assert fresh.reference == "VND-0001"  # numbering restarts
    assert ReferenceList.objects.count() == lists
    team_admin.refresh_from_db()  # still there
    assert list(AuditEvent.objects.values_list("action", flat=True)) == ["demo.reset"]
    assert AuditEvent.objects.get().after["cleared"]["Vendor"] == 1
    assert "loaded 1 fixture vendors" in capsys.readouterr().out


def test_reset_needs_yes_without_a_terminal(vendor, loads, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    with pytest.raises(CommandError, match="--yes"):
        call_command("reset_demo")
    assert Vendor.objects.get() == vendor and not loads


def test_reference_tables_are_never_cleared():
    assert {m.__name__ for m in demo_reset.tables()}.isdisjoint(demo_reset.KEEP)
