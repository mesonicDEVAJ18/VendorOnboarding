"""Builds design.html in the website's design (static/css); print it to design.pdf with headless Chrome (see README.md here)."""
from pathlib import Path

from diagrams import architecture, flow

V, S, T, A = "V", "S", "T", "A"
HERE = Path(__file__).parent

D_ARCH = architecture()

D_PIPE = flow([
    {"steps": [(S, "0 · Intake", "Sender, files, file type"), (S, "1 · Completeness", "Fields + documents"),
               (S, "2 · Format", "IDs, bank, contact"), (S, "3 · Cross-field", "Do fields agree?")]},
    {"steps": [(S, "4 · Documents", "Dates, contents, reuse"), (S, "5 · Risk", "Duplicates, lists, changes"),
               (A, "Decide status", "Reject > review > fix")]},
], connect=True, title="Rules pipeline")

D_AUTH = flow([
    {"caption": "Team member", "steps": [(T, "Team login", "Email + password"), (S, "Verify", "Django auth"),
                                          (S, "Role check", "Admin or reviewer"), (T, "Team UI", "Role-scoped pages")]},
    {"caption": "Vendor (no account)", "steps": [(V, "Open link", "From any email"), (S, "Check token", "Signed, 5 days"),
                                                  (V, "Own record only", "Form, status, renewal"), (S, "If expired", "Request a new link")]},
], title="Flow 1: Authentication")

D_HAPPY = flow([
    {"steps": [(T, "Invite vendor", "Suggests documents first"), (V, "Email documents", "Reply with attachments"),
               (S, "Read at intake", "Hash, text layer, OCR"), (V, "Pre-filled form", "Check + submit")]},
    {"steps": [(S, "Run pipeline", "Once form + files are in"), (A, "Decide status", "All checks pass"),
               (S, "Approval email", "Via Gmail API"), (S, "Archive summary", "Stored in Postgres")]},
    {"steps": [(T, "Tracker", "Every check visible")]},
], connect=True, title="Flow 2: Happy path")

D_PENDING = flow([
    {"caption": "Vendor fixes what was flagged",
     "steps": [(A, "Decide status", "Fixable issues"), (S, "Pending email", "What to fix + why"),
               (V, "Correction form", "Flagged fields only"), (S, "Next run", "When the fix list is in")]},
    {"caption": "Vendor wants to change other fields",
     "steps": [(V, "Resubmission request", "Says what + why"), (S, "Auto-granted", "Logged in audit"),
               (V, "Full form", "Any field editable"), (S, "Full pipeline re-runs", "Bank/PAN/GSTIN → review")]},
], title="Flow 3: Pending and correction")

D_RISK = flow([
    {"caption": "Hard fraud signal",
     "steps": [(S, "Duplicate found", "Bank, PAN or GSTIN"), (A, "Rejected", "No review needed"),
               (S, "Rejection email", "Fixed reason + link"), (S, "Archive", "Summary + record pack")]},
    {"caption": "Suspicious, needs a person",
     "steps": [(S, "Risk flag", "e.g. bank swap"), (S, "Alert reviewers", "On entering review"),
               (T, "Manual review", "Note + override"), (S, "Result email", "Then archive")]},
    {"caption": "Documents from an unknown sender",
     "steps": [(S, "Unknown sender", "Held, not processed"), (S, "Confirm email", "To invited address"),
               (V, "Yes / No", "On the status page"), (S, "Release or review", "No answer in 5 days → review")]},
], title="Flow 4: Risk and manual review")

D_AFTER = flow([
    {"caption": "Pending vendors (daily job)",
     "steps": [(S, "Reminder", "Day 5 of silence"), (S, "Final warning", "Day 12, names the date"),
               (V, "Still silent", "Day 14"), (S, "Auto-close", "Logged + audited")]},
    {"caption": "Approved vendors (daily job)",
     "steps": [(S, "Expiry watch", "Dates on record"), (S, "Renewal email", "30 and 7 days before"),
               (V, "New date + file", "Renewal link + email"), (S, "Renewal run", "Every check")]},
    {"caption": "A renewal that never comes",
     "steps": [(S, "Expiry date", "Renewal still open"), (S, "Lapse run", "Every check"),
               (A, "Action needed", "DOC_EXPIRY fails"), (S, "Flow 3 applies", "Reminders, auto-close")]},
], title="Flow 5: After approval")

D_LANG = flow([
    {"steps": [(T, "Invite vendor", "Picks a language"), (S, "Translated invite", "Django i18n"),
               (V, "Translated pages", "Switch on any page"), (V, "IDs in English", "Rule explained")]},
    {"steps": [(S, "Same pipeline", "Language-neutral rules"), (S, "Translated emails", "Follow the saved choice"),
               (T, "Team view", "Always English")]},
], connect=True, title="Flow 6: Multilingual support")

D_TEST = flow([
    {"steps": [(S, "Unit tests", "Every check, pytest"), (S, "Fixture vendors", "11, edges 1–4"),
               (S, "End-to-end", "Fake Gmail, real Postgres"), (S, "Time travel", "One controllable clock")]},
    {"steps": [(S, "Evasion tests", "One row per attack"), (S, "Document tests", "Text, OCR, unreadable"),
               (S, "Live smoke test", "Real Gmail on Render")]},
], connect=True, title="Testing workflow")

D_DEMO = flow([
    {"steps": [(T, "Log in + invite", "~30 s"), (V, "Documents + form", "Happy path, ~1 min"),
               (S, "Step through", "Each check visible"), (A, "Approved", "Email + archive")]},
    {"steps": [(V, "Bank swap", "Edge case, ~1.5 min"), (T, "Manual review", "Side-by-side diff"),
               (T, "Dashboard", "Analytics + audit, ~1 min")]},
], connect=True, title="Demo workflow")


D_RUN = flow([
    {"caption": "1 · Something arrives",
     "steps": [(V, "Trigger", "Form, documents, correction"), (S, "Intake", "Match, hash, read file"),
               (A, "All asked for in?", "No: store and wait"), (S, "Snapshot", "Fields + documents + readings")]},
    {"caption": "2 · Six stages, every check, in order",
     "steps": [(S, "0 · Intake", "Sender, type, content"), (S, "1 · Completeness", "Rule pack"),
               (S, "2 · Format", "Issuer formats + lists"), (S, "3 · Cross-field", "Fields agree")]},
    {"caption": "3 · Risk, decision and record",
     "steps": [(S, "4 · Documents", "Read vs declared"), (S, "5 · Risk", "Own records + lists"),
               (A, "Decide", "Reject > review > fix"), (S, "Record", "Version, results, audit")]},
    {"caption": "4 · One of four outcomes", "arrows": False,
     "steps": [(S, "Approved", "Email + archive"), (S, "Action needed", "Fix list + link"),
               (T, "Under review", "Alert + note"), (S, "Rejected", "Fixed reason + link")]},
], connect=True, title="A verification run in detail")

KINDS = [
    ("Structure", "The value is well formed by its issuer's published rules (pattern, check digit, checksum)", "That it was ever issued, or is still active"),
    ("List", "The value is (or isn't) in a list an authority publishes, as of that list's dated version", "Anything newer than the list"),
    ("Document", "The value matches what the issuing authority printed on the vendor's own document, as read by text layer or OCR", "That the document is genuine; a good forgery reads correctly"),
    ("Own records", "The value is consistent with this vendor's earlier versions and with every other vendor we hold", "Anything outside our own database"),
    ("Policy", "The buyer's rule pack: what is required, and which mismatches block or only warn", "—"),
]

AUTH = [
    ("0 · Intake", "<code>INTAKE_SENDER</code>", "Sender = invited address; else the vendor confirms", "Our invite record + the vendor", "Own records"),
    ("", "<code>INTAKE_FILE_TYPES</code>", "One known document type per file", "Buyer's rule pack", "Policy"),
    ("", "<code>INTAKE_FILE_CONTENT</code>", "Real PDF, JPEG or PNG; not empty; size", "PDF (ISO 32000), JPEG, PNG file signatures", "Structure"),
    ("1 · Completeness", "<code>COMPLETE_FIELDS</code>, <code>COMPLETE_DOCUMENTS</code>", "Everything the pack requires is present", "Buyer's rule pack", "Policy"),
    ("2 · Format", "<code>FORMAT_PAN</code>", "AAAAA9999A pattern", "Income Tax Department (PAN structure)", "Structure"),
    ("", "<code>FORMAT_GSTIN</code>", "Pattern + mod-36 check digit", "GSTN / CBIC (GSTIN structure)", "Structure"),
    ("", "<code>FORMAT_TAX_ID</code>", "Plausible national tax ID", "The country's tax authority (generic pattern)", "Structure"),
    ("", "<code>FORMAT_BANK_ID</code>", "IFSC exists; SWIFT 8/11; routing checksum; sort code", "RBI (IFSC list); SWIFT (ISO 9362); ABA; Pay.UK", "List / Structure"),
    ("", "<code>FORMAT_ACCOUNT_NUMBER</code>", "India 9–18 digits; IBAN mod-97 + length", "Indian bank practice; ISO 13616 / SWIFT IBAN registry", "Structure"),
    ("", "<code>FORMAT_ACCOUNT_MATCH</code>", "Both account entries match", "The vendor (typed twice)", "Own records"),
    ("", "<code>FORMAT_EMAIL</code>, <code>FORMAT_PHONE</code>", "Address syntax; international number", "RFC 5322; ITU-T E.164", "Structure"),
    ("3 · Cross-field", "<code>CROSS_PAN_GSTIN</code>", "GSTIN characters 3–12 = PAN", "GSTN (the GSTIN embeds the PAN)", "Structure"),
    ("", "<code>CROSS_GSTIN_STATE</code>", "GSTIN state code = address state", "GSTN state codes", "Structure"),
    ("", "<code>CROSS_GSTIN_REGISTRY</code>", "GSTIN on the register, active, under the declared name", "GSTN (simulated: a CSV registry in the repo)", "List"),
    ("", "<code>CROSS_PAN_ENTITY</code>, <code>CROSS_PAN_NAME</code>", "PAN 4th letter = holder type; 5th = name initial", "Income Tax Department (PAN structure)", "Structure"),
    ("", "<code>CROSS_HOLDER_NAME</code>", "Account holder = legal or trade name", "The vendor's bank (as declared)", "Own records"),
    ("", "<code>CROSS_BANK_COUNTRY</code>", "IBAN, SWIFT, IFSC country = bank country", "ISO 13616, ISO 9362, RBI", "Structure"),
    ("", "<code>CROSS_BANK_ABROAD</code>", "Bank in the country of registration", "Buyer's risk policy", "Policy"),
    ("4 · Documents", "<code>DOC_EXPIRY</code>", "In date; date present where required", "The issuer (insurer, foreign tax authority), as declared", "Policy"),
    ("", "<code>DOC_REUSED</code>", "One file per document type", "Our own records (SHA-256)", "Own records"),
    ("", "<code>DOC_TYPE_MATCH</code>", "The file is the document it claims to be", "Issuer's document format: Income Tax Department (PAN card), GSTN (REG-06), the bank (cheque, letter), Ministry of MSME (Udyam), insurer, foreign tax authority (TRC)", "Document"),
    ("", "<code>DOC_IDS_MATCH</code>", "PAN, GSTIN, account, IFSC, Udyam number, MICR", "The same issuers; RBI for MICR", "Document / List"),
    ("", "<code>DOC_DETAILS_MATCH</code>", "Names, business type, address state, TRC country and tax ID", "The same issuers", "Document"),
    ("", "<code>DOC_EXPIRY_MATCH</code>", "Expiry read = expiry declared", "Insurer; foreign tax authority", "Document"),
    ("", "<code>DOC_CROSS_MATCH</code>", "Documents agree with each other", "Income Tax Department + GSTN", "Document"),
    ("", "<code>DOC_METADATA</code>", "Not last saved by an image or online PDF editor", "The file itself", "Document"),
    ("5 · Risk", "<code>RISK_DUPLICATE_BANK</code>, <code>RISK_DUPLICATE_TAX_ID</code>", "Not on another active vendor", "Our own records; RBI (bank code)", "Own records"),
    ("", "<code>RISK_PREVIOUSLY_REJECTED</code>", "Not from a vendor rejected earlier", "Our own records", "Own records"),
    ("", "<code>RISK_DOCUMENT_REUSED</code>, <code>RISK_DOCUMENT_IDS_REUSED</code>", "Files and IDs read not on another vendor", "Our own records", "Own records"),
    ("", "<code>RISK_SHARED_CONTACT</code>", "Phone, email, address not shared", "Our own records; ITU-T E.164 (libphonenumber)", "Own records"),
    ("", "<code>RISK_SANCTIONS</code>", "Names not sanctioned", "US Treasury (OFAC SDN)", "List"),
    ("", "<code>RISK_DETAILS_CHANGED</code>, <code>RISK_RESUBMISSIONS</code>", "No silent change of payee; not endless retries", "Our own records; buyer's policy", "Own records"),
]


