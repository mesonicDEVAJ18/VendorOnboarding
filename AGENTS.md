# AGENTS.md

Guide for coding agents working in this repo. Read it before writing any code.

## Project

**Vendor Onboarding** automates vendor onboarding, from submission to approval. A vendor's details and documents go through a rule-based pipeline, and every onboarding ends with a clear status and visible reasons. Vendors are told exactly what to fix, and every step is recorded in an audit trail. It is built for the Zamp take-home case study (PS-2, Operations).

- **Status:** the design is complete and **every issue is done**; the app is live on Render. Issue-by-issue history: [agent-docs/status.md](agent-docs/status.md).
- **Deadline:** the submission is due **3 December 2026, 5 PM**.

## More detail (read when the task needs it)

AGENTS.md holds the rules most tasks need. The rest is in `agent-docs/`, moved there word for word:

| Read | When |
|---|---|
| [agent-docs/repo-map.md](agent-docs/repo-map.md) | Finding which file or module does something |
| [agent-docs/modules.md](agent-docs/modules.md) | Changing a specific feature (intake, review, renewals, tracker, vendor links, languages…) |
| [agent-docs/domain.md](agent-docs/domain.md) | Checks, statuses, rule packs, roles, data model, workflows, edge cases, analytics, demo |
| [agent-docs/ui.md](agent-docs/ui.md) | Any template, CSS, email styling or copy change |
| [agent-docs/platform.md](agent-docs/platform.md) | Deploy, Render limits, memory and OCR limits, architecture |
| [agent-docs/commands.md](agent-docs/commands.md) | Docker, Gmail, fixtures, lists, translations, daily job, the live smoke test, test speed |
| [agent-docs/status.md](agent-docs/status.md) | Build history by issue |

When you change something, update the file that holds it.

## Sources of truth

| Topic | Source |
|---|---|
| **All UI/UX**: every screen, component, colour, font, spacing rule, motion, copy tone and layout. This covers the vendor form, status page, email styling, dashboard and review queue. | [`docs/Zamp_Design_Study.pdf`](docs/Zamp_Design_Study.pdf) |
| **Everything else**: behaviour, rules, data model, workflows, roles, infrastructure, testing and the demo | [`docs/design.pdf`](docs/design.pdf) |

- Where the two overlap (for example, status colours), the design study decides how things **look** and the design document decides what **happens**.
- If this file and the PDFs disagree, the PDFs win. Fix this file.
- Don't change a documented decision on your own. Raise it with the user, and update this file once they agree.
- `design.pdf` describes the system with every open issue done, including every decision made during the build (Appendix B logs them; Appendix A covers where the UI departs from the design study). When the build departs from it, or a decision changes, tell the user what design.pdf should say; the user updates it.
- **Never touch `docs/`** (decided with the user): don't edit, regenerate, restore or stage anything in it, `design.pdf` and `docs/source/` included. Record what's built in this file. The one exception so far was #99, where the user asked for `docs/source/build.py` to be edited and `design.pdf` rebuilt; that permission covered only that issue.

## Stack and platform

