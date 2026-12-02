"""Issue 6.3: the translation catalogues are complete, well-formed and compiled.

Each vendor language has locale/<code>/LC_MESSAGES/django.po (committed) and its compiled
django.mo (also committed: Render's build has no gettext). Regenerate with
``manage.py makemessages -l hi -l ta -l de --ignore=.venv --ignore=tests`` then
``manage.py compilemessages --ignore=.venv``.
"""

import ast
import gettext
import re
from pathlib import Path

import pytest
from django.conf import settings

LOCALE = Path(settings.BASE_DIR) / "locale"
VENDOR_LANGUAGES = [code for code, _ in settings.LANGUAGES if code != settings.LANGUAGE_CODE]
PLACEHOLDER = re.compile(r"%\(\w+\)s")


def parse_po(path):
    """Entries as dicts: msgid, msgid_plural, msgstr (or msgstr[n]) and flags. Header excluded."""
    entries, current, key = [], None, None

    def flush():
        if current and current.get("msgid"):
            entries.append(current)

    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            flush()
            current, key = None, None
            continue
        current = current if current is not None else {"flags": set()}
        if line.startswith("#,"):
            current["flags"].update(flag.strip() for flag in line[2:].split(","))
        elif line.startswith("#"):
            continue
        elif line.startswith('"'):
            current[key] += ast.literal_eval(line)
        else:
            key, _, value = line.partition(" ")
            current[key] = ast.literal_eval(value)
    flush()
    return entries


def catalogue(code):
    return parse_po(LOCALE / code / "LC_MESSAGES" / "django.po")


def translations(entry):
    if "msgid_plural" in entry:
        return [(entry["msgid"], entry["msgstr[0]"]), (entry["msgid_plural"], entry["msgstr[1]"])]
    return [(entry["msgid"], entry["msgstr"])]


def test_every_vendor_language_has_a_catalogue():
    assert VENDOR_LANGUAGES == ["hi", "ta", "de"]
    for code in VENDOR_LANGUAGES:
        assert (LOCALE / code / "LC_MESSAGES" / "django.po").exists()
        assert (LOCALE / code / "LC_MESSAGES" / "django.mo").exists()


def test_catalogues_hold_the_same_strings():
    ids = {code: {(e["msgid"], e.get("msgid_plural")) for e in catalogue(code)} for code in VENDOR_LANGUAGES}
    assert len(ids["hi"]) > 300
    assert ids["hi"] == ids["ta"] == ids["de"]


@pytest.mark.parametrize("code", VENDOR_LANGUAGES)
def test_every_entry_is_translated_and_none_is_fuzzy(code):
    for entry in catalogue(code):
        assert "fuzzy" not in entry["flags"], entry["msgid"]
        for _, text in translations(entry):
            assert text.strip(), f"{code}: untranslated {entry['msgid']!r}"


@pytest.mark.parametrize("code", VENDOR_LANGUAGES)
def test_placeholders_and_markup_survive_translation(code):
    for entry in catalogue(code):
        pairs = translations(entry)
        for index, (source, text) in enumerate(pairs):
            expected = set(PLACEHOLDER.findall(source))
            found = set(PLACEHOLDER.findall(text))
            if index == 0 and len(pairs) == 2:
                # A singular may spell out "1" instead of %(n)s, but nothing else may go.
                assert expected - {"%(n)s"} <= found <= set(PLACEHOLDER.findall(pairs[1][0])), (code, source)
            else:
                assert found == expected, (code, source, text)
            for tag in ("<span", "</span>", "<strong", "</strong>"):
                assert source.count(tag) == text.count(tag), (code, source)


@pytest.mark.parametrize("code", VENDOR_LANGUAGES)
def test_identifiers_and_file_name_words_stay_in_english_letters(code):
    for entry in catalogue(code):
        for source, text in translations(entry):
            for word in re.findall(r"\b(?:PAN|GSTIN|GST|IFSC|IBAN|BANK|MSME|INSURANCE|TRC)\b|\w+[_-]acme\.pdf", source):
                assert word in text, (code, word, source)


@pytest.mark.parametrize("code", VENDOR_LANGUAGES)
def test_compiled_catalogue_matches_the_po(code):
    """A stale .mo would serve old text: every .po entry must come back from the .mo as written."""
    with open(LOCALE / code / "LC_MESSAGES" / "django.mo", "rb") as handle:
        compiled = gettext.GNUTranslations(handle)
    for entry in catalogue(code):
        if "msgid_plural" in entry:
            assert compiled.ngettext(entry["msgid"], entry["msgid_plural"], 1) == entry["msgstr[0]"]
            assert compiled.ngettext(entry["msgid"], entry["msgid_plural"], 5) == entry["msgstr[1]"]
        else:
            assert compiled.gettext(entry["msgid"]) == entry["msgstr"], entry["msgid"]


def test_team_templates_are_never_translated():
    """The team UI is always English (invariant 11): no translate tags under templates/team/."""
    for path in (Path(settings.BASE_DIR) / "templates" / "team").rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"{%\s*(trans|translate|blocktrans|blocktranslate)\b", text), path.name


# --- Country names (issue 7.4) ---------------------------------------------------------------


@pytest.mark.parametrize("code", VENDOR_LANGUAGES)
def test_every_country_the_form_offers_is_translated(code):
    from django.utils import translation
    from django_countries import countries

    from onboarding.countries import NAMES

    assert set(NAMES) == {c.code for c in countries}  # countries.py is current (manage.py country_names)
    msgstrs = {entry["msgid"]: entry.get("msgstr") for entry in catalogue(code)}
    for country, name in NAMES.items():
        assert msgstrs.get(name), (code, country, name)
        if code != "de":  # German spells some names as English does (Afghanistan)
            assert msgstrs[name] != name, (code, country, name)
    with translation.override(code):
        shown = dict(countries)
    assert shown["IN"] == {"hi": "भारत", "ta": "இந்தியா", "de": "Indien"}[code]
    assert shown["DE"] == {"hi": "जर्मनी", "ta": "ஜெர்மனி", "de": "Deutschland"}[code]


def test_the_vendor_form_lists_countries_in_the_vendor_language():
    from django.utils import translation

    from onboarding.vendor_forms import VendorForm

    with translation.override("ta"):
        choices = dict(VendorForm().fields["country"].choices)
        bank = dict(VendorForm().fields["bank_country"].choices)
    assert choices["IN"] == "இந்தியா" and bank["GB"] == "யுனைடெட் கிங்டம்"


@pytest.mark.parametrize("code, foreign", [("hi", r"[஀-௿]"), ("ta", r"[ऀ-ॿ]")])
def test_a_catalogue_never_mixes_in_the_other_script(code, foreign):
    """Hindi has no Tamil letters and Tamil no Devanagari (a slip when writing translations)."""
    for entry in catalogue(code):
        for _source, text in translations(entry):
            assert not re.search(foreign, text), (code, text)