def table(head, rows, cls=""):
    h = "".join(f"<th>{c}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>'


DECISIONS = [
    ("Problem", "PS-2: vendor onboarding, from submission to approval", "Assigned choice"),
    ("Stack", "Django + Postgres, hosted on Render as a Docker image", "Admin, auth, ORM, i18n and email built in; Docker lets the image carry Tesseract"),
    ("Decision logic", "Purely rule-based: no LLM, and no external verification API in any decision", "Deterministic and auditable: every outcome traces to a named check and the data it read"),
    ("Reading documents", "Every attachment is read at intake: the PDF text layer, or local Tesseract OCR for scans and photos. Only the fields read are stored, never the image or the full text",
     "The brief's \"wrong documents\": a file name alone proves nothing. A small fixed model on our own server keeps results reproducible"),
    ("Email", "Gmail API (send + read inbox); email bodies are not read", "Render's free tier blocks SMTP ports; everything a vendor declares comes through the form"),
    ("Vendor details", "HTML web form, opened from a link in the email, pre-filled from the vendor's documents", "Not every vendor can use a text template; documents already carry most of the form"),
    ("Order", "The invite suggests sending documents first, then filling in the form; form first still works", "The form can then be pre-filled from what the documents say"),
    ("Documents", "Sent as email attachments and kept in Gmail. Postgres keeps each file's Gmail IDs, SHA-256 and an archive summary of everything that would be lost if the email were deleted. The record pack fetches the files from Gmail on demand",
     "Render's free tier has no persistent disk and 1 GB of Postgres; the summary keeps the record without storing files"),
    ("Attachment types", "A type word anywhere in the file name, in any case (PAN, GST, BANK, MSME, INSURANCE, TRC); two or none → unknown. The vendor can set a type on the status page. The content must match the type",
     "Vendors don't rename files to a strict prefix; the content proves the type"),
    ("File content", "Attachments must be PDF, JPEG or PNG by their bytes, not empty and under the size limit", "Catches broken, empty or disguised files before anything reads them"),
    ("When checks run", "Only once everything asked for is in: the form and the first documents, then every item on the fix list. Each run is one version and runs all six stages",
     "No half-finished runs and no pending email per input"),
    ("Corrections", "Correction form shows only flagged fields; a correction sent before the rest of the fix list waits and joins the next run", "Keeps unflagged data stable"),
    ("Other changes", "Need a resubmission request: auto-granted and logged. A bank account, bank identifier, PAN or GSTIN that differs from any earlier version goes to review",
     "No friction for honest vendors; a later run can't wash out a bank swap"),
    ("Duplicates", "A bank account (number + bank), PAN, GSTIN or national tax ID (same country) on another approved or in-progress vendor's latest version → reject",
     "Strongest fraud signal; account numbers repeat across banks, tax IDs across countries"),
    ("Disclosure", "Fix items are explained to the vendor; review and reject reasons stay internal. The rejection email gives one fixed reason, the same for every rejection, and a status link",
     "Does not teach a fraudster which check caught them"),
    ("Access", "Team: logins by email with admin / reviewer roles, password set from an emailed link. Vendors: no accounts; signed links that last 5 days (form, correction and renewal links work once; status links are reusable)",
     "Vendors onboard once; a status page that is open never stops working"),
    ("Status page", "Vendor clicks Refresh (once per 30 s); it also reads the inbox for that vendor", "Simple and reliable; no polling or WebSockets"),
    ("Tracker", "Team UI: tracker, vendor page, stage step-through, review queue, audit trail, analytics, check catalogue; admins also manage team members and vendor links. Django admin is the raw data view",
     "The reviewer view needs KPIs, stage counters and reasons the admin can't show"),
    ("Transparency", "Every check in every run is visible to the team: its rule, what it read, its outcome (including N/A) and evidence, and which checks set the status",
     "A reviewer can see exactly why a vendor is where it is"),
    ("Fields", "One generalised schema for all countries, with country rule packs (India first, generic for the rest)", "New countries are a rule pack, not a schema change"),
    ("Reference lists", "OFAC SDN, the RBI IFSC list and a simulated GST registry (a CSV in the repo), refreshed by the daily job into Postgres as dated versions; runs never download",
     "Every result is reproducible from the list version it used"),
    ("Sanctions matching", "Exact after normalising, then a near match word by word: each word of a listed name matches its own word of the vendor's name, as it is or by a Jaro-Winkler score of at least 0.92 (rapidfuzz) or one edit. A hit always goes to review, never rejection. Holder names are never matched fuzzily",
     "Whole-name Jaro-Winkler flagged 4–11 of 35 ordinary company names; word by word flagged 4 of 50 and still caught every attack tried. rapidfuzz scans the 36k OFAC names in about 6–9 ms a name (pure Python took about 0.5 s)"),
    ("Verification limits", "A GSTIN is looked up on a simulated GST registry: a CSV in the repo, imported like the other lists. Not on it → fix; cancelled, suspended or registered to another name → review. A PAN or CIN is not confirmed against a registry", "GSTN, the Income Tax Department and MCA offer no free, open API; the CSV shows where a real GSTIN lookup would plug in, with the same outcomes"),
    ("Languages", "English, Hindi, Tamil and German, country names included; identifiers and names entered in English letters (A–Z)", "Hindi and Tamil for the India pack, German for the generic pack; bank and tax records are in English"),
    ("Follow-up", "Daily job: reminder on day 5 of silence, final warning on day 12, auto-close on day 14; renewal notices 30 and 7 days before a document expires",
     "Day 5 is when links expire, so the reminder brings fresh ones; nobody chases vendors by hand"),
    ("Daily job trigger", "GitHub Actions cron (09:00 IST) POSTs to /jobs/daily/ with a bearer token", "Render's free tier has no cron; the call also wakes the service"),
    ("Live data", "The live database is disposable demo data: recreated monthly and seeded on every deploy (admin, reference lists, fixture vendors)",
     "Render's free Postgres expires 30 days after creation"),
    ("Build order", "Auth → happy path → pending → risk → after approval → multilingual → reading documents", "Each flow builds on the one before"),
]

FIELDS = [
    ("Company", "Legal name · trade name (optional) · entity type (company, LLP/partnership, sole proprietor, individual, trust, HUF, AOP, BOI, government, local authority, artificial juridical person, other)", "Entity type feeds cross-field checks"),
    ("", "Country of registration · state / region · address · postal code", "Country selects the rule pack"),
    ("", "Company registration number", "India: required for companies and LLPs"),
    ("", "Contact name · phone (international format) · contact email", "The invited address can't be edited"),
    ("Tax", "Tax identifiers: one or more pairs of <i>type + value</i>", "India: PAN, and GSTIN unless not GST-registered (then a declaration). Generic pack: national tax ID + tax residency certificate"),
    ("Bank", "Bank country · account holder name · currency", "Holder name is matched against legal / trade name"),
    ("", "Account number or IBAN (entered twice)", "Both entries must match"),
    ("", "Bank identifier: <i>type + value</i> (IFSC, SWIFT, routing number, sort code)", "India: IFSC. Generic: SWIFT, routing number or sort code"),
    ("Documents", "Expiry dates are entered on the form (insurance, TRC); the files arrive as email attachments", "India: PAN card, GST certificate or declaration, cancelled cheque or bank letter; optional MSME and insurance. Generic: TRC, bank letter"),
    ("Every field", "Legal name, trade name and account holder use English letters A–Z only, no accents or other scripts (Müller → Mueller); the form enforces it with a translated error. Each field records where its value came from: pre-filled from a document, edited after pre-fill, or typed", "Keeps matching and screening reliable; tells the reviewer which values the vendor actually changed"),
]

def pill(kind, text=None):
    return f'<span class="pill pill-{kind}">{text or kind}</span>'


def status(kind, text):
    return f'<span class="status-pill status-{kind}">{text}</span>'


def kind_chip(k):
    cls = {"List": "list", "Document": "document", "Own records": "own", "Policy": "policy"}.get(k.split(" /")[0], "structure")
    return f'<span class="kind kind--{cls}">{k}</span>'


R, RV, RJ = pill("fix"), pill("review"), pill("reject")
RULES = [
    ("0 · Intake", "<code>INTAKE_SENDER</code> Email matched by reference and sender", "Held; " + RV + " if declined or unanswered in 5 days"),
    ("", "<code>INTAKE_FILE_TYPES</code> Each attachment has one known type", R),
    ("", "<code>INTAKE_FILE_CONTENT</code> PDF, JPEG or PNG by its bytes; not empty; under the size limit", R),
    ("1 · Completeness", "<code>COMPLETE_FIELDS</code> Required fields for the country's rule pack", R),
    ("", "<code>COMPLETE_DOCUMENTS</code> Required documents present", R),
    ("2 · Format", "<code>FORMAT_PAN</code>, <code>FORMAT_GSTIN</code> (pattern + check digit), <code>FORMAT_TAX_ID</code>", R),
    ("", "<code>FORMAT_BANK_ID</code> IFSC in the RBI list; SWIFT 8/11; routing checksum; sort code", R),
    ("", "<code>FORMAT_ACCOUNT_NUMBER</code> India 9–18 digits; IBAN mod-97 and the length for its country", R),
    ("", "<code>FORMAT_ACCOUNT_MATCH</code>, <code>FORMAT_EMAIL</code>, <code>FORMAT_PHONE</code>", R),
    ("3 · Cross-field", "<code>CROSS_PAN_GSTIN</code> PAN inside the GSTIN matches the declared PAN", RV),
    ("", "<code>CROSS_GSTIN_STATE</code> GSTIN state code matches the address state", R),
    ("", "<code>CROSS_GSTIN_REGISTRY</code> GSTIN on the simulated GST registry, active, under the declared legal or trade name", R + " not listed; " + RV + " cancelled, suspended or another name"),
    ("", "<code>CROSS_PAN_ENTITY</code> PAN 4th letter fits the entity type (C, P, F, T, H, A, B, G, L, J)", R),
    ("", "<code>CROSS_HOLDER_NAME</code> Account holder matches legal or trade name after normalising (case, punctuation, legal suffixes, a fixed abbreviation list)", RV),
    ("", "<code>CROSS_PAN_NAME</code> A PAN held by anyone but a person (company, firm, trust, HUF, AOP, BOI, government, local authority, artificial juridical person) has its name's first letter as the 5th letter", RV),
    ("", "<code>CROSS_BANK_COUNTRY</code> IBAN, SWIFT, IFSC country = declared bank country", R),
    ("", "<code>CROSS_BANK_ABROAD</code> Bank country ≠ country of registration", RV),
    ("4 · Documents", "<code>DOC_EXPIRY</code> Expired, or expiry date missing where required", R),
    ("", "Expires within 30 days", pill("warn") + " Passes; listed in the approval email; the daily job sends the renewal notices"),
    ("", "<code>DOC_REUSED</code> One file sent as two document types", R),
    ("", "<code>DOC_TYPE_MATCH</code> The file's text carries its type's markers; a file that reads as another type is re-typed and the vendor told", R),
    ("", "<code>DOC_IDS_MATCH</code> Identifiers read = declared: PAN, GSTIN, account number, IFSC, Udyam number; MICR consistent with the IFSC's bank", RV),
    ("", "<code>DOC_DETAILS_MATCH</code> Names, business type, address state, TRC country and tax ID read = declared", RV),
    ("", "<code>DOC_EXPIRY_MATCH</code> Expiry date read from the insurance certificate or TRC = the date on the form", RV),
    ("", "<code>DOC_CROSS_MATCH</code> Documents agree with each other (the PAN card's PAN is the PAN inside the GST certificate's GSTIN)", RV),
    ("", "<code>DOC_METADATA</code> A certificate last saved by an image or online PDF editor", RV),
    ("5 · Risk", "<code>RISK_DUPLICATE_BANK</code> Account number + bank on another approved or in-progress vendor", RJ),
    ("", "<code>RISK_DUPLICATE_TAX_ID</code> PAN, GSTIN or national tax ID (same country) on another such vendor", RJ),
    ("", "<code>RISK_PREVIOUSLY_REJECTED</code> Bank or tax ID from a vendor rejected before this one was invited", RV),
    ("", "<code>RISK_DOCUMENT_REUSED</code> Same file (SHA-256) as another vendor's", RV),
    ("", "<code>RISK_DOCUMENT_IDS_REUSED</code> An identifier read from this vendor's files appears in another vendor's files", RV),
    ("", "<code>RISK_SHARED_CONTACT</code> Phone (E.164), contact email (tags and Gmail dots ignored) or address (abbreviations expanded) shared with another vendor", RV),
    ("", "<code>RISK_SANCTIONS</code> Legal, trade or holder name on the OFAC SDN list: exact or near match (word by word)", RV),
    ("", "<code>RISK_DETAILS_CHANGED</code> Bank, PAN or GSTIN differs from any earlier version", RV),
    ("", "<code>RISK_RESUBMISSIONS</code> More than 3 corrections or full resubmissions", RV),
]

MODEL = [
    ("User", "Email login + role (admin or reviewer); no Django groups"),
    ("Vendor", "Reference (e.g. VND-0042), invited email, language, status (invited, submitted, action needed, under review, approved, rejected, auto-closed)"),
    ("Submission", "One verification run: vendor, version, kind (initial / correction / full resubmission / documents / renewal), all field values, each field's source, expiry dates, changed fields"),
    ("RunRecord", "One per verification run, written with its results (a version is stored before it runs, so the run's own facts live here): what triggered it and the emails, corrections or sender hold it answers, the rules version (code commit), the status rule that applied and the checks that set it, counts per outcome per stage"),
    ("StagedCorrection", "A correction waiting for the rest of the fix list; joins the next run"),
    ("CheckResult", "Submission, stage, check code, outcome (pass / n/a / warn / fix / review / reject), vendor message, internal note, inputs read, list or text-source version, evidence, flagged fields, duration"),
    ("Decision", "Submission, status, decided by (system or reviewer), required note, override flag (set when a reviewer approves past risk flags)"),
    ("Document", "Type, file name, file format, held flag, Gmail message + attachment IDs, SHA-256, size, archived at, last verified in Gmail / missing since"),
    ("DocumentReading", "One per document, written at intake (a file is read once): source (text layer / OCR), reader and version, read status and reason, PDF metadata, the type read (and the file name's type when re-typed), identifiers and fields read. Never the image or full text"),
    ("ArchiveEntry", "The archive summary of one document for one run: file details, what the vendor declared it proves, what was read from it, each field read next to the declared value (match / mismatch / not found), checks across documents and other vendors. Append-only"),
    ("SenderHold", "Files from an unknown sender: who sent them, the invited address asked, answer, expiry"),
    ("Renewal", "An approved vendor's dated document: expiry on record, notices sent, new date, the renewal run"),
    ("ReferenceList", "One dated version of a reference list (OFAC SDN, RBI IFSC, simulated GST registry) with its source, row count and import status; rows hold only the columns checks need"),
    ("EmailLog", "Direction, kind, Gmail message / thread ID, sender, recipients, subject, time, processed at, delivery status or error"),
    ("AccessToken", "Vendor, purpose (form / correction / status / renewal), hashed token, expiry, used at"),
    ("ResubmissionRequest", "Vendor, fields requested, reason, granted at, the run it opened"),
    ("AuditEvent", "Actor (system / reviewer / vendor), action, object, before / after values, time"),
]

PREFILL = [
    ("GST certificate", "Legal name, trade name, entity type (from constitution of business), address, state, postal code, GSTIN, PAN"),
    ("PAN card", "PAN, legal name (if the GST certificate didn't give it)"),
    ("Cheque / bank letter", "Account number (both boxes), IFSC / SWIFT / IBAN, bank country, account holder"),
    ("Tax residency certificate", "Country, national tax ID"),
    ("Insurance certificate", "Insurance expiry date"),
]

READING = [
    ("PAN card", "PAN, name, date of birth / incorporation, \"Income Tax Department\"", "PAN = declared; name matches the legal name"),
    ("GST certificate (REG-06)", "GSTIN, legal name, trade name, constitution of business, principal address", "GSTIN = declared; names match; constitution fits the entity type; address state = form state"),
    ("Cheque / bank letter", "Account number, IFSC, holder name, bank name, MICR code", "Account and IFSC = declared; holder matches; MICR consistent with the IFSC's bank"),
    ("MSME (Udyam)", "Udyam number, enterprise name, micro / small / medium", "Name matches; Udyam state code fits the address state"),
    ("Insurance certificate", "Policy number, insured name, period of cover", "Expiry read = expiry on the form; insured name matches"),
    ("Tax residency certificate", "Name, country, tax ID, validity", "Country = country of registration; tax ID = declared; still valid"),
    ("Foreign bank letter", "IBAN / account number, SWIFT, holder name", "Same as the cheque"),
]

LISTS = [
    ("OFAC SDN", "US Treasury SDN and alias lists: entities and individuals, names and aliases", "<code>RISK_SANCTIONS</code>"),
    ("RBI IFSC", "RBI data via Razorpay's open IFSC dataset (public domain): IFSC, bank, branch, city, state, MICR", "<code>FORMAT_BANK_ID</code>, bank-level duplicates, <code>DOC_IDS_MATCH</code> (MICR); bank and branch shown to the reviewer"),
    ("GST registry (simulated)", "A CSV in the repo standing in for GSTN's register, which has no open API: GSTIN, legal and trade name, state, status (active, cancelled, suspended), registration date. Fictional vendors only, written from the code by <code>manage.py gst_registry</code>; imported when its SHA-256 changes", "<code>CROSS_GSTIN_REGISTRY</code>; the registry entry shown to the reviewer"),
    ("In code, dated", "GST state codes, IBAN countries and lengths, PAN holder letters, GST constitutions → entity types, legal suffixes and name abbreviations, address abbreviations, Gmail domains (gmail.com, googlemail.com)", "Stages 2, 3, 4 and 5; each with its source"),
]

DEPENDENCIES = [
    ("Hosting", "Render: one free web service running the Docker image (python:3.12-slim + Tesseract) and one free Postgres (1 GB, expires 30 days after creation)", "Spins down when idle; about a minute to wake; 512 MB RAM"),
    ("", "Postgres 16: data, audit, reference lists. Tests run against a real Postgres, never SQLite", "Stage 5 results depend on the database at run time; the evidence names the vendors matched"),
    ("Email", "Gmail API + Google OAuth (web client, redirect http://localhost:8080/; scopes <code>gmail.send</code>, <code>gmail.readonly</code>)", "OAuth app published \"In production\"; Gmail sending limits apply"),
    ("Scheduling", "GitHub Actions: the daily job cron", "Repo secrets DAILY_JOB_URL, DAILY_JOB_TOKEN"),
    ("List sources", "US Treasury (OFAC), Razorpay IFSC releases on GitHub (RBI data); the OFAC file in the repo is the fallback for a fresh database; the simulated GST registry is a repo file", "Read only by the daily job and the seed; a failure keeps the last good version"),
    ("Python", "Django 5.2, psycopg 3, dj-database-url, django-countries, google-api-python-client, google-auth, gunicorn, whitenoise, python-dotenv, pypdf, pypdfium2, Pillow, rapidfuzz (Jaro-Winkler for the sanctions near match), phonenumbers (Google's libphonenumber: phones to E.164)", "Pinned in uv.lock; Python 3.12"),
    ("OCR", "Tesseract (LSTM, <code>eng</code>), 5.3.0 pinned in the image (Debian bookworm); called over stdin, one thread", "Local; no network; locally from PATH or the Windows installer's folder, tests skip without it"),
    ("Development", "uv, pytest + pytest-django (pytest-xdist runs it in parallel, pytest-testmon re-runs only the affected tests), google-auth-oauthlib (Gmail authorisation), Babel (CLDR country names in Hindi, Tamil and German), GNU gettext and polib (translations, outside the project), headless Chrome (this document)", "Compiled .mo files are committed, so the build needs no gettext"),
    ("Assets", "Geist and Geist Mono fonts (SIL OFL, self-hosted)", "No CDN"),
]

UI = [
    ("Primary CTA", "The black pill names its action (\"Invite vendor\"), not \"Book Demo\". Only admins see it; reviewers can't invite", "p.11, p.12"),
    ("Numbers", "Numbers appear only when they are real data (KPIs, counts, stage counters). No taglines or invented stats in the header, footer or labels", "p.02, p.08"),
    ("Motion exception", "Clicking the footer credit plays a sound and a cat slides in from a random edge (250 ms; it just appears under reduced motion). Team pages and the admin only, never vendor pages", "p.07, p.12"),
    ("Status pills", "Invited and Submitted use the grey pill with their own labels. Auto-closed uses the ink style but is labelled \"Auto-closed\"", "p.11"),
    ("Stage counters", "Full stage names (\"2/6 COMPLETENESS\", \"4/6 CROSS-FIELD\", \"5/6 DOCUMENTS\"); when every check passes it shows \"6/6 RISK\"", "p.11"),
    ("Stage rail", "Instead of the step accordion: a vertical rail of six stages ending in the decision, a sticky detail card for the selected step, and Prev / Play / Next. The vendor status page uses the same rail", "p.06"),
    ("Wording", "Pages say \"Verification run 2 · Documents received\"; code and models keep <code>Submission.version</code>", "—"),
    ("Header and footer", "The header shows the member's full email (12, 11 or 10 px as it gets longer, never truncated) above their role. The footer has no clock and credits Devaj Rathore with GitHub and LinkedIn links", "p.06"),
    ("Evidence table", "A <code>.compare</code> hairline table on the review page (label | left | right) for before/after and declared/found values", "Addition"),
    ("Language switcher", "A small grey pill select in the vendor header, beside the reference, each language in its own name. Without JS a \"Change\" button submits it; on form pages a script submits on change and keeps what was typed. Hindi and Tamil drop the letter-spacing and get taller heading lines", "Addition"),
    ("Team nav", "An admin-only \"Team\" item for team members and vendor links, with the same guards and audit as the admin; a \"Checks\" item (both roles) for the check catalogue", "Addition"),
    ("N/A outcome", "\"Not applicable\" has its own grey pill with the reason, so it never looks like a pass", "Addition"),
    ("Pre-filled fields", "A pre-filled form field shows its source (\"From your GST certificate\") beside the label and stays editable", "Addition"),
    ("Archive section", "The vendor page has an \"Archive\" section: one card per document with its file details, what it proves, what was read and whether it is still in Gmail", "Addition"),
]

LOG = [
    ("Document type from a word anywhere in the file name; vendor can set the type", "§2, §6"),
    ("Checks run once everything asked for is in; a version is one run; \"documents\" run kind", "§2, §6, §10"),
    ("Statuses invited and submitted; status page live from the invite", "§6"),
    ("Links last 5 days; form, correction and renewal links single-use; status links reusable", "§2, §8"),
    ("Hashes only, files kept in Gmail; record pack on demand; archive summary in Postgres", "§2, §8, §10"),
    ("Tracker is the team UI; admins manage team members and vendor links; Django admin is raw data", "§2, §3, App. A"),
    ("Bank, PAN or GSTIN changed from any earlier version → review", "§2, §6"),
    ("Duplicates: number + bank; latest version only; tax ID within the same country", "§2, §6"),
    ("More than 3 resubmissions counts corrections and full resubmissions only", "§6"),
    ("Unknown sender: Yes / No buttons; declined or 5 days → review; a declined hold runs every check at once; holds also apply during renewals, counted only since the last approval", "§8"),
    ("Review alerts go to active reviewers (admins as fallback), only on entering review", "§8"),
    ("Every reviewer decision needs a note; the override flag marks approving past risk flags", "§8, §10"),
    ("Rejection email: one fixed reason and a status link", "§2, §8"),
    ("Eight checks beyond the original design; rejected vendors count only if rejected before the invite", "§6"),
    ("Expiring within 30 days is a warn; renewal notices come from the daily job", "§6, §8"),
    ("Data model additions", "§10"),
    ("Throttles, email logins, break-glass superuser, Check inbox button, audit export, Referrer-Policy", "§3, §8, §11, §14"),
    ("Gmail OAuth web client with a localhost:8080 redirect", "§15"),
    ("Reminder day 5, final warning day 12, auto-close day 14; who is pending and what silence means", "§8"),
    ("Daily job via GitHub Actions; its steps; --at for local checks", "§2, §8"),
    ("Renewals: notices at 30 and 7 days, renewal link, renewal run; a renewal that never comes lapses", "§8"),
    ("Every timestamp follows one controllable clock", "§10, §12"),
    ("Languages: English, Hindi, Tamil, German; saved choice; country names translated; translation tooling", "§8, §15"),
    ("File type, emptiness and size checked at intake", "§6"),
    ("Documents read at intake (text layer + Tesseract OCR); per-document, cross-document and metadata checks", "§2, §6, §8"),
    ("A reading is stored once per document; the per-run match against the declared values lives in the archive entry", "§10"),
    ("Re-typing from content only when the named type's markers are absent; comparisons skip a document that isn't its type; bank identifier and MICR checked only when printed", "§6"),
    ("Documents first suggested; form pre-filled from documents; field sources recorded", "§2, §5, §8"),
    ("Reference lists (OFAC, RBI IFSC) refreshed daily into Postgres; India's MHA banned organisations list dropped (no machine-readable source); with no IFSC or sanctions list imported, the check passes with a note and telemetry shows the list missing", "§2, §6, §15"),
    ("Checks hardened: near-match sanctions, English-letter names, contact normalising, abbreviations, PAN letters, IBAN lengths; sanctions near match word by word (Jaro-Winkler via rapidfuzz, or one edit), phones via phonenumbers, names A–Z only", "§5, §6, §12, §15"),
    ("Full transparency for reviewers", "§2, §6, §7, §11"),
    ("Every check mapped to the authority or source behind it", "§7"),
    ("Live database disposable: recreated monthly, seeded on deploy with an admin, the reference lists and fixture vendors", "§2, §4, §14"),
    ("No external PAN or CIN verification; email bodies not read", "§2, §14"),
    ("GSTINs looked up on a simulated GST registry (a CSV in the repo, a dated reference list): not listed → fix; cancelled, suspended or another name → review", "§2, §6, §7, §14"),
    ("Edge case 5 (a file nobody asked for) added after 12.1, with the user; covered by the end-to-end suite, no fixture vendor of its own", "§9, §12"),
]


import re as _re
N_CHECKS = len(set(_re.findall(r"<code>([A-Z_]+)</code>", " ".join(r[1] for r in RULES))))


def flow_section(n, name, diagram, bullets):
    lis = "".join(f"<li>{b}</li>" for b in bullets)
    return f'<section class="flow"><div class="flow__head"><span class="label">Flow {n}</span><h3>{name}</h3></div><div class="fig">{diagram}</div><ul>{lis}</ul></section>'


CSS = r'''
@font-face { font-family: "Geist"; src: url("../../static/fonts/Geist-Variable.woff2") format("woff2"); font-weight: 100 900; }
@font-face { font-family: "Geist Mono"; src: url("../../static/fonts/GeistMono-Variable.woff2") format("woff2"); font-weight: 100 900; }
/* Tokens: the website's static/css/tokens.css. */
:root { --ink:#171717; --graphite:#2d2d2d; --body:#3a3a3a; --muted:#b8b8b8; --mid:#858585; --n50:#f5f5f5; --cream:#f3f2ef;
  --line:rgba(0,0,0,.10); --hair:.8px solid rgba(0,0,0,.10); --blue:#005eff; --blue-panel:#edf2ff; --indigo:#155dfc;
  --olive:#5c6a4a; --olive-tint:rgb(92 106 74 / .12); --pink:#ff98d9; --pink-tint:rgb(255 152 217 / .22);
  --red:#ef4a4a; --red-ink:#a32d2d; --red-tint:rgba(239,74,74,.10); --label:rgb(45 45 45 / .62);
  --mono:"Geist Mono", ui-monospace, monospace;
  --atmosphere: radial-gradient(70% 90% at 15% 20%, #cfe0ff 0%, transparent 70%),
                radial-gradient(60% 80% at 85% 85%, #ffd3c4 0%, transparent 70%),
                linear-gradient(120deg, #e4eeff 0%, #fbe7df 100%); }
* { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
@page { size: A4; margin: 19mm 15mm 17mm 15mm;
  @top-left { content: "Vendor Onboarding"; font-family: "Geist"; font-weight: 500; font-size: 8.5pt; letter-spacing: -.03em; color: #171717; vertical-align: bottom; padding-bottom: 5mm; }
  
  @bottom-left { content: "VENDOR ONBOARDING · DESIGN"; font-family: "Geist Mono"; font-size: 6.5pt; letter-spacing: .06em; color: rgba(45,45,45,.62); }
  @bottom-right { content: counter(page, decimal-leading-zero); font-family: "Geist Mono"; font-size: 6.5pt; letter-spacing: .06em; color: #171717; } }
@page :first { margin-top: 12mm; @top-left { content: none; } @top-right { content: none; } }
html, body { margin: 0; }
body { font-family: "Geist", system-ui, sans-serif; font-size: 9.2pt; line-height: 1.55; color: var(--body); -webkit-font-smoothing: antialiased; }
p { margin: 0 0 7pt; }
b, strong { font-weight: 500; color: var(--ink); }
i { font-style: italic; color: var(--graphite); }
ul { margin: 4pt 0 10pt; padding-left: 0; list-style: none; border-top: var(--hair); }
li { position: relative; margin: 0; padding: 5pt 0 5pt 13pt; border-bottom: var(--hair); }
li::before { content: ""; position: absolute; left: 1pt; top: 10.2pt; width: 4pt; height: 4pt; border-radius: 50%; background: var(--muted); }
li b:first-child { color: var(--ink); }
a { color: inherit; }
.label, .meta { font-family: var(--mono); font-size: 6.8pt; line-height: 1.3; text-transform: uppercase; letter-spacing: .06em; color: var(--label); }

/* Site header (cover only): mark left, black pill right. */
.site-header { display: flex; align-items: center; justify-content: space-between; height: 34pt; }
.mark { display: inline-flex; align-items: center; gap: 7pt; color: var(--ink); }
.mark svg { width: 17pt; height: 17pt; }
.mark span { font-weight: 500; font-size: 11.5pt; letter-spacing: -.03em; color: var(--ink); }
.header-end { display: flex; align-items: center; gap: 14pt; }
.btn { display: inline-flex; align-items: center; height: 22pt; padding: 0 13pt; border-radius: 999px; background: #000; color: #f5f5f5;
  font: 500 7.6pt/1 var(--mono); letter-spacing: -.01em; text-transform: uppercase; white-space: nowrap; }
.btn--ghost { background: transparent; color: var(--ink); border: var(--hair); }

/* Hero: copy | gradient art carrying one white card (the home page). */
.hero { display: grid; grid-template-columns: 1.05fr 1fr; gap: 20pt; margin: 22pt 0 18pt; align-items: stretch; }
.hero__copy { align-self: center; }
h1 { font-weight: 500; font-size: 37pt; line-height: 1; letter-spacing: -.035em; color: var(--ink); margin: 10pt 0 14pt; }
.lede { font-size: 11pt; line-height: 1.5; color: rgb(45 45 45 / .82); margin-bottom: 16pt; }
.hero .row { display: flex; flex-wrap: wrap; gap: 8pt; align-items: center; margin-bottom: 14pt; }
.art { position: relative; border-radius: 12pt; overflow: hidden; padding: 22pt 20pt; display: flex; align-items: center; justify-content: center;
  background: radial-gradient(circle, rgb(255 255 255 / .6) .7pt, transparent 1.1pt) 0 0 / 10pt 10pt, var(--atmosphere); }
.float { width: 100%; background: #fff; border: var(--hair); border-radius: 12pt; padding: 13pt 15pt; }
.float__head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 6pt; }
.float ul { margin: 0; }
.float li { display: flex; justify-content: flex-start; align-items: center; gap: 10pt; padding: 6.5pt 0; font-size: 8pt; color: var(--mid); }
.float li::before { display: none; }

/* KPI strip, toned (analytics). */
.kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8pt; margin: 0 0 22pt; }
.kpi { border-radius: 12pt; padding: 12pt 14pt; background: var(--n50); }
.kpi .label { display: block; }
.kpi .num { display: block; margin-top: 6pt; font-size: 27pt; line-height: 1; font-weight: 500; letter-spacing: -.035em; color: var(--ink); font-variant-numeric: tabular-nums; }
.kpi--cream { background: var(--cream); }
.kpi--olive { background: var(--olive); } .kpi--olive .num { color: #fff; } .kpi--olive .label { color: rgb(255 255 255 / .72); }
.kpi--indigo { background: var(--indigo); } .kpi--indigo .num { color: #fff; } .kpi--indigo .label { color: rgb(255 255 255 / .72); }
.kpi--blue { background: var(--blue-panel); } .kpi--blue .num { color: var(--blue); }

/* Contents: label | hairline rows (home page links). */
.split { display: grid; grid-template-columns: 1fr 3fr; gap: 20pt; align-items: start; }
.split h2 { font-size: 17pt; margin-top: 5pt; }
.toc { display: grid; grid-template-columns: 1fr 1fr; column-gap: 18pt; border-top: var(--hair); }
.toc div { display: flex; justify-content: space-between; align-items: baseline; gap: 8pt; padding: 4.6pt 0; border-bottom: var(--hair); color: var(--ink); font-weight: 500; font-size: 8.8pt; letter-spacing: -.01em; }
.toc .label { font-weight: 400; }

/* Sections: a hairline, the mono label, the heading. */
.eyebrow { font-family: var(--mono); font-size: 6.8pt; text-transform: uppercase; letter-spacing: .06em; color: var(--label);
  margin: 30pt 0 8pt; padding-top: 9pt; border-top: var(--hair); break-after: avoid; display: flex; align-items: center; gap: 7pt; }
.eyebrow .num { display: inline-flex; align-items: center; height: 13pt; padding: 0 6pt; border-radius: 999px; background: var(--ink); color: #fff; letter-spacing: .04em; }
.eyebrow.pagebreak { break-before: page; margin-top: 0; }
h2 { font-weight: 500; font-size: 23pt; line-height: 1.02; letter-spacing: -.035em; color: var(--graphite); margin: 0 0 12pt; break-after: avoid; }
h3 { font-weight: 500; font-size: 12.5pt; line-height: 1.2; letter-spacing: -.02em; color: var(--graphite); margin: 16pt 0 7pt; break-after: avoid; }

/* Tables: hairlines, not boxes. */
table { width: 100%; border-collapse: collapse; margin: 6pt 0 13pt; font-size: 8.3pt; line-height: 1.45; }
th { font: 400 6.4pt/1.2 var(--mono); text-transform: uppercase; letter-spacing: .06em; color: var(--label); text-align: left; padding: 0 9pt 6pt 0; border-bottom: var(--hair); white-space: nowrap; }
td { padding: 6pt 9pt 6pt 0; border-bottom: var(--hair); vertical-align: top; }
th:last-child, td:last-child { padding-right: 0; }
tr { break-inside: avoid; }
td:first-child { font-weight: 500; color: var(--ink); white-space: nowrap; }
table.wrap td:first-child, table.auth td:first-child { white-space: normal; }
table.auth td:last-child { white-space: nowrap; }
table.auth th:nth-child(1) { width: 11%; } table.auth th:nth-child(2) { width: 23%; } table.auth th:nth-child(3) { width: 26%; } table.auth th:nth-child(4) { width: 27%; }
code { font-family: var(--mono); font-size: 7.1pt; letter-spacing: .01em; color: var(--graphite); background: var(--n50); border-radius: 4pt; padding: .4pt 3.5pt; }

/* Outcome chips and status pills (theme.css: one accent each). */
.pill { display: inline-block; font: 400 6.4pt/1.5 var(--mono); letter-spacing: .06em; text-transform: uppercase; border-radius: 999px;
  padding: .8pt 6.5pt; white-space: nowrap; vertical-align: .6pt; background: var(--n50); color: var(--mid); }
.pill-pass { background: var(--olive-tint); color: var(--olive); }
.pill-fix { background: var(--blue-panel); color: var(--blue); }
.pill-review { background: var(--red-tint); color: var(--red-ink); }
.pill-reject { background: var(--ink); color: #fff; }
.pill-warn { background: var(--cream); color: var(--graphite); }
.status-pill { display: inline-block; font-size: 7.6pt; line-height: 1.3; border-radius: 999px; padding: 2.6pt 8pt; white-space: nowrap; }
.status-approved { background: var(--olive); color: #fff; }
.status-action { background: var(--blue-panel); color: var(--blue); }
.status-review { background: var(--red-tint); color: var(--red-ink); }
.status-rejected { background: var(--ink); color: #fff; }
.status-pending { background: var(--n50); color: var(--mid); }
.kind { display: inline-block; font: 400 6.2pt/1.5 var(--mono); letter-spacing: .05em; text-transform: uppercase; padding: .6pt 6pt; border-radius: 999px; background: var(--n50); color: var(--graphite); }
.kind--list { background: var(--blue-panel); color: var(--blue); }
.kind--document { background: var(--pink-tint); color: var(--ink); }
.kind--own { background: var(--olive-tint); color: var(--olive); }
.kind--policy { background: var(--cream); color: var(--graphite); }

/* Figures float on a soft panel like the site's art cards. */
.fig { margin: 10pt 0 10pt; break-inside: avoid; border: var(--hair); border-radius: 12pt; padding: 12pt 12pt 8pt; background: #fff; }
.flow { break-inside: avoid; }
.flow__head { display: flex; align-items: baseline; gap: 8pt; margin: 18pt 0 0; }
.flow__head h3 { margin: 0; }

/* Decision results (step-through .result blocks). */
.status { display: grid; grid-template-columns: 1fr 1fr; gap: 8pt; margin: 6pt 0 12pt; }
.result { border-radius: 10pt; padding: 10pt 12pt; break-inside: avoid; color: var(--graphite); }
.result .status-pill { display: inline-block; margin-bottom: 6pt; }
.result--approved { background: var(--olive-tint); }
.result--action { background: var(--blue-panel); }
.result--review { background: var(--red-tint); }
.result--rejected { background: var(--cream); }

/* Edge cases: white cards, evidence as hairline pairs. */
.edge { border: var(--hair); border-radius: 12pt; padding: 12pt 15pt 6pt; margin: 9pt 0; break-inside: avoid; }
.edge h3 { margin: 0 0 8pt; display: flex; gap: 8pt; align-items: baseline; }
.edge h3 .label { flex: none; }
.kv { display: grid; grid-template-columns: 74pt 1fr; border-top: var(--hair); }
.kv > div { padding: 5pt 0; border-bottom: var(--hair); }
.kv > div:nth-child(odd) { font: 400 6.4pt/1.9 var(--mono); text-transform: uppercase; letter-spacing: .06em; color: var(--label); }
.kv > div:nth-last-child(-n+2) { border-bottom: 0; }
.kv > div:nth-child(even) { color: var(--ink); }

.note { background: var(--cream); border-radius: 10pt; padding: 9pt 12pt; margin: 8pt 0; font-size: 9pt; }
.pagebreak { break-before: page; }

/* Credits (README): linked names in ink with an arrow, like the footer links. */
.credits a { color: var(--ink); font-weight: 500; text-decoration: underline; text-decoration-thickness: .6pt; text-underline-offset: 2pt; }
.credits-note { margin-top: 8pt; color: var(--mid); font-size: 8.4pt; }
.credits-note a { color: var(--graphite); text-decoration: underline; text-decoration-thickness: .6pt; text-underline-offset: 2pt; }
.site-footer { margin-top: 18pt !important; }
/* Closing footer (site_footer.html). */
.site-footer { margin-top: 34pt; border-top: var(--hair); break-inside: avoid; }
.site-footer__top { display: flex; justify-content: space-between; align-items: center; padding: 14pt 0 12pt; }
.site-footer__credit { display: flex; justify-content: space-between; align-items: center; padding: 10pt 0; border-top: var(--hair); }
.built { font-weight: 500; font-size: 14pt; letter-spacing: -.02em; color: var(--graphite); display: inline-flex; align-items: center; gap: 6pt; }
.built svg { width: 13pt; height: 11pt; }
.credit-links { display: flex; gap: 6pt; }
.credit-links a { display: inline-flex; align-items: center; height: 19pt; padding: 0 10pt; border: var(--hair); border-radius: 999px; color: var(--ink);
  font: 500 6.8pt/1 var(--mono); letter-spacing: .06em; text-transform: uppercase; text-decoration: none; }
.site-footer__bottom { padding: 7pt 0 0; border-top: var(--hair); }
'''
MARK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 3.75h8.5L19.25 7.5v12.75H7z"/><path d="M4.75 6.75v15.5h11"/><path d="M10 13.25l2.25 2.25L16.5 11"/></svg>'
INVADER = '<svg viewBox="0 0 11 8" aria-hidden="true"><rect x="2" y="0" width="1.02" height="1.02" fill="#a855f7"/><rect x="8" y="0" width="1.02" height="1.02" fill="#a855f7"/><rect x="3" y="1" width="1.02" height="1.02" fill="#a855f7"/><rect x="7" y="1" width="1.02" height="1.02" fill="#a855f7"/><rect x="2" y="2" width="1.02" height="1.02" fill="#a855f7"/><rect x="3" y="2" width="1.02" height="1.02" fill="#a855f7"/><rect x="4" y="2" width="1.02" height="1.02" fill="#a855f7"/><rect x="5" y="2" width="1.02" height="1.02" fill="#a855f7"/><rect x="6" y="2" width="1.02" height="1.02" fill="#a855f7"/><rect x="7" y="2" width="1.02" height="1.02" fill="#a855f7"/><rect x="8" y="2" width="1.02" height="1.02" fill="#a855f7"/><rect x="1" y="3" width="1.02" height="1.02" fill="#a855f7"/><rect x="2" y="3" width="1.02" height="1.02" fill="#a855f7"/><rect x="4" y="3" width="1.02" height="1.02" fill="#a855f7"/><rect x="5" y="3" width="1.02" height="1.02" fill="#a855f7"/><rect x="6" y="3" width="1.02" height="1.02" fill="#a855f7"/><rect x="8" y="3" width="1.02" height="1.02" fill="#a855f7"/><rect x="9" y="3" width="1.02" height="1.02" fill="#a855f7"/><rect x="0" y="4" width="1.02" height="1.02" fill="#a855f7"/><rect x="1" y="4" width="1.02" height="1.02" fill="#a855f7"/><rect x="2" y="4" width="1.02" height="1.02" fill="#a855f7"/><rect x="3" y="4" width="1.02" height="1.02" fill="#a855f7"/><rect x="4" y="4" width="1.02" height="1.02" fill="#a855f7"/><rect x="5" y="4" width="1.02" height="1.02" fill="#a855f7"/><rect x="6" y="4" width="1.02" height="1.02" fill="#a855f7"/><rect x="7" y="4" width="1.02" height="1.02" fill="#a855f7"/><rect x="8" y="4" width="1.02" height="1.02" fill="#a855f7"/><rect x="9" y="4" width="1.02" height="1.02" fill="#a855f7"/><rect x="10" y="4" width="1.02" height="1.02" fill="#a855f7"/><rect x="0" y="5" width="1.02" height="1.02" fill="#a855f7"/><rect x="2" y="5" width="1.02" height="1.02" fill="#a855f7"/><rect x="3" y="5" width="1.02" height="1.02" fill="#a855f7"/><rect x="4" y="5" width="1.02" height="1.02" fill="#a855f7"/><rect x="5" y="5" width="1.02" height="1.02" fill="#a855f7"/><rect x="6" y="5" width="1.02" height="1.02" fill="#a855f7"/><rect x="7" y="5" width="1.02" height="1.02" fill="#a855f7"/><rect x="8" y="5" width="1.02" height="1.02" fill="#a855f7"/><rect x="10" y="5" width="1.02" height="1.02" fill="#a855f7"/><rect x="0" y="6" width="1.02" height="1.02" fill="#a855f7"/><rect x="2" y="6" width="1.02" height="1.02" fill="#a855f7"/><rect x="8" y="6" width="1.02" height="1.02" fill="#a855f7"/><rect x="10" y="6" width="1.02" height="1.02" fill="#a855f7"/><rect x="3" y="7" width="1.02" height="1.02" fill="#a855f7"/><rect x="4" y="7" width="1.02" height="1.02" fill="#a855f7"/><rect x="6" y="7" width="1.02" height="1.02" fill="#a855f7"/><rect x="7" y="7" width="1.02" height="1.02" fill="#a855f7"/></svg>'

html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Vendor onboarding: design</title>
<style>
{CSS}</style></head><body>

<header class="site-header">
<span class="mark">{MARK}<span>Vendor Onboarding</span></span>
<div class="header-end"><span class="label">Design document · Zamp take-home · PS-2 Operations</span></div>
</header>

<section class="hero">
<div class="hero__copy">
<h1>Vendor onboarding, from submission to approval.</h1>
<p class="lede">A rule-based process that reads a vendor's details and documents, runs every check against a named authority or our own records, and ends every onboarding with a clear status and visible reasons.</p>
<div class="meta">Devaj Rathore · 26 Nov 2026 · Revised 2 Dec 2026 · Describes the system with every open issue done</div>
</div>
<div class="art"><div class="float">

<ul>
<li>{status("approved", "Approved")}</li>
<li>{status("action", "Action needed")}</li>
<li>{status("review", "Under review")}</li>
<li>{status("rejected", "Rejected")}</li>
<li>{status("pending", "Auto-closed")}</li>
</ul>
</div></div>
</section>

<div class="kpis">
<div class="kpi kpi--cream"><span class="label">Pipeline stages</span><span class="num">6</span></div>
<div class="kpi kpi--olive"><span class="label">Named checks</span><span class="num">{N_CHECKS}</span></div>
<div class="kpi kpi--indigo"><span class="label">Reference lists</span><span class="num">3</span></div>
<div class="kpi kpi--blue"><span class="label">Vendor languages</span><span class="num">4</span></div>
</div>

<section class="split">
<div><span class="label">Contents</span></div>
<div class="toc"><div><span>Problem and goal</span><span class="label">01</span></div><div><span>Key decisions</span><span class="label">02</span></div><div><span>Users and roles</span><span class="label">03</span></div><div><span>Architecture</span><span class="label">04</span></div><div><span>Submission fields (all countries)</span><span class="label">05</span></div><div><span>Rules engine</span><span class="label">06</span></div><div><span>The verification run in detail</span><span class="label">07</span></div><div><span>Workflows (in build order)</span><span class="label">08</span></div><div><span>Edge cases</span><span class="label">09</span></div><div><span>Data model</span><span class="label">10</span></div><div><span>Dashboard and analytics</span><span class="label">11</span></div><div><span>Testing workflow</span><span class="label">12</span></div><div><span>Demo workflow</span><span class="label">13</span></div><div><span>Known limits</span><span class="label">14</span></div><div><span>Dependencies</span><span class="label">15</span></div><div><span>UI decisions</span><span class="label">Appendix A</span></div><div><span>Decision log</span><span class="label">Appendix B</span></div></div>
</section>

<div class="eyebrow pagebreak"><span class="num">01</span>Problem and goal</div><h2>Verify the vendor before the first payment.</h2>
<p>Before a company can pay a vendor, someone has to verify the vendor is legitimate: company details, banking, tax registration and compliance documents must be complete, consistent and credible. Today that review is manual, the follow-up is manual, and the only audit trail is an inbox. A vendor who slips through with inconsistent details can lead to payment fraud or compliance problems.</p>
<p><b>Goal:</b> a process that takes a vendor submission and produces a clear status with every reason visible, tells the vendor exactly what is needed when it is not approved, and keeps a complete audit trail.</p>

<div class="eyebrow"><span class="num">02</span>Key decisions</div><h2>Every choice, and why.</h2>
{table(["Area", "Decision", "Why"], DECISIONS, "decisions")}

<div class="eyebrow"><span class="num">03</span>Users and roles</div><h2>Four roles, one record.</h2>
{table(["Role", "Can do"], [
    ("Vendor", "Open their secure link, email documents, fill in the (pre-filled) form, check status, set a document's type, confirm or decline documents sent from another address, submit corrections, request a full resubmission, renew a document, change language"),
    ("Reviewer", "See the tracker, the review queue and every check of every run; read evidence and diffs; approve or reject with a required note (approving past risk flags is marked as an override)"),
    ("Admin", "Everything a reviewer can, plus invite vendors and manage team members and vendor links from the team UI. A break-glass superuser is created only from the command line"),
    ("System", "Send and read email, read documents, run the pipeline, decide status, send reminders and renewals, refresh reference lists, keep the archive summary, log every action"),
])}

<div class="eyebrow"><span class="num">04</span>Architecture</div><h2>One Django app, three outside services.</h2>
<div class="fig">{D_ARCH}</div>
<ul>
<li><b>Django app</b> runs as a Docker image on Render (python:3.12-slim + Tesseract). It serves the vendor pages (form, correction, status, renewal), the team UI (tracker, vendor page, step-through, review queue, audit trail, analytics, check catalogue, team) and the Django admin as the raw data view.</li>
<li><b>Document reader</b> reads every attachment at intake: the PDF text layer with pypdf, or Tesseract OCR for images and scanned PDFs (pages rendered with pypdfium2). It keeps only the fields read.</li>
<li><b>Gmail API</b> sends every email and reads the inbox for vendor replies, over HTTPS because Render's free tier blocks SMTP ports. The files stay in Gmail. The Google OAuth app is a web client, published to "In production"; in "Testing" mode the refresh token expires after 7 days.</li>
<li><b>Postgres</b> holds vendors, versioned submissions, check results, decisions, the audit log, document hashes and readings, the archive summary and the reference lists. No file bytes are stored.</li>
<li><b>Rules engine</b> reads reference lists from Postgres and its fixed tables from code, so a run never touches the network.</li>
<li><b>Daily job</b> refreshes the reference lists, sends reminders, final warnings and renewals, auto-closes silent onboardings, lapses expired documents, expires sender holds and reads the inbox. GitHub Actions calls it at 09:00 IST; each step is idempotent and a failing step doesn't stop the rest.</li>
<li><b>Deploy:</b> every deploy runs <code>migrate</code>, then a seed step that creates the admin from environment variables if missing, imports the reference lists and loads the fixture vendors into an empty database. The free database is recreated monthly, so the live data is disposable.</li>
</ul>

<div class="eyebrow"><span class="num">05</span>Submission fields (all countries)</div><h2>One schema for every country.</h2>
<p>One schema covers every vendor. The country of registration selects a <b>rule pack</b> that decides which identifiers and documents are required and how they are validated. India is the first full rule pack; a generic pack covers other countries.</p>
{table(["Section", "Fields", "Notes"], FIELDS)}
<h3>Pre-filled from documents</h3>
<p>When the documents arrive first, the form opens pre-filled from what they say. Only values read cleanly and passing their format check are used; if two documents disagree the field stays blank. Nothing is submitted automatically.</p>
{table(["Document", "Fields it fills"], PREFILL, "wrap")}

<div class="eyebrow"><span class="num">06</span>Rules engine</div><h2>Six stages, every check named.</h2>
<p>A verification run starts only once everything asked for is in: before the first decision, the form and the first documents email (whichever arrives last); while action is needed, every item on the fix list. Inputs that complete nothing are stored and wait. Under review, a new or retyped document re-runs at once; after a final status nothing re-runs. A declined or expired sender hold forces a run immediately. Every run executes all six stages on the <b>complete</b> submission and records what triggered it and the rules version it used.</p>
<p>Each check returns <i>pass</i>, <i>n/a</i> (not applicable, with the reason), <i>warn</i>, <i>fix</i>, <i>review</i> or <i>reject</i>, with a reason, the inputs it read, its evidence and the fields it flags.</p>
<div class="fig">{D_PIPE}</div>
{table(["Stage", "Check", "If it fails"], RULES)}

<h3>Reading documents</h3>
<p>Every attachment is read at intake, when it is downloaded to hash it. A PDF with a text layer is read with pypdf; images and scanned PDFs go through Tesseract (LSTM, <code>eng</code>, pinned version), at most 3 pages a file, downscaled to about 2000 px, with a 20-second limit. A file that can't be read (blurry, handwritten, too large, timed out) is "not read" with the reason, so its document checks are n/a, never a silent pass. Field patterns and type markers (e.g. "Permanent Account Number", "Form GST REG-06", "UDYAM") live in the rule pack.</p>
{table(["Document", "Read", "Checked against the submission"], READING, "wrap")}
<p>A file is filed as the type its text reads as when its name said another type (or none) and it carries none of that type's markers; the vendor is told, and a type the vendor picks on the status page is never changed. The comparison checks skip a document that doesn't read as its own type (it is asked for again instead). A bank proof's IFSC, SWIFT and MICR count only when the document prints them; the account number must be there. OCR may split a PAN, GSTIN or IFSC with a space, which is joined back.</p>
<p>Outcomes: the wrong type of document is a <b>fix</b>; a field mismatch or suspicious metadata is <b>review</b>, with what was read shown next to what was declared. Reading never rejects on its own, because OCR confuses 0/O and 1/I. For a field pre-filled from a document and left unchanged, "declared = read" proves nothing; the evidence says so, and the cross-document, duplicate and reuse checks carry the weight. A pre-filled value the vendor changed is shown to the reviewer.</p>

<h3>Reference lists</h3>
{table(["List", "Source and content", "Used by"], LISTS, "wrap")}
<p>The daily job imports a list only when its source changed (a new IFSC release tag, a different OFAC download) and stores each import as a dated version; only the current version keeps its rows. A failed refresh keeps the last good version and is audited. Checks record the version they used. With no list imported (a fresh database that couldn't reach the source), an IFSC is checked for its format only and names aren't screened; the check says so in its note and the telemetry shows the list missing. With no GST registry imported, a GSTIN isn't looked up, and the check says so. The GST registry is simulated: GSTN has no free, open API, so a CSV in the repo stands in for it. A PAN or CIN is not confirmed against a registry: no free, open registry API exists.</p>

<h3>Matching rules</h3>
<ul>
<li><b>Names</b> are normalised (case, punctuation, "M/s", legal suffixes) and must use English letters A–Z only (no accents or other scripts). When two names are compared (account holder, names read from documents), a fixed abbreviation list is written out too, such as Tech/Technologies, Intl/International; sanctions keys don't use it, so the stored list versions stay valid. Holder names never use fuzzy matching.</li>
<li><b>Sanctions</b> match exactly after normalising, ignoring word order; a near match also goes to review with its score. A near match is word by word: each word of a listed name matches its own word of the vendor's name, as it is or (4+ letters) by a Jaro-Winkler score of at least 0.92 (rapidfuzz) or one edit, so an added word ("Rosneft Trading") or one changed letter ("Bank Melat", "Kuba") is caught. A one-word listed name must match as it is: matched loosely, single words pulled in ordinary names ("Global" ~ GLOBALTEC, "Sons" ~ SONIS). A listed word that appears twice needs two words in the vendor's name, so "Ahmed Khan" doesn't match "AHMED, Ahmed". The score is the weakest word's, and the evidence says how each name matched (exact, all words, similar). Comparing whole names sent about 1 in 9 ordinary company names to review ("Royal Enterprises" ~ "LORA ENTERPRISES"). Names shorter than 5 letters are skipped. A hit is never a rejection.</li>
<li><b>Contacts</b> are normalised before comparing: phones to E.164 with phonenumbers, using the vendor's country of registration (+91 98… = 098…); emails lower-cased, with <code>+tags</code> dropped and dots dropped for gmail.com / googlemail.com; addresses with Rd, St, Ave, Flr, Opp, Nr and Bldg written out.</li>
<li><b>Duplicates</b> count only each other vendor's latest version. A bank account is the account number (leading zeros ignored) plus the bank (IFSC characters 1–4, SWIFT characters 1–6, routing number or sort code). <code>RISK_PREVIOUSLY_REJECTED</code> counts only vendors rejected before this one was invited, so an original vendor is never flagged by the copycat it got rejected.</li>
<li><b>Changes</b> compare with every earlier version; going from blank to filled is not a change. Documents-only runs don't count as resubmissions.</li>
<li>Only stage 5 queries the database.</li>
</ul>

<h3>How the final status is decided</h3>
<div class="status">
<div class="result result--rejected">{status("rejected", "Rejected")}<br>Any check returned reject.</div>
<div class="result result--review">{status("review", "Under review")}<br>No rejects, at least one review. Active reviewers are alerted (active admins if no reviewer is active), only when the vendor enters review.</div>
<div class="result result--action">{status("action", "Action needed")}<br>Only fix items. The vendor is emailed every item with the reason and a correction link.</div>
<div class="result result--approved">{status("approved", "Approved")}<br>Everything passed or was n/a. Warnings (a document expiring within 30 days) are listed in the approval email.</div>
</div>
<p>The decision records the checks that set the status (e.g. "Under review because of <code>CROSS_HOLDER_NAME</code>, <code>RISK_DETAILS_CHANGED</code>"). Before any decision a vendor is <b>invited</b> (no form yet) or <b>submitted</b> (form in, waiting for documents); the status page is live from the invite and shows every stage as waiting. A vendor silent for 14 days is <b>auto-closed</b>.</p>
<p><b>Re-run principle:</b> a run re-validates every field and every document, and re-runs the risk checks against the database as it is now. Each run is stored as a new version (initial, correction, full resubmission, documents or renewal), so the system can compare it with every earlier one.</p>

<div class="eyebrow"><span class="num">07</span>The verification run in detail</div><h2>Every check, and the authority behind it.</h2>
<p>What happens between something arriving and a status, and which authority or source stands behind every check.</p>
<div class="fig">{D_RUN}</div>
<ul>
<li><b>Trigger:</b> the form, a documents email, a correction, a full resubmission, a renewal date, a sender-hold expiry or a lapse. The run records which one.</li>
<li><b>Intake:</b> the email is matched to the vendor by reference and sender; each file is checked for its format, hashed and read (text layer or OCR). What was read goes into the archive summary straight away.</li>
<li><b>Gate:</b> the run starts only when everything asked for is in; otherwise the input is stored and waits. A declined or expired sender hold skips the gate.</li>
<li><b>Snapshot:</b> the merged submission, its documents and their readings, plus the reference list versions in use, are fixed for the run, so every check sees the same data.</li>
<li><b>Stages 0–5:</b> every check runs, in order, and records its outcome (pass, n/a, warn, fix, review, reject), the inputs it read, its evidence and duration. Only stage 5 queries the database.</li>
<li><b>Decide and record:</b> reject beats review beats fix. The version, every check result, the decision with the checks that set it, the rules version and the audit events are written in one transaction; then the email goes out.</li>
</ul>
<h3>What each kind of check can prove</h3>
{table(["Kind", "Proves", "Doesn't prove"], KINDS, "wrap")}
<h3>Every check and the authority behind it</h3>
{table(["Stage", "Check", "Verifies", "Authority or source", "Kind"], [r[:4] + (kind_chip(r[4]),) for r in AUTH], "auth")}
<p>No check asks an authority live. The Income Tax Department (PAN), GSTN (GSTIN) and MCA (CIN) registries offer no free, open API. A GSTIN is looked up on a <b>simulated GST registry</b> instead: a CSV in the repo, imported like the other lists, listing fictional vendors with their names and status, so <code>CROSS_GSTIN_REGISTRY</code> behaves as a real lookup would. A PAN can still be well formed, consistent with the GSTIN and printed on a matching PAN card, and not be confirmed as issued and active.</p>

<div class="eyebrow"><span class="num">08</span>Workflows (in build order)</div><h2>Six flows, in build order.</h2>
{flow_section(1, "Authentication", D_AUTH, [
    "Team members log in by email and set their password from an emailed link (resent at most once per 10 minutes). Roles (admin, reviewer) are the only permissions; there are no Django groups.",
    "Vendors never create accounts. Every link is signed, scoped to that vendor's own record and lasts 5 days. Form, correction and renewal links work once; status links are reusable and never cancel each other. Vendor link pages send <code>Referrer-Policy: same-origin</code>.",
    "An expired link shows a page where the vendor can request a new one, sent to the invited address only (once per 10 minutes).",
])}
{flow_section(2, "Happy path", D_HAPPY, [
    "The invite email carries the vendor's reference (e.g. <code>VND-0042</code>) and a link to the form, in the language the team picked. It suggests replying with the documents first; form first still works.",
    "Documents arrive as attachments on a reply. Each file is downloaded once at intake: its format, size and SHA-256 are recorded, and it is read (text layer or OCR). The system stores the Gmail IDs and what was read, never the file.",
    "The form opens pre-filled from the documents, each field showing its source. The run starts when both the form and the first documents email are in.",
    "The archive summary is filled at intake, for each document: file details, what the vendor declared it proves, and what was read from it. At finalisation (approved or rejected) each file is fetched again, its hash verified and the entry stamped archived. The record pack (manifest, archive summary, audit trail and the files fetched from Gmail and hash-checked) is built on demand; a file no longer in Gmail is marked missing with the date.",
    "The vendor clicks Refresh on the status page to see each stage's result; Refresh also reads the inbox for that vendor (once per 30 s). The team's “Check inbox” button does the same for everyone (once per 15 s).",
])}
{flow_section(3, "Pending and correction", D_PENDING, [
    "The correction form unlocks only the flagged fields. A correction sent before the rest of the fix list is staged and joins the next run, which re-validates the full merged submission.",
    "To change anything else, the vendor sends a resubmission request. It is granted automatically and logged.",
    "A bank account, bank identifier, PAN or GSTIN that differs from any earlier version sends the onboarding to review, even if the earlier value had been flagged to fix.",
])}
{flow_section(4, "Risk and manual review", D_RISK, [
    "Duplicates (bank account, PAN, GSTIN or national tax ID on another approved or in-progress vendor) are rejected without review. The rejection email gives one fixed generic reason, the same for every rejection and translated, plus a status link; nothing in it varies by check, note or evidence.",
    "Review flags alert the reviewers by email. The reviewer sees every check of the run (flagged first), the evidence, what was read from the documents and a side-by-side diff between versions. Every decision needs a note; approving past risk flags is marked as an override, rejecting is not.",
    "Documents from an address other than the invited one are held and a confirmation email goes to the invited address. The vendor answers Yes or No on the status page. Yes releases the files; No, or no answer within 5 days (checked at every inbox read), runs every check at once and sends the run to review.",
    "During a renewal, files from an unknown sender are held the same way. A decline or no answer runs every check at once as a renewal run, which goes to review; a renewal still missing its date or file stays open, so notices and the lapse carry on after the review. Once a vendor is approved, later runs count only holds made since that approval, so a sender a reviewer already accepted doesn't send every renewal to review. If the renewal lapses while a hold is pending, the lapse run uses the details on record and the held files stay held.",
])}
{flow_section(5, "After approval", D_AFTER, [
    "Pending vendors (invited, submitted or action needed) get one reminder after 5 days of silence, a final warning on day 12 that names the closing date, and are auto-closed on day 14. Each nudge carries fresh links and only what is still outstanding; each is sent once per silence and retried the next day if sending failed. Under review is the team's turn and is never reminded or closed.",
    "Silence runs from the vendor's last action, the last status change or a resent invite. The job closes before it warns or reminds, so a vendor already past day 14 gets no last email. Auto-close stores a system decision (“Silent for N days; auto-closed.”), sends a closing email with no link and archives, like a rejection.",
    "Renewal notices go out 30 and 7 days before an expiry date on record (one only, if first seen within 7 days). The single-use renewal link takes the new date; the file comes by email; once both are in, a renewal run checks everything, and approval sends “Renewal accepted”. A file from an approved vendor with no renewal open is stored and changes nothing.",
    "If the renewal never comes, the vendor lapses on the expiry date: <code>DOC_EXPIRY</code> fails and the vendor moves to action needed, so Flow 3, the reminders and the auto-close apply.",
    "The daily job also refreshes the reference lists and expires sender holds. <code>manage.py daily_job --at</code> runs it as of another day, for local checks and the demo only.",
])}
{flow_section(6, "Multilingual support", D_LANG, [
    "English, Hindi, Tamil and German. Every vendor page, email and fix message is translated, country names included; identifiers, file-name type words and the product name are not.",
    "The language is set on the invite and can be changed on any vendor page. The choice is saved on the vendor (and audited), so later emails follow it; messages already written keep their language, and the browser's language is never used.",
    "Names, tax IDs and bank details are entered in English letters (A–Z), as bank and tax records are, and the form says so in the vendor's language. The form refuses a legal name, trade name or account holder in another script with a translated error; tax IDs and bank details are left to the format checks. Rules are language-neutral, and the team always sees English.",
])}

<div class="eyebrow"><span class="num">09</span>Edge cases</div><h2>Five cases the happy path can't handle.</h2>
<div class="edge"><h3><span class="label">1</span>Valid alone, contradictory together</h3><div class="kv">
<div>Scenario</div><div>The PAN and GSTIN both pass format checks, but the PAN embedded in the GSTIN (characters 3–12) is not the declared PAN.</div>
<div>Why it matters</div><div>Field-by-field validation passes. Only cross-referencing catches it: a typo, or details borrowed from two different entities.</div>
<div>Expected</div><div>Stage 3 returns <b>review</b> → Pending: under review. The reviewer sees both values side by side.</div></div></div>
<div class="edge"><h3><span class="label">2</span>Bank holder name vs company name</h3><div class="kv">
<div>Scenario</div><div>(a) Bank says "ACME TECHNOLOGIES PRIVATE LIMITED", form says "Acme Technologies Pvt Ltd". (b) Bank account is held by an individual, "Rahul Sharma".</div>
<div>Why it matters</div><div>An exact match wrongly blocks honest vendors; a loose match lets third-party accounts through.</div>
<div>Expected</div><div>(a) Names match after normalising case, punctuation and legal suffixes → pass. (b) No match → <b>review</b>.</div></div></div>
<div class="edge"><h3><span class="label">3</span>Resubmission quietly swaps the bank account</h3><div class="kv">
<div>Scenario</div><div>Version 1 is pending for a missing GST certificate. The vendor requests a full resubmission, sends the certificate, and also changes the bank account.</div>
<div>Why it matters</div><div>A classic invoice-fraud pattern: a legitimate fix used to cover a change of payee.</div>
<div>Expected</div><div>Request auto-granted and logged; the resubmission waits for the certificate, then one run checks everything; stage 5 detects the bank change → <b>review</b>, with old and new details side by side.</div></div></div>
<div class="edge"><h3><span class="label">4</span>Documents from a different email address</h3><div class="kv">
<div>Scenario</div><div>An email with <code>VND-0042</code> in the subject and documents attached arrives from an address that was not invited.</div>
<div>Why it matters</div><div>Email intake can be spoofed; it can also be an honest colleague forwarding the documents.</div>
<div>Expected</div><div>Documents held, not processed. A confirmation email goes to the invited address. Yes on the status page → processed and logged; No, or no answer within 5 days → <b>review</b>.</div></div></div>
<div class="edge"><h3><span class="label">5</span>A file nobody asked for</h3><div class="kv">
<div>Scenario</div><div>Version 1 is pending for one missing item, the GST certificate. Before sending it, the vendor emails files that were not on the fix list: a newer bank letter and the optional MSME certificate.</div>
<div>Why it matters</div><div>Ignoring the files drops evidence; running on each one floods the vendor with emails. A newer file is also a quiet way to swap details if an older one stays in use.</div>
<div>Expected</div><div>The files are stored and logged; no run starts on them alone. The run the asked-for item starts takes them: the newest file of each type in place of the older one, every check run on them like any other document.</div></div></div>
<h3>Also handled</h3>
{table(["Case", "Result"], [
    ("The wrong document under the right name", "Fix: re-typed or asked for again"),
    ("A document whose PAN, GSTIN or account differs from the form", "Review, read and declared side by side"),
    ("A certificate last saved by an image editor", "Review"),
    ("Same account at another vendor, quoted with another branch's IFSC", "Reject"),
    ("An IFSC that doesn't exist", "Fix"),
    ("Details from a vendor rejected earlier", "Review"),
    ("Same file, or the same IDs in a re-saved file, as another vendor", "Review"),
    ("One file sent as two document types", "Fix"),
    ("Phone, email or address shared with another vendor", "Review"),
    ("Name on the OFAC list, or a near match", "Review"),
    ("Bank account abroad; bank details pointing to another country", "Review / fix"),
    ("A renewal that never comes", "Approved → action needed on the expiry date"),
], "wrap")}

<div class="eyebrow"><span class="num">10</span>Data model</div><h2>Append-only, versioned, traceable.</h2>
{table(["Table", "Holds"], MODEL)}
<p>Records are append-only: versions, check results, decisions, readings, archive entries, emails and audit events are never edited. Every <code>created_at</code> comes from one controllable clock, and anything sorted by time also sorts by id, as frozen time can give two records the same timestamp.</p>

<div class="eyebrow"><span class="num">11</span>Dashboard and analytics</div><h2>Every number comes from the records.</h2>
{table(["Group", "Metrics"], [
    ("Pipeline", "Onboardings by status (approved, action needed, under review, rejected, auto-closed) · approval rate · first-time-right rate"),
    ("Speed", "Median time from invite to decision · median vendor response time · median reviewer response time"),
    ("Problems", "Most common failure reasons · fraud signals caught (duplicates, bank swaps, unknown senders) · resubmissions per vendor"),
    ("Telemetry", "Time per pipeline stage · emails sent and failed · Gmail API errors · documents read vs not read · each reference list's date, with a warning when a refresh is overdue"),
])}
<p>The tracker lists every vendor with its status and stage counter. The vendor page shows every version, the archive section and the audit trail, which can be exported as a <code>.log</code> file. For every run, the step-through shows:</p>
<ul>
<li>for each check: its plain-language rule, the inputs and documents it read, the list version or text source, its outcome (n/a included) and evidence with readable labels;</li>
<li>for the run: what triggered it, what changed since the last run, which checks set the status, the rules version, and counts per outcome per stage.</li>
</ul>
<p>A check catalogue lists every check with its stage, rule, possible outcomes and rule packs. A run can be exported as JSON, and is included in the record pack. Internal notes and evidence are never shown to vendors.</p>

<div class="eyebrow"><span class="num">12</span>Testing workflow</div><h2>Every check tested, time included.</h2>
<div class="fig">{D_TEST}</div>
<ul>
<li><b>Unit tests</b> for every check, with valid and invalid examples (PAN, GSTIN check digit, IFSC, IBAN with its length, name normalisation).</li>
<li><b>Fixture vendors:</b> 11, a clean one per pack and one per edge case 1–4, loaded with <code>load_fixtures</code> through the real pipeline and the fake Gmail. Edge case 5 has no fixture vendor; the end-to-end suite covers it.</li>
<li><b>End-to-end</b> runs the happy path and edge cases 1–5 locally with Gmail replaced by a fake inbox and outbox, against a real Postgres.</li>
<li><b>Time travel:</b> every timestamp follows one controllable clock, so the daily job is tested at days 5, 12 and 14 and around expiry dates.</li>
<li><b>Evasion tests:</b> one table of attacks, each row naming the check that catches it and the expected outcome.</li>
<li><b>Document tests:</b> for every document type a match, a mismatch and an unreadable file; a clean scan, a skewed photo and a blank page for OCR (skipped where Tesseract isn't installed). Documents first and form first reach the same run.</li>
<li><b>Reference lists</b> use fixed small versions in tests, never the network.</li>
<li><b>Running the suite:</b> while working, each commit needs only the affected tests (pytest-testmon); the full suite runs once before a push. It runs in parallel (pytest-xdist, one test database per worker) and loads the fixture vendors once per test file.</li>
<li><b>Live smoke test</b> on Render with real Gmail before submission.</li>
</ul>

<div class="eyebrow"><span class="num">13</span>Demo workflow</div><h2>Five minutes, one edge case.</h2>
<div class="fig">{D_DEMO}</div>
<ul>
<li>Under 5 minutes, narrated, no slides: happy path first, then one edge case (bank swap), then the dashboard.</li>
<li>Each pipeline stage can be stepped through on the dashboard, so the evaluator sees every check run.</li>
<li>The seeded fixture vendors fill the dashboard, so the history is never empty.</li>
<li>Open the site two minutes before recording: Render's free tier takes about a minute to wake up.</li>
</ul>

<div style="break-inside:avoid"><div class="eyebrow"><span class="num">14</span>Known limits</div><h2>What this system can't prove.</h2>
{table(["Limit", "What it means"], [
    ("Registries", "A PAN or CIN is not confirmed against a government registry; a GSTIN is looked up only on a simulated registry (a CSV of fictional vendors), so a real GSTIN outside it is asked to be fixed"),
    ("Files", "Files live only in Gmail; if an email is deleted, the archive summary keeps the record but the file is gone"),
    ("Reading", "OCR misreads poor scans and can't read handwriting; such files are “not read” and their document checks are n/a"),
    ("Render free Postgres", "Expires 30 days after creation (14-day grace); 1 GB; no backups. Recreated monthly; the live data is disposable"),
    ("Render free web service", "Spins down when idle; about a minute to wake up; 512 MB RAM"),
    ("Gmail", "OAuth app published to “In production” to avoid 7-day token expiry; daily sending limits apply"),
])}</div>

<div class="eyebrow"><span class="num">15</span>Dependencies</div><h2>Everything it runs on.</h2>
<p>Everything the system needs to run, build or decide. Reference lists count as dependencies: a check's result depends on the version it read.</p>
{table(["Kind", "Dependency", "Notes"], DEPENDENCIES)}

<div class="eyebrow pagebreak"><span class="num">Appendix A</span>UI decisions</div><h2>Where the UI departs from the study.</h2>
<p>An addendum to <code>Zamp_Design_Study.pdf</code>: where the product UI departs from the study, or adds what the study's component kit doesn't cover.</p>
{table(["Area", "Decision", "Study"], UI)}

<div class="eyebrow"><span class="num">Appendix B</span>Decision log</div><h2>Every decision since 26 November.</h2>
<p>Every decision made since the first version of this document, and where it now lives.</p>
{table(["Decision", "Section"], LOG, "wrap")}
<div style="break-inside:avoid"><div class="eyebrow"><span class="num">Credits</span></div><h2>Built on open data and software.</h2>
<ul class="credits">
<li><a href="https://sanctionslist.ofac.treas.gov/">OFAC SDN list</a> (US Treasury) for sanctions screening</li>
<li><a href="https://github.com/razorpay/ifsc">Razorpay IFSC</a> releases for the RBI bank branch list</li>
<li><a href="https://github.com/tesseract-ocr/tesseract">Tesseract</a> for OCR, <a href="https://github.com/py-pdf/pypdf">pypdf</a> for PDF text</li>
<li><a href="https://cldr.unicode.org/">Unicode CLDR</a> for country names in Hindi, Tamil and German</li>
<li><a href="https://vercel.com/font">Geist</a> fonts (SIL Open Font License)</li>
</ul>
<p class="credits-note">The UI follows the idiom of <a href="https://zamp.ai">zamp.ai</a> for the case study; Zamp's name, logo and marks belong to Zamp.</p></div>
<footer class="site-footer">
<div class="site-footer__top"><span class="mark">{MARK}<span>Vendor Onboarding</span></span></div>
<div class="site-footer__credit"><span class="built">Built by Devaj Rathore with {INVADER}</span>
<span class="credit-links"><a href="https://github.com/mesonicDEVAJ18">GitHub ↗</a><a href="https://www.linkedin.com/in/devajrathore">LinkedIn ↗</a></span></div>
</footer>
</body></html>"""

(HERE / "design.html").write_text(html, encoding="utf-8")
print("ok", len(html))