- **Django + Postgres, hosted on Render** (free tier) **as a Docker image** (`Dockerfile`, issue 11.3: native Python on Render can't install Tesseract). Django provides the admin, auth, ORM and i18n.
- **Documents are read locally, never by an API or LLM** (epic #84): the PDF text layer with **pypdf**, scans and photos with a pinned local **Tesseract** (Pillow + pypdfium2 prepare the pages; 11.3). No vision model or local LLM: too heavy for 512 MB and not traceable to a rule.
- **The Gmail API handles all email**, both sending and reading the inbox, over HTTPS. Render's free tier blocks SMTP ports, so **never use SMTP** or Django's SMTP email backend.
- **The logic is purely rule-based, with no LLM anywhere.** Every decision must be deterministic and auditable.
- **Django i18n** translates everything the vendor sees (English, Hindi, Tamil, German; `locale/`).
- **The team UI** (tracker, review queue, analytics, audit trail, Team) is the onboarding tracker; **Django admin** is the raw data view, **for admins only** (#98).
- **pytest** runs the tests.

Platform limits and the architecture: [agent-docs/platform.md](agent-docs/platform.md).

## Non-negotiable invariants

1. **Every outcome traces to a named check.** Each check has a code and returns `pass`, `na` (not applicable), `warn`, `fix`, `review` or `reject`, with a reason. There is no LLM and no unnamed heuristic.
2. **Submissions are versioned, never edited.** Each submission is stored as a new version. That includes the initial one, a correction, a full resubmission and a renewed document. Each version records its kind and the fields that changed.
3. **The whole pipeline runs every time.** All six stages run on the complete merged submission, and the risk checks run against the database as it is now. Never validate only the changed fields.
4. **Corrections unlock only the flagged fields.** To change anything else, the vendor sends a resubmission request saying what and why. It is auto-granted and logged, and opens the full form. **Any change to bank details, PAN or GSTIN goes to review.**
5. **Disclosure:** fix items are explained to the vendor, with the reason and a correction link. **Review and reject reasons stay internal**, and rejection emails give one fixed generic reason (plus a status link that shows no detail), so a fraudster never learns which check caught them. Keep the `vendor message` and the `internal note` separate on every check result.
6. **Everything is audited.** Every action by the system, a reviewer or a vendor writes an `AuditEvent` with before and after values. **Always use the helper `onboarding.audit.record()`**. Never call `AuditEvent.objects.create()` directly. Any new view, service, job or admin that changes data must call `record()` inside the same transaction as the change, and every new admin that edits records must extend `AuditedAdmin`.
7. **Vendors have no accounts.** They get signed, expiring links, stored hashed and scoped to a purpose (`form`, `correction`, `status` or `renewal`) and to the vendor's own record. An expired link shows a page where the vendor can request a new one, which is sent **only to the invited address**. The invited email cannot be edited.
8. **Team members use Django logins** with an `admin` or `reviewer` role. Every team view is limited to what the role may see.
9. **Documents arrive as email attachments**, and their type comes from a type word anywhere in the file name, or the vendor picks it on the status page (changed from design.pdf's "file name prefix" at the user's request): `PAN`, `GST`, `BANK`, `MSME` or `INSURANCE` (India), or `TRC` (tax residency certificate, generic pack). Store the Gmail message and attachment IDs (plus a file hash), not the files. Once the onboarding is finalised (approved or rejected), download each file once to verify its hash and stamp it archived. **The archive keeps hashes only, never file bytes** (decided in issue 2.7), plus a stored **archive summary** of what each file proves and says (`ArchiveEntry`, 11.6): the record pack (a zip of `manifest.json` with every version, check, decision, the archive summary, email and audit event, plus the files) is built on demand, fetching each file from Gmail again and checking it against its SHA-256. **Every attachment is read at intake** (epic #84): only the identifiers, fields and metadata read are stored (`DocumentReading`), never the image or the full text; a read mismatch goes to review, never reject.
10. **Duplicates reject without review.** A bank account, PAN, GSTIN or national tax ID (same country) that belongs to another vendor is a duplicate. Compare only against approved or in-progress vendors.
11. **Identifiers are entered in English letters**, as bank and tax records are, and the legal name, trade name and account holder in **A–Z only** (enforced by the form, #89). The form explains this in the vendor's language. The rules are language-neutral, and **the team UI is always English**.
12. **All email goes through one Gmail service**, and every message in or out is logged in `EmailLog`. The service must be replaceable by a fake inbox and outbox for tests.
13. **Time is injectable.** The daily job reads the time from a controllable clock, so reminders, auto-close and renewals can be tested by moving the clock.
14. **The vendor status page has no polling and no WebSockets.** The vendor clicks Refresh to see each stage's result.

## Coding rules

Project-wide rules from the repo map. Per-feature notes are in [agent-docs/modules.md](agent-docs/modules.md).

- `config/settings.py` reads everything from the environment. With `DEBUG` off, `SECURE_SSL_REDIRECT` (default true) also drives secure cookies and HSTS (`SECURE_HSTS_SECONDS`, default 3600, subdomains included; W021 preload silenced); `False` is only for the local docker-compose stack over http (#16). `settings.RULES_VERSION` (#95) is the code commit every run records: `RENDER_GIT_COMMIT` (first 12 characters) on Render, else the local `git rev-parse` (+`-dirty`), else "unknown" (the Docker image has no `.git`). `SECRET_KEY` and `DATABASE_URL` are required, and there is no SQLite fallback.
- `EMAIL_BACKEND` is a guard (`config.email.GmailServiceOnlyBackend`) that raises if anything calls `django.core.mail`. Send through the Gmail service instead.
- `SITE_URL` is the absolute base for every link in an email. Never build email links from the request's host.
- **Team permissions come only from the role** (issue 1.1). `accounts/roles.py` maps each role to a fixed set of `app.codename` permissions, and `accounts.backends.RoleBackend` reads only that map. **Never use Django Groups or per-user permissions**: the Groups admin is unregistered, the member form hides them, and the backend ignores them. No role gets `delete_*`. To change what a role can do, edit `roles.py` (and its tests).
  - Team members log in by **email** (`USERNAME_FIELD = "email"`, stored lowercase; there is no username). `is_staff` is always true; `is_active` is the on/off switch.
  - **Superuser is break-glass**, created only with `createsuperuser` (it gets the admin role). It bypasses the role map, so no UI may grant it.
  - Guard every team view with `accounts.access.team_required` / `admin_required` (or `TeamRequiredMixin` / `AdminRequiredMixin`): anonymous → `/login/?next=`, wrong role → 403.
  - Vendor status is read-only in the admin: it changes only through a `Decision`.
- **Time** (issue 5.1, the fake clock harness): read the time with `onboarding.clock.now()`, not `timezone.now()`, for anything that expires, throttles or schedules. **Every model's `created_at` defaults to `clock.now`** (never `auto_now_add`), so records made after time travel carry the moved time. `clock.freeze(at)`, `clock.advance(delta)`, `clock.unfreeze()` and `with clock.at(when):` (freeze for a block, then restore; the daily job's `--at` uses it); tests use the `clock` fixture (frozen at the real time, with the same methods). A frozen clock doesn't tick, so rows made without moving it share one timestamp: order by `("-created_at", "-pk")`, and in tests advance the clock between steps whose order matters (a file after a decision).
- **Fake Gmail:** `GMAIL_SERVICE=onboarding.gmail.fake.FakeGmailService` keeps mail in memory (`FakeGmailService.outbox(to=...)`, `.fail.add("send")`, `.deliver(sender=, subject=, attachments={name: bytes})` to put a vendor reply in the inbox). In tests use the `fake_gmail` fixture.
- **Gmail service** (`onboarding.gmail`). Get it with `get_gmail_service()`; `settings.GMAIL_SERVICE` names the backend class, so a fake can be swapped in. Never call the Google client directly.
  - `send(to=, subject=, text=, kind=, html=, vendor=, thread_id=, in_reply_to=)` returns an `EmailLog`. **An API failure does not raise**: it returns a log with `status=FAILED` and the error, so check `log.status`. Call `send()` after your change commits (`transaction.on_commit`) or outside `atomic()`.
  - `fetch_inbox(query=None)` returns new `InboundMessage`s, oldest first, each already logged (`EmailLog` in/received, `vendor` empty; stage 0 matches the vendor). Messages already logged are skipped, and a partial unique constraint enforces it. The default query is `settings.GMAIL_INBOX_QUERY` (`subject:VND`, not sent by us).
  - `get_attachment(message_id, attachment_id, filename=)` returns bytes. Pass `filename`: stale attachment IDs are looked up again by name.
  - Every message in or out writes an `email.sent`, `email.failed` or `email.received` audit event. Scopes are `gmail.send` and `gmail.readonly`. Credentials are checked on first use, so the app and tests run without them.
- `Submission`, `CheckResult`, `Decision` and `AuditEvent` extend `onboarding.models.AppendOnlyModel`. Saving an existing row, deleting one, or calling `.update()` / `.delete()` on their querysets raises `AppendOnlyError`. To change anything, write a new row (for submissions, a new version).
- Write audit events only through `onboarding.audit.record(action, actor=…, target=…, before=…, after=…)`, inside the same `transaction.atomic()` as the action. Actions are dotted lowercase `noun.verb` names (`vendor.invited`). The actor is `"system"` (default), `"vendor"` or a team `User`. Use `snapshot()` and `diff()` to capture before/after values. Admin classes that edit records extend `AuditedAdmin`.
- `Vendor.reference` is set to `VND-{pk:04d}` on first save. `Vendor.invited_email` raises `ValueError` if changed after creation.
- Submission kinds: `initial`, `correction`, `full_resubmission`, `documents` (same fields, new documents arrived: a re-run), `renewal`.
- **In the UI a submission version is a "verification run"** (#61): every check runs on everything received so far, once the expected changes are in. Show "Verification run 2 · Documents received" / "Run 2", captioned with `{{ submission.kind|run_label }}` (Form submitted, Documents received, Correction, Full resubmission, Document renewal). Never say "version" or "v2" on a page; the model and code keep `Submission.version`.
- Submission fields are typed columns. Tax IDs are a JSON list of `{"type", "value"}` pairs with a GIN index; look them up with `tax_ids__contains=[{"type": "PAN", "value": ...}]`.
- **UI building blocks** (issue 0.6). Check `/ui/` (team only) to see every component before building a screen.
  - Team pages extend `team/base.html` (always English, no `{% trans %}`). Vendor pages extend `vendor/base.html` (every string translatable; pass `vendor` to show its reference). Use the classes in `static/css/theme.css`, not new one-off styles.
  - Show a status with `{% load ui %}{% status_pill vendor.status %}`; never pick pill colours by hand.
  - Emails: write `email/<name>.txt` + `.html` extending `email/base.txt` / `email/base.html` (inline styles only, and optionally `<name>_subject.txt`), render with `onboarding.emails.render_email()`, then send through the Gmail service.
  - `tests/test_ui.py` fails on any `box-shadow` other than `none` or any `font-weight` above 500 in the stylesheets.

## Testing

- **Unit tests** (pytest) for every check, with valid and invalid examples: PAN, GSTIN check digit, IFSC, IBAN and name normalisation.
- **Fixture vendors:** one clean vendor plus one per edge case 1–4, loadable with a single command (edge 5 has none; `tests/test_e2e.py` covers it, as design.pdf §12 says). Use fictional data with valid-format IDs.
- **End-to-end** tests run locally, with Gmail replaced by a fake inbox and outbox.
- **Time travel:** the daily job runs against a controllable clock to test reminders, auto-close and renewals.
- **Reference lists** in tests are fixed small versions (`tests/lists.py`, installed by `conftest` for every db test; the sample IFSCs are real branches in `samples.IFSC_BRANCHES`); list sources never touch the network. **The GST registry is not installed by default** (so ad-hoc GSTINs aren't asked to be fixed): `install_gst()` / `registry_entries()` in the tests that need it; the fixture vendors and the sample-pack test run with their rows from the committed CSV, and `tests/test_gst_registry.py` fails if the CSV drifts from `manage.py gst_registry`.
- **What to run when** (decided with the user):
  - **While working** on an issue or an epic, run `uv run pytest --testmon`: pytest-testmon re-runs only the tests whose Python code changed. It doesn't follow templates, CSS, JS, `.po`/`.mo` or migrations, so for a change there also name the related test files (e.g. `tests/test_ui.py`, `tests/test_i18n.py`, the page's tests). `--lf` re-runs the last failures. A commit inside an epic needs these to pass, not the full suite.
  - Run the **full suite** (`uv run pytest`) once **before a push**, or before telling the user the work is ready to push, and report its result.
  - Never run two test sessions at once: they share the test database names and both fail at setup.

## Commands

Run everything through uv. Local setup: copy `.env.example` to `.env`, fill it in, then run `createdb vendor_onboarding`.

- Install dependencies: `uv sync`
- Run the dev server: `uv run python manage.py runserver`
- Seed an empty database (the Docker start does it after `migrate`; idempotent): `uv run python manage.py seed` (set `ADMIN_EMAIL` and `ADMIN_PASSWORD` for the admin step, and optionally `REVIEWER_EMAIL` and `REVIEWER_PASSWORD` for a reviewer)
- Make migrations: `uv run python manage.py makemigrations`
- Apply migrations: `uv run python manage.py migrate`
- Create the first (break-glass) admin: `uv run python manage.py createsuperuser` (asks for email + password). Add everyone else from the Team page (`/team/`).
- Run the tests: `uv run pytest` (the full suite, in parallel: each pytest-xdist worker creates a `test_vendor_onboarding_gwN` database once and keeps it, so the DB user needs `CREATEDB`). Add `--create-db` once after editing a migration in place or switching branches. `-n0` runs in one process (quicker for a single test). `uv run pytest --testmon` runs only the tests affected by your edits (see **Testing**).

## Secrets and git

- `.env` is gitignored. Never commit or print its contents, including OAuth client secrets, refresh tokens, `SECRET_KEY` and database URLs.
- Never commit archived vendor documents or real vendor data.
- Commit only when the user asks.
