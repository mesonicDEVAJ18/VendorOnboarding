"""Fixed small reference lists for tests (#88): never the network, never the shipped files.

``conftest`` installs ``install_lists()`` for every test with database access, so the
pipeline always runs against known versions. A test that needs other entries calls
``install_lists(...)`` again (it replaces the versions) or ``clear_lists()``.
"""

from datetime import date

from onboarding import samples
from onboarding.models import IfscEntry, ReferenceList, SanctionEntry
from onboarding.rules import sanctions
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


def install_lists(*, ofac=OFAC, ifsc=None):
    return {
        K.OFAC: install_sanctions(K.OFAC, ofac),
        K.IFSC: install_ifsc(ifsc),
    }
