# Domain: rules, data and workflows

Moved from [AGENTS.md](../AGENTS.md), which is the entry point. If this file and the PDFs disagree, the PDFs win.

## What the submission must do

From `Zamp Case Study.md`:

1. **A link to the working process, live and runnable.** It must accept a real input, run it through the logic and produce a real output.
2. **A simple UI that shows each stage as it runs.**
3. **A dashboard of past runs.**
4. **A demo video of 5 minutes or less**, screen-recorded with a real voice (no AI voice). It covers the happy path and at least one edge case, narrated, with no slides or editing.

If the submission moves forward, it is demoed live in a follow-up interview.

## Rules engine

Every submission, whether the first or the fifth, runs through all six stages on the **complete** submission.

| Stage | Check | If it fails |
|---|---|---|
| **0 · Intake** | Email matched to the onboarding by reference (`VND-0042`) and sender | Unknown sender → documents **held**, confirmation sent to the invited address; **review** if declined or unanswered in 5 days |
| | Attachments identified by a type word in the file name (or the vendor's choice on the status page) | Unrecognised file → **fix** |
| | Each file is a PDF, JPEG or PNG by its bytes, not empty, under the size limit (`INTAKE_FILE_CONTENT`) | **fix** |
| **1 · Completeness** | Required fields for the country's rule pack | **fix** |
| | Required documents present | **fix** |
| **2 · Format** | Tax IDs by type (PAN `ABCDE1234F`; GSTIN pattern and check digit) | **fix** |
| | Bank identifier (IFSC pattern and on the RBI IFSC list, SWIFT 8 or 11 characters); IBAN mod-97 and its country's length | **fix** |
| | Both account number entries match; email and phone format | **fix** |
| **3 · Cross-field** | PAN inside the GSTIN (characters 3–12) matches the declared PAN | **review** |
| | GSTIN state code matches the address state | **fix** |
| | GSTIN on the simulated GST registry (`CROSS_GSTIN_REGISTRY`, #99): not listed | **fix** |
| | … cancelled or suspended, or registered to another name | **review** |
| | PAN 4th letter matches the entity type (C company, P individual, F firm, T trust, H HUF, A AOP, B BOI, G government, L local authority, J artificial juridical person) | **fix** |
| | Account holder name matches the legal or trade name after normalising (a fixed abbreviation list, never fuzzy) | **review** |
| | PAN 5th letter is the first letter of the company's or firm's name (`CROSS_PAN_NAME`) | **review** |
| | IBAN prefix and bank identifier point to the declared bank country (`CROSS_BANK_COUNTRY`) | **fix** |
| | Bank account in another country than the company's registration (`CROSS_BANK_ABROAD`) | **review** |
| **4 · Documents** | Document expired, or expiry date missing where required | **fix** |
| | Expires within 30 days | **warn** (passes; listed in the approval email; the daily job sends the renewal notices) |
| | One file sent as two document types (`DOC_REUSED`) | **fix** |
| | The PAN card, GST certificate and bank proof carry the declared PAN, GSTIN, account and IFSC; MICR fits the IFSC (`DOC_IDS_MATCH`, read at intake) | **review** |
| | The file's text carries its type's markers (`DOC_TYPE_MATCH`); re-typed at intake → the type its name claimed is asked for, unless one is already in | **fix** |
| | Names, business type, address state, TRC country and tax ID read = declared (`DOC_DETAILS_MATCH`) | **review** |
| | Expiry read from the insurance certificate or TRC = the date on the form (`DOC_EXPIRY_MATCH`) | **review** |
| | The PAN card's PAN is inside the GST certificate's GSTIN (`DOC_CROSS_MATCH`) | **review** |
| | A certificate last saved by an image or online PDF editor (`DOC_METADATA`) | **review** |
| **5 · Risk** | Bank account already belongs to another vendor | **reject** |
| | PAN or GSTIN already belongs to another vendor | **reject** |
| | Bank account, PAN or GSTIN from a vendor rejected earlier (`RISK_PREVIOUSLY_REJECTED`) | **review** |
| | A document file (SHA-256) another vendor already sent (`RISK_DOCUMENT_REUSED`) | **review** |
| | An identifier read from this vendor's documents also in another vendor's documents (`RISK_DOCUMENT_IDS_REUSED`) | **review** |
| | Phone (E.164), contact email (tags and Gmail dots ignored) or address (abbreviations written out) shared with another vendor (`RISK_SHARED_CONTACT`) | **review** |
| | Legal name, trade name or account holder on the OFAC SDN list, exactly or nearly (word by word) (`RISK_SANCTIONS`) | **review** |
| | Bank account, bank identifier, PAN or GSTIN changed from any earlier version (`RISK_DETAILS_CHANGED`) | **review** |
| | More than 3 corrections or full resubmissions (`RISK_RESUBMISSIONS`) | **review** |

Stages are numbered **0–5** in code. The UI may show a counter such as `6/6 RISK`, as the design study does.

Name normalisation ignores case, punctuation and legal suffixes, and name matching also writes out a fixed abbreviation list (`names.ABBREVIATIONS`: Tech, Intl, Mfg, Engg, Inds…; never fuzzy). "ACME TECHNOLOGIES PRIVATE LIMITED" matches "Acme Technologies Pvt Ltd" and passes, and so does "ACME TECH PVT LTD". An account held by an individual such as "Rahul Sharma" doesn't match the company name, so it goes to review.

### Deciding the status

Check from the top; the first rule that applies sets the status.

| Status | When | What happens |
|---|---|---|
| **Rejected** | Any check returned `reject` | Rejection email with one fixed generic reason and a status link; the record pack is archived |
| **Pending: under review** | No rejects, at least one `review` | The team is alerted by email. The reviewer sees the evidence and any diff between versions, adds notes, and can override to approve or reject. Then the result email goes out and the record is archived. |
| **Pending: action needed** | Only `fix` items | The vendor is emailed every fix item with its reason and a correction link |
| **Approved** | Everything passed | Approval email, then archive. Warnings (such as a document expiring soon) are attached. |

## Country rule packs and submission schema

One schema covers every vendor. The country of registration selects a **rule pack**, which decides the required identifiers and documents and how they are validated. **India** is the first full pack, and a **generic** pack covers other countries. A new country means a new rule pack, not a schema change.

| Section | Fields | Notes |
|---|---|---|
| Company | Legal name · trade name (optional) · entity type (company, LLP/partnership, sole proprietor, individual, trust, HUF, AOP, BOI, government, local authority, artificial juridical person, other) | Entity type feeds the cross-field checks; names A–Z only |
| | Country of registration · state/region · address · postal code | Country selects the rule pack |
| | Company registration number | Required or optional by rule pack |
| | Contact name · phone (international format) · contact email | Email is the invited address and cannot be edited |
| Tax | One or more pairs of *type + value* | India: PAN required; GSTIN required unless not GST-registered, in which case a declaration is needed. Generic pack: national tax ID + tax residency certificate |
| Bank | Bank country · account holder name · currency | Holder name is matched against the legal or trade name |
| | Account number or IBAN, entered twice | Both entries must match |
| | Bank identifier: *type + value* (IFSC, SWIFT, routing number, sort code…) | The rule pack decides which type is required |
| Documents | Each document: type + expiry date where it applies; files arrive as email attachments | India: PAN card, GST certificate or declaration, cancelled cheque or bank letter. MSME and insurance are optional |

## Roles

| Role | Can do |
|---|---|
| Vendor | Open their secure link, fill in the form, email documents, check status, submit corrections, request a full resubmission |
| Reviewer | See flagged onboardings, read evidence and diffs, add notes, approve or reject with an override |
| Admin | Everything a reviewer can, plus invite vendors and manage team members and vendor links (the Team page) |
| System | Send and read email, run the pipeline, decide status, send reminders, archive documents, log every action |

## Workflows, in build order

**Build order:** Auth → happy path → pending and correction → risk and manual review → after approval → multilingual. Each flow builds on the one before, so finish each one end to end before starting the next.

**GitHub issues** are titled `phase.step · Title` in build order (phase 0 setup, 1–6 the flows, 7 ship). Work them in prefix order. The stage step-through and the tracker come right after Flow 2, analytics after Flow 4, each piece of test infrastructure where it is first used, and Deploy to Render just before the live smoke test.

1. **Authentication.** Team members log in with email and password through Django auth, and the role check scopes the dashboard. Vendors open a link from an email, the token is checked (signed and not expired), and they see only their own form and status page. An expired link leads to a request for a new one.
2. **Happy path.** The admin invites a vendor (name, email, language). The invite goes out through the Gmail API with the vendor's reference (`VND-0042`) and a form link. The vendor fills in the HTML form and replies to the email with the documents attached. The system reads the inbox, stores the Gmail references, runs stages 0–5 and decides the status. It then sends the approval email, archives the attachments by downloading them from Gmail, and the onboarding appears on the dashboard, logged and audited.
3. **Pending and correction.** A status of fixable issues sends a pending email listing what to fix and why. The correction form shows only the flagged fields. A new version is stored, and the full pipeline re-runs. For any other change, the vendor sends a resubmission request. It is auto-granted and logged, and opens the full form. The full pipeline re-runs, and any Bank, PAN or GSTIN change goes to review.
4. **Risk and manual review.**
   - *Hard fraud signal:* a duplicate is rejected without review, the rejection email gives one fixed generic reason and a status link, and the record pack is archived.
   - *Suspicious:* a risk flag (such as a bank swap) emails an alert to the team. The reviewer adds notes and can override, then the result email goes out and the record is archived.
   - *Unknown sender:* the documents are held, not processed, and a confirmation email goes to the invited address. If the vendor confirms, processing resumes and is logged. If they decline or don't reply, it goes to review.
5. **After approval (the daily job).** For pending vendors, a reminder goes out after 5 days with no reply, a final warning naming the closing date on day 12, and the onboarding is auto-closed after 14 days of silence, logged and audited. For approved vendors, the job watches expiry dates and sends a renewal email before a document expires. The new document is emailed as before and goes through the full pipeline.
6. **Multilingual.** The language is set on the invite and can be switched on the form at any time. The form, status page and emails are translated with Django i18n. Identifiers stay in English letters, the rules are language-neutral, and the team view is always English.

### Edge cases that must always work

| # | Scenario | Expected |
|---|---|---|
| 1 | PAN and GSTIN both pass format checks, but the PAN embedded in the GSTIN (characters 3–12) is not the declared PAN | Stage 3 → **review** (Pending: under review); the reviewer sees both values side by side |
| 2 | Bank holder name vs company name: (a) "ACME TECHNOLOGIES PRIVATE LIMITED" vs "Acme Technologies Pvt Ltd"; (b) "Rahul Sharma" | (a) pass after normalising; (b) **review** |
| 3 | Version 1 is pending for a missing GST certificate. The vendor requests a full resubmission, sends the certificate *and* changes the bank account | Request auto-granted and logged; full pipeline re-runs; stage 5 detects the bank change → **review**, with the old and new details side by side |
| 4 | An email with `VND-0042` in the subject and documents attached arrives from an address that wasn't invited | Documents held; confirmation sent to the invited address. Confirmed → processed and logged; declined or no reply → **review** |
| 5 | While pending for one item (a missing GST certificate), the vendor emails files nobody asked for: a newer bank letter, an optional MSME certificate (added with the user after 12.1) | Stored and logged (`pipeline.waiting`), no run on their own; the run that the asked-for item starts takes them, the newest file of each type in place of the older one, and checks them like any other |

## Data model

| Table | Holds |
|---|---|
| `User` | Django user + role (admin or reviewer) |
| `Vendor` | Reference (e.g. `VND-0042`), invited email, language, current status |
| `Submission` | Vendor, version number, kind (initial / correction / full resubmission / documents / renewal), all field values, each field's source (pre-filled from a document, edited after pre-fill, typed), changed fields |
| `CheckResult` | Submission, stage, check code, outcome (pass / n/a / warn / fix / review / reject), vendor message, internal note, evidence, inputs read (fields, documents and how each was read, list versions, database), flagged fields, duration (µs) |
| `Decision` | Submission, status, decided by (system or reviewer), notes, override flag |
| `RunRecord` | One per verification run (#95), written with its results: trigger, actor, source (the emails that brought its documents, the staged corrections it took, the sender hold it answers), rules version, the status rule that applied, the checks that set it, coverage {stage: {outcome: count}} |
| `DocumentReading` | One per document, written at intake: read / not read + reason, source (text layer / OCR), engine version, pages, PDF metadata, identifiers and fields read, type read, the file name's type when re-typed; never the image or the text |
| `Document` | Type, Gmail message + attachment IDs, file hash, size and format (from its bytes), held flag, version it fed into, archived (hash verified) at, last verified in Gmail / missing since; never the file |
| `ArchiveEntry` | The archive summary of one document for one run (append-only): file details, what the vendor declared it proves, how it was read, each field read vs declared, checks across documents and other vendors |
| `EmailLog` | Direction, kind, Gmail message / thread ID, sender, time, delivery status or error |
| `AccessToken` | Vendor, purpose (form / correction / status / renewal), hashed token, expiry, used at |
| `ResubmissionRequest` | Vendor, fields requested, reason, granted at, the full resubmission it opened |
| `StagedCorrection` | A correction or full resubmission waiting for the rest of the fix list: decision answered, values, changed fields, grant, the run that took it |
| `SenderHold` | Documents from an unknown sender: vendor, the email, sender, status (pending / confirmed / declined / expired), answered at |
| `Renewal` | An approved vendor's dated document up for renewal: type, expiry date on record, status (open / done / lapsed), notices sent, new expiry date, the renewal run |
| `ReferenceList` | One dated version of OFAC SDN, RBI IFSC or the simulated GST registry (#99; rows in `GstinEntry`: GSTIN, legal and trade name, state, status, registered on): source, source version (release tag or SHA-256), the list's date, rows, current / superseded, imported and last checked; rows in `SanctionEntry` (name, alias, normalised key) and `IfscEntry` (IFSC, bank, branch, city, state, MICR), kept only for the current version |
| `AuditEvent` | Actor (system / reviewer / vendor), action, object, before / after values, time |

## Dashboard and analytics

| Group | Metrics |
|---|---|
| Pipeline | Onboardings by status (approved, action needed, under review, rejected, auto-closed) · approval rate · first-time-right rate |
| Speed | Median time from invite to decision · median vendor response time · median reviewer response time |
| Problems | Most common failure reasons · fraud signals caught (duplicates, bank swaps, unknown senders) · resubmissions per vendor |
| Telemetry | Time per pipeline stage · emails sent and failed · Gmail API errors |

- The **onboarding tracker** lists every vendor with its current status, version history and audit trail, and can be filtered by status and date.
- **Analytics** (issue 4.6, `onboarding/analytics.py`, `/analytics/`, `analytics_view`, team only, both roles) computes every number from the records on each load; empty data shows an empty state, never a made-up number. Definitions:
  - **Approval rate**: approved out of finished (approved + rejected + auto-closed). **First-time-right**: vendors whose first `Decision` was the system's approval, out of every vendor with a decision.
  - **Invite to decision**: invite (`Vendor.created_at`) to the first final decision (as the tracker KPI). **Vendor response**: each request (the invite, every `action_needed` decision) to the vendor's next audit event with actor `vendor`; unanswered requests don't count. **Reviewer response**: the start of an unbroken run of `under_review` decisions to the reviewer's `Decision`. Each is a median with its n.
  - **Failure reasons**: fix/review/reject `CheckResult` rows by code, top 10 by distinct vendors (runs alongside). **Fraud signals** (distinct vendors): duplicates (`RISK_DUPLICATE_BANK`/`_TAX_ID`), bank swaps (`RISK_DETAILS_CHANGED`), unknown senders (`SenderHold`, by status); the other stage-5 flags are listed below them. **Resubmissions**: correction + full-resubmission versions per vendor with a form in (0, 1, 2, 3, 4+).
  - **Time per stage**: each run's summed `duration_us` per stage, median and max across runs (ms). **Emails**: outbound `EmailLog` by kind, sent vs failed. **Gmail API errors**: every failed `EmailLog`, sending (out) or reading the inbox (in), with the 5 latest. **Documents read** (`documents_read()`): every document's `DocumentReading`, read by PDF text layer or OCR vs not read, the 5 commonest not-read reasons, and documents with no reading (stored before reading existed, or outside intake). **Reference lists** (#88): each list's version, rows, imported and last checked, its last failed refresh, and a red "Overdue" chip when the last good check is older than `REFERENCE_LIST_OVERDUE` (2 days) ("Missing" with no version).
  - Bars use `.bars` / `.bar` (`theme.css`, shown on `/ui/`): ink fill, width from `style="--w: N%"`; `.bar--alert` (signal red) only for fraud signals.
- Each pipeline stage can be **stepped through** on the dashboard, so the evaluator sees every check run.

## Demo

The demo runs under 5 minutes, narrated, with no slides:

1. Log in and invite a vendor (~30 s).
2. Fill in the form and send the documents on the happy path (~1 min).
3. Step through each stage on the dashboard, ending in Approved, with the email and archive.
4. Show the bank-swap edge case (~1.5 min), then the manual review with its side-by-side diff.
5. Show the dashboard's analytics and audit trail (~1 min).

Open the site 2 minutes before recording, because Render's free tier takes about a minute to wake.
