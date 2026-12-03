"""Sample data to try the app by hand (the home page's "Download sample data").

    name, data = sample_pack.build()     # ("vendor-sample-data-0412.zip", zip bytes)

A zip with README.txt (the steps and the values to type on the form) and two folders of
fictional PDFs that look like the real thing (``sample_docs``: a PAN card, a GST REG-06
certificate, a cancelled cheque, each marked SPECIMEN) with a real text layer, so the
document checks read them:

- ``happy/``: a clean Indian company; every check passes → Approved.
- ``edge1_pan_mismatch/``: the PAN declared and printed on the PAN card is not the PAN inside
  the GSTIN (edge case 1) → Under review, for the review queue.

Every download gets its own IDs, phone and address (``samples.india_ids(n)`` with a random n
the fixture vendors don't use, 1–16), so two people trying it don't reject each other as
duplicates in stage 5. Nothing is stored.
"""

import io
import secrets
import zipfile

from . import sample_docs, samples

FIRST_N = 100  # fixture vendors use 1–16
LAST_N = 8997  # india_ids keeps the PAN's 4 digits up to n = 8999; edge 1 uses n + 2


def _values(n: int, *, legal_name: str, initial: str, holder: str, trade_name: str, pan_from: int | None = None) -> dict:
    ids = samples.india_ids(n, initial=initial)
    if pan_from is not None:  # edge 1: declare (and print) a valid PAN that isn't the one inside the GSTIN
        pan = samples.india_ids(pan_from, initial=initial)["tax_ids"][0]
        ids["tax_ids"] = [pan, ids["tax_ids"][1]]
    return samples.india_company(legal_name=legal_name, trade_name=trade_name, account_holder_name=holder,
                                 **ids)


def scenarios(n: int) -> list[tuple[str, str, str, dict]]:
    """(folder, title, expected result, form values) for each scenario of download n."""
    other = n + 1  # edge 1 uses n + 1 (GSTIN) and n + 2 (PAN)
    return [
        ("happy", "Happy path", "Every stage passes. Status: Approved, and the approval email arrives.",
         _values(n, legal_name="Sample Traders Pvt Ltd", trade_name="Sample Traders", initial="S",
                 holder="SAMPLE TRADERS PRIVATE LIMITED")),
        ("edge1_pan_mismatch", "Edge case 1: PAN not inside the GSTIN",
         "Stage 3 (CROSS_PAN_GSTIN) and stage 4 (DOC_CROSS_MATCH) flag it. Status: Under review; "
         "the reviewer sees the declared and embedded PAN side by side.",
         _values(other, legal_name="Kestrel Supplies Pvt Ltd", trade_name="Kestrel", initial="K",
                 holder="KESTREL SUPPLIES PRIVATE LIMITED", pan_from=other + 1)),
    ]


def _tax(values: dict, kind: str) -> str:
    return next(t["value"] for t in values["tax_ids"] if t["type"] == kind)


def form_lines(values: dict) -> list[str]:
    """The form's fields and what to type in each."""
    rows = [
        ("Legal name", values["legal_name"]),
        ("Trade name", values["trade_name"]),
        ("Entity type", "Company"),
        ("Country of registration", "India"),
        ("State", values["state_region"]),
        ("Address", values["address"]),
        ("Postal code", values["postal_code"]),
        ("Company registration number", values["registration_number"]),
        ("Contact name", values["contact_name"]),
        ("Phone", values["phone"]),
        ("PAN", _tax(values, "PAN")),
        ("GSTIN", _tax(values, "GSTIN")),
        ("Bank country", "India"),
        ("Account holder name", values["account_holder_name"]),
        ("Currency", values["currency"]),
        ("Account number (both boxes)", values["account_number"]),
        ("Bank identifier", f"IFSC {values['bank_id_value']}"),
    ]
    width = max(len(label) for label, _ in rows)
    return [f"  {label.ljust(width)}  {value}" for label, value in rows]


def readme(n: int) -> str:
    lines = [
        "Vendor Onboarding: sample data",
        "==============================",
        "",
        "Fictional vendors with valid-format IDs. Each folder has a PAN card, a GST",
        "registration certificate and a cancelled cheque: PDFs with a real text layer, so the",
        "document checks read them. Every one is marked SPECIMEN; none of these businesses exist.",
        "",
        "How to try it",
        "-------------",
        "1. Log in as an admin and invite a vendor: an email address you can send from",
        "   (not the app's own mailbox). Any language.",
        "2. Reply to the invite email with the three PDFs from happy/ attached.",
        "   Keep the subject: its VND-#### reference matches the reply to the vendor.",
        "3. Open the form link in the invite. Fields read from the documents are pre-filled;",
        "   type the rest from the values below, then submit.",
        "4. On the status page click Refresh (or Check inbox on the tracker).",
        "   Every stage passes: Approved, with the approval email.",
        "5. Invite a second address and repeat with edge1_pan_mismatch/. The run goes to",
        "   Under review: log in as a reviewer, open the Review queue and decide with a note.",
        "   (A +alias of the first address also trips RISK_SHARED_CONTACT: expected.)",
        "",
        "The documents can come before or after the form: the checks run once both are in.",
        "Each download has its own IDs; a second run of the same files is a duplicate (rejected).",
    ]
    for folder, title, expected, values in scenarios(n):
        lines += ["", f"{folder}/  {title}", "-" * (len(folder) + len(title) + 3), f"Expect: {expected}", "",
                  *form_lines(values)]
    return "\n".join(lines) + "\n"


def build(n: int | None = None) -> tuple[str, bytes]:
    """(file name, zip bytes). ``n`` picks the IDs; random when not given."""
    if n is None:
        n = FIRST_N + secrets.randbelow(LAST_N - FIRST_N + 1)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.txt", readme(n))
        for folder, _title, _expected, values in scenarios(n):
            for name, data in sample_docs.files(values, tag=f"sample-{n}-{folder}").items():
                archive.writestr(f"{folder}/{name}", data)
    return f"vendor-sample-data-{n:04d}.zip", buffer.getvalue()
