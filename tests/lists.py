"""Fixed small reference lists for tests (#88): never the network, never the shipped files.

``conftest`` installs ``install_lists()`` for every test with database access, so the
pipeline always runs against known versions. A test that needs other entries calls
``install_lists(...)`` again (it replaces the versions) or ``clear_lists()``.
"""

from datetime import date

from onboarding import samples
from onboarding.models import GstinEntry, IfscEntry, ReferenceList, SanctionEntry
from onboarding.rules import gst_registry, sanctions
from onboarding.rules.sanctions import Entry

K = ReferenceList.Kind
LIST_DATE = date(2026, 11, 30)
IFSC_TAG = "v-test"

OFAC = [
    Entry("9001", "entity", "SDGT", "ZEPHYR NORTHWIND TRADING CO., LTD."),
    Entry("9001", "entity", "SDGT", "ZEPHYR TRADERS", alias=True),
    Entry("9002", "individual", "IRAN", "KOVALENKO, Dmitri Arkadyevich"),
    Entry("9003", "entity", "CUBA", "ACME"),  # 4 letters: too short to screen
]


def clear_lists(*kinds):
    """Remove the versions of ``kinds`` (default all): checks then see no list."""
    found = ReferenceList.objects.filter(kind__in=kinds or K.values)
    IfscEntry.objects.filter(list__in=found).delete()
    SanctionEntry.objects.filter(list__in=found).delete()
    GstinEntry.objects.filter(list__in=found).delete()
    found.delete()


def _version(kind, version, published_on, rows):
    clear_lists(kind)
    return ReferenceList.objects.create(kind=kind, source="tests", source_version=version,
                                        published_on=published_on, rows=rows)


def install_ifsc(branches=None, *, tag=IFSC_TAG, published_on=LIST_DATE):
    branches = samples.IFSC_BRANCHES if branches is None else branches
    version = _version(K.IFSC, tag, published_on, len(branches))
    IfscEntry.objects.bulk_create([
        IfscEntry(list=version, ifsc=code, bank=bank, branch=branch, city=city, state=state, micr=micr)
        for code, (bank, branch, city, state, micr) in branches.items()
    ])
    return version


def install_sanctions(kind, entries, *, published_on=LIST_DATE):
    version = _version(kind, f"sha-{kind}-{published_on}", published_on, len(entries))
    SanctionEntry.objects.bulk_create([
        SanctionEntry(list=version, ent_num=e.ent_num, type=e.type, program=e.program, name=e.name,
                      alias=e.alias, key=sanctions.key(e.name))
        for e in entries
    ])
    return version


def gst_entry(values, *, status=gst_registry.ACTIVE, legal_name=None, trade_name=None):
    """A registry row for the GSTIN in form ``values`` (e.g. samples.india_company()), under the
    form's names unless given."""
    gstin = next(t["value"] for t in values["tax_ids"] if t["type"] == "GSTIN")
    return gst_registry.Entry(gstin, values["legal_name"] if legal_name is None else legal_name,
                              values.get("trade_name", "") if trade_name is None else trade_name,
                              gst_registry.state_name(gstin), status, date(2019, 4, 1))


def registry_entries(form_values):
    """The rows of the committed registry file (rules/data/gst_registry.csv) for these forms' GSTINs."""
    wanted = {t["value"] for values in form_values for t in values["tax_ids"] if t["type"] == "GSTIN"}
    return [e for e in gst_registry.read()[0] if e.gstin in wanted]


def install_gst(entries=None, *, published_on=LIST_DATE):
    """The simulated GST registry (#99), not installed by default: Acme unless ``entries`` given."""
    entries = [gst_entry(samples.india_company())] if entries is None else entries
    version = _version(K.GST, f"sha-gst-{published_on}", published_on, len(entries))
    GstinEntry.objects.bulk_create([
        GstinEntry(list=version, gstin=e.gstin, legal_name=e.legal_name, trade_name=e.trade_name, state=e.state,
                   status=e.status, registered_on=e.registered_on)
        for e in entries
    ])
    return version


def install_lists(*, ofac=OFAC, ifsc=None):
    return {
        K.OFAC: install_sanctions(K.OFAC, ofac),
        K.IFSC: install_ifsc(ifsc),
    }
