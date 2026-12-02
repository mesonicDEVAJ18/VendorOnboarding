"""Fictional vendor details with valid-format IDs, for tests, fixture vendors and the demo.

Every ID passes its format check (PAN pattern, GSTIN check digit, IFSC, IBAN mod-97)
but belongs to no real business. IFSCs are real branches (the RBI list, #88), because
FORMAT_BANK_ID looks them up; the accounts at them are made up.
"""

from datetime import date, timedelta

from .rules.validators import gstin_check_char

# GSTIN = state code 27 (Maharashtra) + PAN + entity 1 + Z + check digit.
ACME_PAN = "AAACA1234F"
ACME_GSTIN = "27AAACA1234F1ZA"
OTHER_PAN = "AAACA1234G"  # valid, but not the PAN inside ACME_GSTIN (edge case 1)

# Real branches from the RBI IFSC list (Razorpay release v2.0.62): code → (bank, branch, city, state, MICR).
# Tests install exactly these as their IFSC list; any IFSC a sample uses must be here.
IFSC_BRANCHES = {
    "HDFC0001234": ("HDFC Bank", "PARK STREET", "JAIPUR", "RAJASTHAN", "302240007"),
    "HDFC0000001": ("HDFC Bank", "TULSIANI CHMBRS - NARIMAN PT", "GREATER MUMBAI", "MAHARASHTRA", "400240003"),
    "ICIC0001234": ("ICICI Bank", "JUHU TARA ROAD", "GREATER BOMBAY", "MAHARASHTRA", "400229158"),
    "SBIN0000300": ("State Bank of India", "MUMBAI MAIN", "GREATER BOMBAY", "MAHARASHTRA", "400002010"),
    "HDFC0001000": ("HDFC Bank", "MODEL TOWN III", "NEW DELHI", "DELHI", "110240136"),
    "HDFC0001001": ("HDFC Bank", "INDERPURI", "NEW DELHI", "DELHI", "110240130"),
    "HDFC0001002": ("HDFC Bank", "SECTOR TEN A - GURGAON", "GURGAON", "HARYANA", "110240139"),
    "HDFC0001003": ("HDFC Bank", "BALI NAGAR", "NEW DELHI", "DELHI", "110240137"),
    "HDFC0001004": ("HDFC Bank", "THANJAVUR", "THANJAVUR", "TAMIL NADU", "613240002"),
    "HDFC0001005": ("HDFC Bank", "PUDUKOTTAI", "THOOTHKUDI", "TAMIL NADU", "622240002"),
    "HDFC0001006": ("HDFC Bank", "DHARMAPURI", "DHARMAPURI", "TAMIL NADU", "636240102"),
    "HDFC0001007": ("HDFC Bank", "BHATAR", "SURAT", "GUJARAT", "395240008"),
    "HDFC0001008": ("HDFC Bank", "CITYLIGHT", "SURAT", "GUJARAT", "395240012"),
    "HDFC0001009": ("HDFC Bank", "DHANTOLI - NAGPUR", "NAGPUR", "MAHARASHTRA", "440240004"),
    "HDFC0001012": ("HDFC Bank", "SRIKAKULAM", "KRISHNA", "ANDHRA PRADESH", "532240002"),
    "HDFC0001013": ("HDFC Bank", "PRODDATTUR", "CUDDAPAH", "ANDHRA PRADESH", "516240102"),
    "HDFC0001014": ("HDFC Bank", "MAHABUBNAGAR", "MEHBOOBNAGAR", "ANDHRA PRADESH", "509240002"),
    "HDFC0001015": ("HDFC Bank", "DALHOUSIE", "KOLKATA", "WEST BENGAL", "700240038"),
    "HDFC0001016": ("HDFC Bank", "NANDED", "JALGAON", "MAHARASHTRA", "431240102"),
    "HDFC0001017": ("HDFC Bank", "YAVATMAL", "YAVATMAL", "MAHARASHTRA", "445240002"),
    "HDFC0001019": ("HDFC Bank", "JOGESHWARI EAST CAVES ROAD", "GREATER BOMBAY", "MAHARASHTRA", "400240104"),
    "HDFC0001020": ("HDFC Bank", "NAIGAON WEST BRANCH", "GREATER MUMBAI", "MAHARASHTRA", "400240149"),
    "HDFC0001021": ("HDFC Bank", "MIYAPUR HYDERABAD", "HYDERABAD URBAN", "ANDHRA PRADESH", "500240028"),
    "HDFC0001022": ("HDFC Bank", "MALKAJGIRI HYDERABAD", "RANGA REDDY", "ANDHRA PRADESH", "500240030"),
    "HDFC0001023": ("HDFC Bank", "ONGOLE ANDHRA PRADESH", "PRAKASAM", "ANDHRA PRADESH", "523240002"),
    "HDFC0001024": ("HDFC Bank", "BHAYANDER WEST", "THANE", "MAHARASHTRA", "400240112"),
}
# The branches india_ids() hands out, one per fictional vendor (wrapping round).
VENDOR_BRANCHES = tuple(code for code in IFSC_BRANCHES if code.startswith("HDFC00010"))


