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


PAN_LETTER = {"company": "C", "individual": "P", "sole_proprietor": "P", "llp_partnership": "F", "trust": "T",
              "huf": "H", "aop": "A", "boi": "B", "government": "G", "local_authority": "L", "ajp": "J"}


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


# --- Sample documents (epic #84) ------------------------------------------------------------
# Fictional documents with a real PDF text layer, built from a vendor's form values, so the
# document checks read what a real certificate prints. Never real people or businesses.

CONSTITUTION = {"company": "Private Limited Company", "llp_partnership": "Limited Liability Partnership",
                "sole_proprietor": "Proprietorship", "individual": "Proprietorship", "trust": "Trust",
                "huf": "Hindu Undivided Family", "aop": "Society/ Club/ Trust/ AOP", "government": "Government Department",
                "local_authority": "Local Authority", "ajp": "Statutory Body", "other": "Others"}


def _pdf_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace("(", r"\(").replace(")", r"\)")


def pdf_document(lines, *, producer="Vendor Onboarding samples", creator="Vendor Onboarding samples") -> bytes:
    """A one-page PDF whose text layer is ``lines`` (Helvetica 11 pt). No dependency needed."""
    content = "BT /F1 11 Tf 14 TL 50 790 Td " + " ".join(f"({_pdf_text(line)}) Tj T*" for line in lines) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> "
        "/Contents 5 0 R >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        f"<< /Length {len(content.encode('latin-1'))} >>\nstream\n{content}\nendstream",
        f"<< /Producer ({_pdf_text(producer)}) /Creator ({_pdf_text(creator)}) "
        "/CreationDate (D:20260101090000+05'30') /ModDate (D:20260101090000+05'30') >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info 6 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def _tax(values, kind) -> str:
    return next((t["value"] for t in values.get("tax_ids", []) if t.get("type") == kind), "")


def _day(value) -> str:
    return value.strftime("%d/%m/%Y") if value else ""


def document_lines(doc_type: str, values: dict) -> list[str]:
    """What a fictional ``doc_type`` document for ``values`` prints, line by line."""
    legal = values.get("legal_name", "")
    if doc_type == "PAN":
        return ["INCOME TAX DEPARTMENT", "GOVT. OF INDIA", "Permanent Account Number Card",
                f"Permanent Account Number: {_tax(values, 'PAN')}", f"Name: {legal.upper()}",
                "Date of Incorporation/Formation: 15/06/2015"]
    if doc_type == "GST":
        state = values.get("state_region", "")
        return ["Government of India", "Form GST REG-06", "[See Rule 10(1)]", "Registration Certificate",
                f"Registration Number: {_tax(values, 'GSTIN')}", f"1. Legal Name: {legal}",
                f"2. Trade Name, if any: {values.get('trade_name', '')}",
                f"3. Constitution of Business: {CONSTITUTION.get(values.get('entity_type', ''), 'Others')}",
                f"4. Address of Principal Place of Business: {values.get('address', '')}, {state}, "
                f"{values.get('postal_code', '')}",
                "5. Date of Liability: 01/07/2017", "6. Type of Registration: Regular"]
    if doc_type == "BANK" and values.get("bank_id_type") == "ifsc":
        ifsc = values.get("bank_id_value", "")
        bank, branch, _city, _state, micr = IFSC_BRANCHES.get(ifsc, ("Bank", "Branch", "", "", ""))
        return [bank, f"Branch: {branch}", f"IFSC: {ifsc}", f"MICR: {micr}",
                f"A/C No: {values.get('account_number', '')}",
                f"Account Holder: {values.get('account_holder_name', '')}", "CANCELLED"]
    if doc_type == "BANK":
        iban = values.get("account_number", "")
        return ["Bank confirmation letter", "We confirm the following account held with us.",
                f"Account Holder: {values.get('account_holder_name', '')}",
                f"IBAN: {' '.join(iban[i:i + 4] for i in range(0, len(iban), 4))}",
                f"SWIFT/BIC: {values.get('bank_id_value', '')}"]
    if doc_type == "TRC":
        from django_countries import countries  # noqa: PLC0415

        return ["Tax Residency Certificate", "Certificate of residence for tax purposes",
                f"Name: {legal}", f"Country of residence: {dict(countries).get(values.get('country', ''), '')}",
                f"Tax ID: {_tax(values, 'TAX_ID')}", f"Valid until: {_day(values.get('trc_expiry'))}"]
    if doc_type == "INSURANCE":
        return ["Certificate of Insurance", "Commercial General Liability", "Policy No: CGL/2026/004512",
                f"Insured: {legal}", f"Period of Insurance: From 01/01/2026 To {_day(values.get('insurance_expiry'))}"]
    if doc_type == "MSME":
        return ["Government of India", "Ministry of Micro, Small and Medium Enterprises",
                "Udyam Registration Certificate", "Udyam Registration Number: UDYAM-MH-27-0001234",
                f"Name of Enterprise: {legal.upper()}", "Type of Enterprise: Micro"]
    return [f"Document: {doc_type}"]


def document_files(values: dict, names, *, tag: str = "") -> dict[str, bytes]:
    """{file name: PDF bytes} for ``names``, typed by the word in each name (PAN_acme.pdf → PAN).

    ``tag`` adds a reference line, so two vendors' files never share a SHA-256."""
    from .intake import classify  # noqa: PLC0415 (intake imports the pipeline)

    files = {}
    for name in names:
        lines = document_lines(classify(name), values)
        files[name] = pdf_document([*lines, f"Reference: {tag or name}"])
    return files
