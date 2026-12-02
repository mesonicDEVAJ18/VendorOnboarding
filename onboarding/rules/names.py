"""Company and account-holder name matching (stage 3, edge case 2).

Normalising ignores case, punctuation and legal suffixes, so the bank's
"ACME TECHNOLOGIES PRIVATE LIMITED" matches the form's "Acme Technologies Pvt Ltd", and a
fixed abbreviation list writes out "Tech", "Intl", "Mfg"… (issue #89). It does not ignore words
that change who the entity is: "Rahul Sharma" never matches "Acme Technologies".
"""

import re
import unicodedata

# Legal-form words, dropped from the end of a name (as many as there are).
LEGAL_SUFFIXES = frozenset({
    "private", "pvt", "pvtltd", "limited", "ltd", "llp", "inc", "incorporated", "corporation", "corp",
    "company", "co", "plc", "llc", "gmbh", "ag", "sa", "sas", "bv", "nv", "pte", "pty", "opc", "lp",
})
# Honorifics and trade prefixes, dropped from the start.
PREFIXES = frozenset({"m/s", "ms", "messrs", "the"})


def normalise(name: str) -> str:
    """'M/s. Acme Technologies Pvt. Ltd.' -> 'acme technologies'."""
    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    text = text.replace("&", " and ")
    tokens = [t for t in re.split(r"[^a-z0-9/]+", text) if t]
    tokens = [t.replace("/", "") if t != "m/s" else t for t in tokens]
    while tokens and tokens[0] in PREFIXES:
        tokens.pop(0)
    while tokens and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


# Business-name abbreviations, each word written out the one way (issue #89). A fixed list, never
# fuzzy matching: "Acme Tech" is "Acme Technologies", "Acne Technologies" is not. Source: the short
# forms Indian banks print on account names (cheques, bank letters), checked 2026-12.
ABBREVIATIONS = {
    "tech": "technologies", "techs": "technologies", "technology": "technologies",
    "intl": "international",
    "mfg": "manufacturing", "mfrs": "manufacturers", "mfr": "manufacturer",
    "engg": "engineering", "engrs": "engineers",
    "ind": "industries", "inds": "industries", "indus": "industries", "industry": "industries",
    "corp": "corporation",
    "svc": "services", "svcs": "services", "serv": "services",
    "sys": "systems", "soln": "solutions", "solns": "solutions",
    "mgmt": "management", "mktg": "marketing", "natl": "national", "pharma": "pharmaceuticals",
    "bros": "brothers", "assoc": "associates", "ent": "enterprises", "ents": "enterprises",
    "govt": "government",
}


def canonical(name: str) -> str:
    """``normalise()``, then each abbreviation written out: 'Acme Tech Pvt Ltd' -> 'acme technologies'.

    Only for comparing two names (``names_match``). Sanctions keys keep ``normalise()`` alone, so
    the keys stored with each OFAC version stay valid.
    """
    return " ".join(ABBREVIATIONS.get(t, t) for t in normalise(name).split())


def names_match(a: str, b: str) -> bool:
    """Equal after normalising and writing out abbreviations (case, punctuation, M/s, legal
    suffixes and the fixed abbreviation list ignored)."""
    na, nb = canonical(a), canonical(b)
    return bool(na) and na == nb