def india_company(**overrides) -> dict:
    """A clean Indian private limited company: every stage 0–4 check passes."""
    values = {
        "legal_name": "Acme Technologies Pvt Ltd",
        "trade_name": "Acme",
        "entity_type": "company",
        "country": "IN",
        "state_region": "Maharashtra",
        "address": "12 Lake Road, Powai, Mumbai",
        "postal_code": "400076",
        "registration_number": "U72900MH2015PTC123456",
        "contact_name": "Riya Mehta",
        "phone": "+91 98765 43210",
        "contact_email": "",  # always the invited address; filled in by the caller
        "tax_ids": [{"type": "PAN", "value": ACME_PAN}, {"type": "GSTIN", "value": ACME_GSTIN}],
        "gst_registered": True,
        "gst_declaration": False,
        "bank_country": "IN",
        "account_holder_name": "ACME TECHNOLOGIES PRIVATE LIMITED",
        "currency": "INR",
        "account_number": "50100123456789",
        "account_number_confirm": "50100123456789",
        "bank_id_type": "ifsc",
        "bank_id_value": "HDFC0001234",
        "insurance_expiry": None,
        "trc_expiry": None,
    }
    values.update(overrides)
    return values


def german_gmbh(**overrides) -> dict:
    """A clean company under the generic pack (IBAN + SWIFT + TRC)."""
    values = india_company(
        legal_name="Beispiel Software GmbH", trade_name="", country="DE", state_region="Berlin",
        address="Musterstrasse 1, 10115 Berlin", postal_code="10115", registration_number="HRB 123456",
        phone="+49 30 1234567", tax_ids=[{"type": "TAX_ID", "value": "DE123456789"}],
        bank_country="DE", account_holder_name="Beispiel Software GmbH", currency="EUR",
        account_number="DE89370400440532013000", account_number_confirm="DE89370400440532013000",
        bank_id_type="swift", bank_id_value="DEUTDEFF", trc_expiry=date.today() + timedelta(days=300),
    )
    values.update(overrides)
    return values


INDIA_DOCUMENTS = ("PAN_acme.pdf", "GST_acme.pdf", "BANK_acme_cheque.pdf")
GENERIC_DOCUMENTS = ("TRC_beispiel.pdf", "BANK_beispiel_letter.pdf")


PAN_LETTER = {"company": "C", "individual": "P", "sole_proprietor": "P", "llp_partnership": "F"}


def india_ids(n: int, *, initial="A", entity_type="company", state_code="27") -> dict:
    """Distinct, valid-format IDs and contact details for the n-th fictional Indian vendor.

    ``initial`` is the first letter of the vendor's legal name: a company's PAN carries it as
    its 5th character (CROSS_PAN_NAME).
    """
    letters = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    pan = f"AA{letters[n % 24]}{PAN_LETTER.get(entity_type, 'C')}{initial.upper()}{1000 + n:04d}{letters[(n * 3) % 24]}"
    gstin = f"{state_code}{pan}1Z"
    gstin += gstin_check_char(gstin)
    account = f"{50100000000000 + n * 7919}"
    return {
        "tax_ids": [{"type": "PAN", "value": pan}, {"type": "GSTIN", "value": gstin}],
        "account_number": account,
        "account_number_confirm": account,
        "bank_id_value": VENDOR_BRANCHES[n % len(VENDOR_BRANCHES)],
        # Each vendor's own contact details: shared ones are RISK_SHARED_CONTACT.
        "phone": f"+91 98765 4{n:04d}",
        "address": f"{n} Lake Road, Powai, Mumbai",
    }
