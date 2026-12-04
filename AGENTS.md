# AGENTS.md

Guide for coding agents working in this repo. Read it before writing any code.

## Project

**Vendor Onboarding** automates vendor onboarding, from submission to approval. A vendor's details and documents go through a rule-based pipeline, and every onboarding ends with a clear status and visible reasons. Vendors are told exactly what to fix, and every step is recorded in an audit trail. It is built for the Zamp take-home case study (PS-2, Operations).

- **Status:** the design is complete and the project is **scaffolded** (issue 0.1): Django 5.2 LTS on Python 3.12, managed with uv, Postgres via `DATABASE_URL`, and pytest. The data model (issue 0.2), audit helper (0.3), Gmail service (0.4), fake Gmail (0.5) and base UI theme (0.6) are in place. **Flow 1 (authentication, epic #2) is done**: team login and the role map (1.1), team management (1.2), vendor access tokens (1.3), the expired-link page (1.4) and its tests (1.5). **Flow 2 (happy path, epic #3) is done**: fixture vendors (2.1), invite (2.2), vendor form (2.3), rules engine + status decision (2.4), inbox intake (2.5), stage 1–4 checks (2.6), approval email + hashes-only archive (2.7), vendor status page (2.8), happy-path tests (2.9), stage step-through (2.10) and the onboarding tracker (2.11). **Flow 3 (pending and correction, epic #4) is done**: pending email with the fix list (3.1), correction form (3.2), resubmission request + the RISK_DETAILS_CHANGED stage 5 check (3.3) and its tests (3.4). **Flow 4 (risk and manual review, epic #5) is done**: stage 5 duplicate + resubmission checks (4.1), the rejection path (4.2), the review queue with alert, notes and override (4.3), the unknown-sender hold (4.4) and its tests (4.5). **Flow 5 (after approval, epic #6) is done**: the fake clock harness (5.1), the daily job command + GitHub Actions trigger (5.2), reminders + auto-close (5.3), expiry renewals (5.4) and the time-travel tests (5.5). **Flow 6 (multilingual, epic #7) is done**: i18n setup + the language switcher (6.1), vendor-facing text translated into Hindi, Tamil and German (6.2) and its tests (6.3). **11 · Read the documents (epic #84) is done**: attachment file type and size (11.1, #72), declared identifiers in the documents (11.2, #73), OCR for scans and photos (11.3, #85), per-document checks (11.4, #86), documents first with a pre-filled form (11.5, #87) and the archive summary (11.6, #83). **Analytics (4.6, #47; epic #8 Dashboard & analytics done)**: `/analytics/` with pipeline, speed, problems and telemetry. **7 · Quick fixes (epic #91) is done**: the `.env.example` OAuth client type (#69), the rejection email's fixed reason and status link (7.1, #71), the day-12 final warning (7.2, #74), unknown-sender holds during a renewal (7.3, #75), country names in Hindi and Tamil (7.4, #76) and the admin-only Team page for members and vendor links (7.5, #70). **9 · Reference lists (#88) is done**: the OFAC SDN and RBI IFSC lists in Postgres as dated versions, refreshed by the daily job; IFSCs must be on the list; bank duplicates match the bank, not the branch. **8 · Full transparency for reviewers (#90) is done**: the N/A outcome (8.1, #92), the check catalogue (8.2, #93), what each check read with readable evidence labels (8.3, #94), the run record (8.4, #95: trigger, rules version, deciding checks, coverage), the review page's all-checks toggle (8.5, #96) and the run export (8.6, #97). **10 · Harden the checks against simple evasions (#89) is done**: sanctions near matches word by word, names A–Z only on the form, contact normalising (E.164, email tags and Gmail dots, address abbreviations), holder-name abbreviations, every PAN holder type, IBAN lengths per country, and the table of attacks in `tests/test_evasions.py`. **12.1 · End-to-end suite (#52) is done**: `tests/test_e2e.py` runs the happy path and edge cases 1–5 (edge 4 confirmed, declined and unanswered; edge 5, an unasked file, added with the user) over HTTP with real-text PDFs, the fake Gmail and the review page. **12.2 · Deploy to Render (#16) is done** in code: every start migrates and seeds an empty database (`manage.py seed`: the admin from `ADMIN_EMAIL`/`ADMIN_PASSWORD`, the reference lists, the fixture vendors), gunicorn runs one worker with 4 threads and a 300 s timeout, HSTS is on, `render.yaml` describes the web service, `docker-compose.yml` runs the image locally and `.github/workflows/docker.yml` builds it in CI. Render's dashboard, its env vars and the repo secrets for the daily job are set by hand. **12.3 · Live smoke test (#53) passed on 3 December 2026** on https://vendor-onboarding-5hro.onrender.com with real Gmail (see **Testing**). **#98 · UI plus credit section improvements** is done: a public home page at `/`, the Django admin for admins only (an Admin nav item), colour as a signal across the UI, a quieter step-through and review page, and the "Built by Devaj Rathore 👾" credit. **9.1 · Simulated GST registry (#99)** is done: GSTINs are looked up on a CSV standing in for GSTN's register (`CROSS_GSTIN_REGISTRY`), imported as the reference list `gst`. Next is the demo video.
- **Deadline:** the submission is due **2 December 2026, 11:59 PM**. `Zamp Case Study.md` says 1 December; the 2 December date is the current one.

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

## Repo map

```
AGENTS.md                    This file
README.md                    Project summary
PRIVACY.md                   Privacy policy (public; linked from the README)
Zamp Case Study.md           The brief and what to submit
docs/design.pdf              System design (source of truth for behaviour)
docs/source/                 build.py + diagrams.py: the source of design.pdf
docs/Zamp_Design_Study.pdf   UI/UX source of truth
pyproject.toml, uv.lock      Dependencies (uv) and pytest config
manage.py                    Django entry point
config/                      Project package: settings (all from env), urls, /healthz/ (liveness), /health/ (health.py: every
                             dependency checked), POST /jobs/daily/ (cron trigger),
                             /ui/ style guide, SMTP guard backend; admin.py (TeamAdminSite: the Django admin, admins only,
                             #98) + apps.py (AdminConfig, its default site; in INSTALLED_APPS for django.contrib.admin)
accounts/                    Team members: User (email login, role admin/reviewer), roles.py (the role → permission map),
                             backends.py (RoleBackend), access.py (team_required / admin_required + mixins),
                             views.py (/ = the home page (#98), /login/ (lands on the tracker), /logout/, /password/forgot/, /password/set/…),
                             forms.py (TeamMemberForm + AddMemberForm / ChangeMemberForm: the guards),
                             team.py (add_member, change_member, send_link, can_manage: the Team page's services, 7.5),
                             passwords.py (set-password emails), signals.py (login audit), admin.py (Team members),
                             demo.py (demo logins: logins() for the home page, sync() for the seed; DEMO_LOGINS)
onboarding/                  Domain models (Vendor, Submission, CheckResult, Decision, Document, EmailLog,
                             RunRecord, AccessToken, ResubmissionRequest, StagedCorrection, SenderHold, Renewal, ReferenceList, SanctionEntry,
                             IfscEntry, AuditEvent) and a plain admin
onboarding/audit.py          Audit helper: record(), snapshot(), diff(); admin edits are audited
onboarding/gmail/            Gmail service: get_gmail_service() → send(), fetch_inbox(), get_attachment()
                             base.py logs + audits every message; google.py is the real Gmail API backend
onboarding/management/       gmail_authorize (OAuth consent → .env), gmail_check (live round trip), process_inbox,
                             load_fixtures, seed (#16: what an empty database needs, run on every start), update_sanctions (download the OFAC SDN list into the repo fallback rules/data/ofac_sdn.csv),
                             reset_demo [--yes] (onboarding.demo_reset: clear the vendor data, reload the fixtures),
                             refresh_lists [--seed] [KIND …] (#88), gst_registry (write the simulated GST registry CSV, #99), daily_job [--at] (5.2), country_names (CLDR country names into hi/ta/de, 7.4)
onboarding/daily.py          The daily job (5.2): run() goes through STEPS in order (lists, holds, inbox, auto_close, reminders, …),
                             each isolated and idempotent; a cache lock stops overlapping runs; audits job.daily_ran
onboarding/followup.py       Silent pending vendors (5.3): silent_since(), remind() after 5 days (once per silence, fresh
                             links), remind(final=True) on day 12 (7.2: the final warning, names the closing date),
                             auto_close() after 14 days (system Decision + closing email + archive)
onboarding/renewals.py       Expiry renewals (5.4): watch() (daily step: Renewal rows, notices at 30/7 days, expiry_run on
                             the expiry date), notify(), enter_dates() (the renewal link), close_with()
.github/workflows/daily-job.yml  GitHub Actions schedule (09:00 IST): wakes the site with GET /healthz/ (retried), then
                             POST /jobs/daily/ with the bearer token once (a retried POST would re-run every step)
onboarding/emails.py         render_email(prefix, context) → subject, text, html (renders only; send via Gmail service)
onboarding/templatetags/ui.py  {% load ui %}: status → pill mapping (pill_variant, pill_label, {% status_pill %})
static/js/vendor_form.js     Shows the chosen country's rule-pack blocks on the vendor form (progressive)
static/js/check_inbox.js     Disables Check inbox and shows "Checking inbox…" on submit (#60)
static/js/step_through.js    Step-through rail: select steps in place, Play/Pause, ←/→, URL kept in step (#62)
static/js/language.js        Vendor language switcher on form pages: submits on change, keeps typed values across the reload (6.1)
static/js/wordmark.js        Home page H1 as a playable dot-matrix wordmark on one canvas: ink dots take a seeded colour as
                             the pointer passes, are pushed and spring back, a click / Enter scatters them; loop idles when settled
static/js/cat.js             Footer easter egg: clicking the credit name sends a cat peeking in from a random edge
static/audio/                meow.mp3 for the easter egg
templates/                   home.html (`/`, #98) · team/: tracker, vendor_detail, step_through, audit_trail, analytics, check_catalogue, invite, review_queue, review_detail, team, member ·
                             vendor/: form, form_done, correction, resubmit, renewal, status · email/: invite, form_received,
                             pending, approval, rejection, team_alert, sender_confirm, new_link, team_password, reminder,
                             auto_closed, renewal
                             base.html · team/base.html · vendor/base.html · email/base.{html,txt} ·
                             components/ (site_header, site_footer, language_switch, status_pill, kpi, notices, mark, stage_rail, check_detail) ·
                             admin/base_site.html · ui/ (style guide)
static/css/tokens.css        Fonts + design-study tokens only (no element rules); loaded everywhere, admin too
static/css/theme.css         Product pages: type, layout and every component
static/css/chrome.css        Global header + footer + mark, shared by product pages and the admin
static/css/admin.css         Django admin restyle (loaded by templates/admin/base_site.html)
static/fonts/                Geist + Geist Mono variable woff2, self-hosted (OFL.txt must ship with them)
onboarding/access.py         Vendor links: issue(), resolve(), consume(), find(), @vendor_link(purpose) view decorator
locale/                      hi, ta, de: django.po + compiled django.mo (both committed; Render has no gettext) (6.2);
                             country names from CLDR (7.4)
onboarding/countries.py      Every country name the form lists, marked for makemessages (generated by country_names, 7.4)
onboarding/views.py          Vendor views: /v/form/<token>/ (2.3), /v/fix/<token>/ (3.2 correction), /v/renew/<token>/ (5.4 renewal),
                             /v/status/<token>/ (2.8; POST = Refresh;
                             POST documents/ = set document types; POST holds/<id>/ = confirm or decline a sender, 4.4),
                             /v/fix/<token>/resubmit/ (3.3 resubmission request),
                             POST /v/new-link/<token>/ (email a fresh link to the invited address),
                             POST /v/language/<token>/ (the header's language switcher, any live link; 6.1)
onboarding/vendor_forms.py   VendorForm: every schema field, translatable labels; submission_fields() maps it to Submission;
                             initial_from(), unlocked_fields(), correction_values() for corrections (3.2);
                             ResubmissionRequestForm (3.3), RenewalForm (5.4: new expiry dates)
onboarding/pipeline.py       Inputs into the pipeline: submit_form(), submit_correction(), request_resubmission(),
                             submit_resubmission(), open_grant(), assign_document_types(), new_version(), set_status(),
                             current_values(), flagged_fields(), sender_flagged(), SUBMISSION_FIELDS; _advance() starts a
                             run only when nothing expected is outstanding
onboarding/expected.py       What the next run waits for: expected_changes(vendor) / outstanding(vendor) (form + first
                             documents; then the pending email's fix list), shown on the status page and the vendor page
onboarding/outcomes.py       After a decision (@engine.on_decision): approved → approval email + archive.finalise (2.7);
                             action needed → pending email with every fix item + a correction link (3.1); rejected →
                             generic rejection email + archive (4.2); under review → team alert to reviewers (4.3)
onboarding/review.py         Manual review (4.3): queue(), flags(), flagged_decision(), decide(vendor, status=, notes=, actor=)
onboarding/holds.py          Unknown-sender holds (4.4): hold(), send_confirmation(), pending(), confirm(), decline(),
                             expire_overdue() (run at every inbox poll)
onboarding/reader/           Reading documents (epic #84): sniff.py file_format(data) → pdf / jpeg / png / "" (11.1);
                             read.py read(data, fmt) → Reading (never raises; not_read + reason); text.py (pypdf text layer +
                             metadata); extract.py identifiers(text) / numbers(text); compare.py identifiers(doc_type, reading,
                             submission) → declared vs read rows (match / mismatch / not_found), shared by checks and archive (11.2);
                             ocr.py read_text(data, fmt) (Tesseract over stdin, pages via pypdfium2), available(), version() (11.3);
                             extract.labelled(text) / derived() / type_read(text) / dates(); compare.details(), expiry() (11.4)
Dockerfile, .dockerignore    The Render image (11.3): python:3.12-slim-bookworm + pinned tesseract-ocr, uv sync, collectstatic,
                             CMD migrate && { seed & gunicorn --workers 1 --threads 4 --timeout 300 } (#16: a failed migrate stops the
                             start; the seed runs in the background, printing `seed <step>: …` as each finishes, because
                             on the free tier it takes minutes and Render fails a deploy whose port doesn't open)
docker-compose.yml           The image run locally (#16): Postgres 16 + the web service on :10000, DEBUG off over http
                             (SECURE_SSL_REDIRECT=False), fake Gmail by default; `down -v` = a fresh database, seeded again
render.yaml                  Render Blueprint for the web service (Docker, free, /healthz/, env vars; the database is made by hand)
.github/workflows/docker.yml Builds the image in CI: tesseract --version, check --deploy, migrate + seed twice on an empty Postgres
onboarding/seed.py           Seed on deploy (#16): run() → admin (break-glass superuser from ADMIN_EMAIL / ADMIN_PASSWORD, only if
                             no member has that email; audited team.member_added), reviewer (the same from REVIEWER_EMAIL /
                             REVIEWER_PASSWORD, role reviewer, optional), demo (accounts.demo.sync()), lists (reference.seed()), fixtures (only with
                             no vendors); each step idempotent, a failing one reported and the rest still run
onboarding/prefill.py        Documents first (11.5): suggestions(vendor) → {form field: (value, doc type)}, sign()/unsign() the
                             shown pre-fill, sources() → Submission.field_sources, waiting(vendor) (status page, reminder)
onboarding/archive.py        Hashes-only archive: finalise(vendor) verifies each file's SHA-256; record_pack(vendor) zip;
                             summarise(submission, ctx, results) → one ArchiveEntry per document per run (11.6);
                             mark_verified() / mark_missing() (still in Gmail?)
onboarding/intake.py         Inbox intake (2.5): poll(reference=, throttle=), classify(filename) (type word anywhere), reference_in(subject)
onboarding/rules/engine.py   Check registry (@check), Result helpers (passed/warn/fix/review/reject), Context,
                             run(), decide(), on_decision handlers + after_decision(), stage_views() for the status page and tracker
onboarding/rules/checks/     One module per stage (stage0–stage5), labels.py (vendor-facing field
                             names); imported at startup (OnboardingConfig.ready) to register checks
onboarding/rules/validators.py  PAN, GSTIN (+ mod-36 check digit), IFSC, SWIFT, routing (ABA), sort code, IBAN (mod-97),
                             account numbers, tax ID, E.164 phone, email
onboarding/rules/evidence.py Readable labels for evidence keys and inputs (#94): LABELS, SUFFIXES, resolve() / label() / shown()
onboarding/runs.py           A run for the team (epic #90): export(submission) (the JSON, #97), check_view(result) (rule, comparisons, labelled evidence, inputs_rows()),
                             SIDE_BY_SIDE, document_line(); run_facts() (trigger, emails / corrections / hold, rules version,
                             rule, deciding checks), coverage_rows(), changes() + previous_run(), TRIGGERS (#95)
onboarding/rules/names.py    normalise() / canonical() / names_match(): case, punctuation, M/s and legal suffixes ignored;
                             canonical() also writes out ABBREVIATIONS (Tech, Intl, Mfg, Engg, Inds…; #89); never fuzzy
onboarding/rules/sanctions.py  Sanctions keys (4.12): key(name) (normalised words, sorted; "" under 5 letters), read(path) for the
                             shipped OFAC fallback rules/data/ofac_sdn.csv; near matches (#89): build_index(), near(name, index)
                             (word by word: rapidfuzz Jaro-Winkler >= 0.92 or one edit)
onboarding/rules/gst_registry.py  The simulated GST registry (#99): build() (every fixture and sample-data GSTIN + DEMO rows,
                             cancelled / suspended), render(), read() of rules/data/gst_registry.csv (committed; not GSTN data)
onboarding/reference/        Reference lists (#88; GST registry #99): refresh(kind), refresh_all() (daily step), seed(), install(kind, release),
                             snapshot() → Lists (ifsc(code), gstin(code), sanctions(name), label(kind)), status() (telemetry);
                             sources.py: ofac(), ifsc(), gst() (the repo CSV, by SHA-256) return a Release only when the source changed;
                             the IFSC tag comes from the GitHub API, or (403/429: Render's shared IPs use up its
                             60 unauthenticated calls an hour, #16) github.com's releases/latest redirect, with no date
onboarding/fixture_vendors.py  The fixture vendors (2.1): fixtures(), load(); driven through the real services with fake Gmail
onboarding/sample_pack.py    The home page's sample data: build() → a zip of README.txt (the steps + the values to type) and
                             happy/ + edge1_pan_mismatch/ (PAN, GST, BANK PDFs), new india_ids(n) per download (n 100–8999)
onboarding/sample_docs.py    The sample pack's documents drawn to look real (plain PDF operators): pan_card(), gst_certificate()
                             (REG-06), cancelled_cheque(); files(values, tag=) → PAN_card_<Name>.pdf, GST_certificate_<Name>.pdf,
                             BANK_cancelled_cheque_<Name>.pdf. Each marked SPECIMEN + a "Fictional sample" footer; the text
                             layer reads exactly as samples.document_lines (tests/test_sample_pack.py compares the readings)
onboarding/samples.py        Fictional vendors with valid-format IDs (india_company(), german_gmbh()) for tests and fixtures;
                             pdf_document(lines), document_lines(type, values), document_files(values, names): PDFs with a text layer
onboarding/rules/packs.py    Country rule packs: INDIA, GENERIC, pack_for(country), INDIA_STATES (GST codes), IBAN_COUNTRIES
onboarding/urls.py           Vendor routes (/v/...)
onboarding/invites.py        invite(), send_invite(), resend_invite(): create VND-####, email form + status links (2.2)
onboarding/forms.py          Team forms (InviteForm, ReviewForm)
onboarding/team_views.py     Team pages: /tracker/ (home), /tracker/<ref>/ (vendor), /tracker/<ref>/v<n>/ (step-through; + run.json, the run export, #97),
                             /audit/ (+ audit-trail.log), /invite/ (admin only), POST /inbox/check/, /vendors/<ref>/record-pack.zip,
                             POST /vendors/<ref>/resend-invite/, /review/ (queue), /review/<ref>/ (+ POST decide/), /analytics/ (4.6), /checks/ (check catalogue, #93),
                             /team/ (admin only, 7.5: members + vendor links), /team/members/<pk>/ (+ POST password-link/),
                             POST /team/links/<pk>/expire/, POST /team/links/<pk>/send/
onboarding/rail.py           The vertical stage rail's steps: finish() (reached/linked/ahead/current), stage_node() (#62)
onboarding/tracker.py        Tracker rows (stage counter, reason sentence, last action), KPIs, version history
onboarding/analytics.py      Analytics (4.6): report() → pipeline(), speed() (vendor_responses(), reviewer_responses()),
                             problems() (failure_reasons(), fraud signals, resubmissions), telemetry() (stage_times(), emails, Gmail errors,
                             reference lists)
onboarding/team_urls.py      Team routes (names match TEAM_NAV)
onboarding/clock.py          clock.now(): the one source of time; freeze/advance/at() for time travel (invariant 13, 5.1)
onboarding/gmail/fake.py     FakeGmailService: in-memory mailbox for tests and local runs (issue 0.5)
tests/                       pytest suite; conftest.py has shared fixtures (reviewer, team_admin, vendor, fake_gmail, clock,
                             fixture_vendors_loaded / fixture_vendors_by_key: the fixture vendors, loaded once per module).
                             Auth: test_roles, test_team, test_vendor_links, test_new_link, test_auth_flow;
                             Flow 2: test_invite, test_vendor_form, test_engine, test_intake, test_checks,
                             test_validators, test_approval, test_status_page, test_fixtures, test_happy_path (end to end);
                             Flow 3: test_pending, test_correction, test_resubmission, test_flow3 (end to end);
                             Flow 4: test_risk, test_rejection, test_review, test_sender_hold, test_document_reuse, test_sanctions,
                             test_flow4 (end to end); test_reference_lists (#88);
                             test_document_types (status-page type picker); test_expected (when a run starts, the list); test_clock (5.1);
                             Flow 5: test_daily_job, test_followup, test_renewals, test_flow5 (end to end, day by day);
                             Flow 6: test_language (6.1 switcher, activation), test_i18n (catalogues complete and compiled),
                             test_multilingual (emails, pages, rules, team stays English), test_flow6 (end to end);
                             test_tracker (2.11); test_analytics (4.6); test_file_content (11.1); test_document_reading (11.2); test_ocr (11.3, skipped without tesseract); test_document_checks (11.4); test_prefill (11.5); test_archive_summary (11.6); test_team (members, 1.2 + 7.5), test_team_links (7.5);
                             Transparency (#90): test_na (8.1), test_catalogue (8.2), test_check_inputs (8.3, every evidence key labelled),
                             test_run_record (8.4), test_run_export (8.6);
                             test_evasions (#89): one table, each row an attack (or an honest input that must still
                             pass), the check that catches it and the expected outcome;
                             test_e2e (12.1, #52): the happy path + edges 1–5 as people run them (admin invite, links
                             only from the fake Gmail's emails, real-text PDFs so the document checks read them,
                             Refresh / Check inbox, the reviewer's side by side and decision, nothing internal to the vendor);
                             test_seed (#16: each seed step idempotent, a failing one reported; HTTPS settings); test_health (`/health/`);
                             test_sample_pack (the home page's sample data: the zip, and each scenario ends as its README says);
                             vendor_link_urls.py adds a bare @vendor_link page (/v/test/correction/) to test the decorator;
                             lists.py: the fixed small reference lists conftest installs for every db test (sources never download)
.env.example                 Every env key with placeholders; copy to .env
.env                         Secrets, gitignored (SECRET_KEY, DATABASE_URL, SUBMISSION_FORM_URL…). Never commit or print it.
```

- `config/settings.py` reads everything from the environment. With `DEBUG` off, `SECURE_SSL_REDIRECT` (default true) also drives secure cookies and HSTS (`SECURE_HSTS_SECONDS`, default 3600, subdomains included; W021 preload silenced); `False` is only for the local docker-compose stack over http (#16). `settings.RULES_VERSION` (#95) is the code commit every run records: `RENDER_GIT_COMMIT` (first 12 characters) on Render, else the local `git rev-parse` (+`-dirty`), else "unknown" (the Docker image has no `.git`). `SECRET_KEY` and `DATABASE_URL` are required, and there is no SQLite fallback.
- **Health check** (decided with the user): `/healthz/` stays the cheap liveness probe (`SELECT 1`) that Render's `healthCheckPath` and the daily-job cron's wake-up call hit, so an outside outage never restarts the site. **`/health/`** (`health`, `config/health.py`) checks every dependency, one named check each: **Render** (the web service: off unless `RENDER=true`; the deployed commit, instance, memory against 512 MB from the cgroup (degraded at 85 %), and `SITE_URL/healthz/` answering 200 through Render's edge; the platform: Render's Statuspage summary (`status.render.com/api/v2/summary.json`) for `settings.RENDER_REGION` (env, default Singapore), its Web Services - Free Tier, PostgreSQL and Builds and Deploys components plus open incidents, major outage → down), database (Postgres version, size against Render's 1 GB, degraded at 80 %; on Render also the free database's expiry, 30 days from the first migration applied, degraded within 7 days), migrations, cache, settings (SITE_URL https, DEBUG off on Render, DAILY_JOB_TOKEN, GMAIL_SENDER, ALLOWED_HOSTS; key names only, never values), static files, Gmail API (a live `profile()`; the fake is `off`), Gmail errors in 24 h, inbox backlog (> 1 h), OCR (Tesseract reads a drawn PNG), PDF reader (a sample PDF's text layer), translations (hi/ta/de `.mo` load), reference lists (`reference.status()`), the OFAC and GitHub IFSC sources (HEAD, 5 s; a newer IFSC tag not imported is degraded), the daily job (last `job.daily_ran`: > 26 h or errors is degraded; off with no token) and team accounts (no active admin is down). States are ok / degraded / down / off; the page is **503 only when a critical check (database, migrations) is down**, otherwise any down or degraded check makes it degraded. Network and subprocess probes run in threads (no database there) with `PROBE_TIMEOUT` = 8 s; the report is cached 30 s (`health:report`). **Anyone sees each dependency's state; team members also see the summary, details, timings and process facts** and can run it again (`?fresh=1`). JSON with `?format=json` or `Accept: application/json`. The footer's and home page's "Health check" links go to `/health/`. Tests patch `health._head` and `health._get_json` (never the network).
- `EMAIL_BACKEND` is a guard (`config.email.GmailServiceOnlyBackend`) that raises if anything calls `django.core.mail`. Send through the Gmail service instead.
- `SITE_URL` is the absolute base for every link in an email. Never build email links from the request's host.
- **Team permissions come only from the role** (issue 1.1). `accounts/roles.py` maps each role to a fixed set of `app.codename` permissions, and `accounts.backends.RoleBackend` reads only that map. **Never use Django Groups or per-user permissions**: the Groups admin is unregistered, the member form hides them, and the backend ignores them. No role gets `delete_*`. To change what a role can do, edit `roles.py` (and its tests).
  - Team members log in by **email** (`USERNAME_FIELD = "email"`, stored lowercase; there is no username). `is_staff` is always true; `is_active` is the on/off switch.
  - **Superuser is break-glass**, created only with `createsuperuser` (it gets the admin role). It bypasses the role map, so no UI may grant it.
  - **The Django admin is for admins only** (#98, decided with the user): `config.admin.TeamAdminSite` (the default site through `config.apps.AdminConfig`) lets in only `is_team_admin` users; a signed-in reviewer gets **403** on every `/admin/` page (never the admin's login redirect, which would loop through `/login/`), anonymous visitors go to `/login/?next=`. The reviewer role keeps its `view_*` permissions in `roles.py`, but nothing reads them outside the admin. Admins reach it from the **Admin** nav item.
  - **Home** (`/`, `home`, #98): one page for anyone (`templates/home.html`). The H1 is a **playable dot-matrix wordmark** ("vendor onboarding", `static/js/wordmark.js`, all in the browser so Render does no work: one canvas, the loop runs only while dots move or fade and pauses off screen; reduced motion: colours only; no script: the plain H1). Signed out: the product name, "Team members log in here. Vendors use the link in their email.", **Log in** and the privacy policy. Anyone also sees **System** buttons (Style guide, Health check) under the hero, as in the footer. Signed in: **Open tracker**, the member's own pages from `team_nav` (in pipeline and under review counts from `tracker.kpis()`), and an atmosphere art card with the vendors per status. Below, for anyone, **Try it**: **Download sample data** (`/sample-data.zip`, `sample_data`, GET only, `no-store`, nothing stored; `onboarding.sample_pack`) and five steps (invite, reply with `happy/`, the pre-filled form, Refresh → Approved, then `edge1_pan_mismatch/` → Under review and the reviewer's decision), the same as the zip's README. Logging in still lands on the tracker (`team_home_url()`).
  - **Demo logins** (decided with the user): while `settings.DEMO_LOGINS` is on (env, default off; `render.yaml` sets it `"True"` for the evaluation), the home page's Try it section shows a table of **two demo accounts** for anyone: `demo-admin@example.com` (role admin, **never a superuser**, so it can't touch the break-glass admin) and `demo-reviewer@example.com`. Passwords are `accounts.demo.password_for(email)`, an HMAC of `SECRET_KEY` (never in the repo). The seed's `demo` step (`demo.sync()`) creates them, re-activates them and sets the password back on every start (audited `team.member_added` / `team.member_changed` / `team.password_reset`), and **deactivates them when the setting is off**. The break-glass admin's credentials are never shown.
  - Guard every team view with `accounts.access.team_required` / `admin_required` (or `TeamRequiredMixin` / `AdminRequiredMixin`): anonymous → `/login/?next=`, wrong role → 403.
  - Vendor status is read-only in the admin: it changes only through a `Decision`.
  - **Team members** (issues 1.2, 7.5) are managed on the team UI's **Team** page (`/team/`, `team`, admins only; `accounts.team` + `accounts.forms`), audited as `team.member_added` (snapshot) and `team.member_changed` (only what changed), plus `team.password_link_sent`. The Django admin's `TeamMemberAdmin` (the raw data view, audited as `admin.user.*`) shares the same form, so both apply the same guards. Break-glass superusers can be changed or sent a link only by another superuser (403). Adding a member emails a set-password link (`accounts.passwords.send_password_link`; invites log as EmailLog kind `account`, resets as `password_reset`); there is no password field. Members are deactivated, never deleted. Nobody changes their own role or deactivates themselves, and the team always keeps an active admin. Links last `PASSWORD_RESET_TIMEOUT` (3 days) and work once; forgot-password answers the same for any address and sends at most one reset email per address per 10 minutes (invites don't count).
- **Vendor links** (issue 1.3) go through `onboarding.access` only. `issue(vendor, purpose, actor=)` returns the raw token and URL once (put it in the email; never store or log it); the database keeps a SHA-256 hash. Tokens are random and signed with a purpose-specific salt, so a form link fails on a status page. Every link lasts `VENDOR_LINK_TTL` (5 days). **Form and correction links are single-use**: call `access.consume(request.access_token)` inside the submission's transaction. **Status links are reusable** until they expire. Issuing a form or correction link expires the vendor's earlier live ones for that purpose; **status links never supersede each other** (changed in 2.9: otherwise every email carrying a status link, such as the approval, broke the page the vendor had open). Vendor views take `<token>` from the URL and are wrapped with `@vendor_link(purpose)`, which sets `request.vendor` / `request.access_token` and shows the expired/used page (410) or invalid page (404). Routes: `/v/form/<token>/` (2.3), `/v/fix/<token>/` (3.2), `/v/status/<token>/` (2.8), `/v/renew/<token>/` (5.4, single-use), as in `access.PATHS`. Admins can expire a live link or email a new one from the Team page (7.5: `access.state()`, `access.expire()`).
  - An expired or used link shows `vendor/link_expired.html` with an "Email me a new link" button (issue 1.4). The new link goes **only to `vendor.invited_email`** (nothing in the request picks the address), at most one per vendor per 10 minutes, with the same answer when throttled. A spent form/correction link, or a finished onboarding, gets a status link; otherwise the same purpose. A tampered or unknown link shows `vendor/link_invalid.html` (404) with no button.
- **Languages** (Flow 6, decided with the user): vendors get English, Hindi (`hi`), Tamil (`ta`) or German (`de`), set on the invite (`Vendor.language`). **There is no LocaleMiddleware**: the browser's Accept-Language never picks a language, so team pages and the admin stay English. Vendor pages render through `access.in_vendor_language(vendor, …)` (the `@vendor_link` decorator, the expired/used page and `new_link` do it; the invalid page names no vendor and stays English), which also sets `Content-Language`. Vendor emails render inside `translation.override(vendor.language)`; team emails (alert, password) inside `override("en")`. Checks run under the vendor's language, so `CheckResult.vendor_message` is stored in it; internal notes are plain English strings, never `_()`. The header's switcher (`components/language_switch.html`, each language in its own name) posts to `/v/language/<token>/` (`vendor_language`): any **live** link of any purpose, saves `vendor.language` (audited `vendor.language_changed`, actor vendor) and redirects back to a same-site `/v/` path only. Earlier messages and sent emails keep their language. Form pages load `static/js/language.js` (submit on change, keep typed values in `sessionStorage` for that one reload); the status page stays script-free and uses the Change button. Choice labels on models are `gettext_lazy`. Never put a translated label through `.lower()` (German nouns are capitalised). Hindi and Tamil drop letter-spacing and get taller heading lines (`theme.css`). **Country names** (issue 7.4) are translated in every vendor language from Unicode CLDR: `onboarding/countries.py` (generated, every name the lists show, marked `gettext_noop` so `makemessages --no-obsolete` keeps them) and their msgstrs in hi/ta/de come from `manage.py country_names` (Babel, a dev dependency; Render only needs the committed `.mo`). The lists keep django-countries' order (no pyuca: Hindi and Tamil lists stay in English A–Z order, decided with the user). Internal notes name countries in English (`stage3._country_en`). To add or change vendor text: mark it, run `makemessages`, translate every new entry in all three `.po` files (no fuzzy, same `%(name)s` placeholders, keep identifiers and file-name type words), run `compilemessages`, commit `.po` and `.mo`; `tests/test_i18n.py` fails on anything missed.
- **Time** (issue 5.1, the fake clock harness): read the time with `onboarding.clock.now()`, not `timezone.now()`, for anything that expires, throttles or schedules. **Every model's `created_at` defaults to `clock.now`** (never `auto_now_add`), so records made after time travel carry the moved time. `clock.freeze(at)`, `clock.advance(delta)`, `clock.unfreeze()` and `with clock.at(when):` (freeze for a block, then restore; the daily job's `--at` uses it); tests use the `clock` fixture (frozen at the real time, with the same methods). A frozen clock doesn't tick, so rows made without moving it share one timestamp: order by `("-created_at", "-pk")`, and in tests advance the clock between steps whose order matters (a file after a decision).
- **Fake Gmail:** `GMAIL_SERVICE=onboarding.gmail.fake.FakeGmailService` keeps mail in memory (`FakeGmailService.outbox(to=...)`, `.fail.add("send")`, `.deliver(sender=, subject=, attachments={name: bytes})` to put a vendor reply in the inbox). In tests use the `fake_gmail` fixture.
- **Gmail service** (`onboarding.gmail`). Get it with `get_gmail_service()`; `settings.GMAIL_SERVICE` names the backend class, so a fake can be swapped in. Never call the Google client directly.
  - `send(to=, subject=, text=, kind=, html=, vendor=, thread_id=, in_reply_to=)` returns an `EmailLog`. **An API failure does not raise**: it returns a log with `status=FAILED` and the error, so check `log.status`. Call `send()` after your change commits (`transaction.on_commit`) or outside `atomic()`.
  - `fetch_inbox(query=None)` returns new `InboundMessage`s, oldest first, each already logged (`EmailLog` in/received, `vendor` empty; stage 0 matches the vendor). Messages already logged are skipped, and a partial unique constraint enforces it. The default query is `settings.GMAIL_INBOX_QUERY` (`subject:VND`, not sent by us).
  - `get_attachment(message_id, attachment_id, filename=)` returns bytes. Pass `filename`: stale attachment IDs are looked up again by name.
  - Every message in or out writes an `email.sent`, `email.failed` or `email.received` audit event. Scopes are `gmail.send` and `gmail.readonly`. Credentials are checked on first use, so the app and tests run without them.
- **Daily job** (issue 5.2, `onboarding.daily`): `daily.run()` runs `daily.STEPS` in order (`lists`: refresh the reference lists, #88; `holds`: expire overdue sender holds; `inbox`: `intake.poll(throttle=False)`; `auto_close`, `final_warnings` (7.2) and `reminders` (5.3); `renewals` (5.4)). A step returns a dict of counts; one that raises is reported in `result.errors` (`StepFailed` for an expected failure such as Gmail) and the rest still run. **Every step must be idempotent** (running twice a day sends nothing twice), because the cron retries. A cache lock (`daily:running`) skips a run while another is going. Each run audits `job.daily_ran` with every step's counts and errors. Triggers: `manage.py daily_job [--at]` (exit 1 on a step error) and `POST /jobs/daily/` (`config.views.daily_job`, CSRF-exempt, `Authorization: Bearer <DAILY_JOB_TOKEN>` compared in constant time; 404 while the token is empty, 403 on a mismatch, 500 with the summary if a step failed).
- **Reminders and auto-close** (issue 5.3, `onboarding.followup`, timings decided with the user): a vendor is **pending** while `invited`, `submitted` or `action_needed` (under review is the team's turn; final statuses are never touched). **Silence** runs from `silent_since(vendor)`: the latest audit event with actor `vendor`, `vendor.status_changed` (the system asked something new) or `vendor.invite_resent`, else the invite. After `settings.REMINDER_AFTER` (5 days, until day 12) `remind()` sends **one reminder per silence** (`email/reminder`, kind `reminder`, audit `vendor.reminded`): fresh status link plus, by status, a fresh form link (invited), the documents to send (submitted), or what's still open on the fix list (`expected.outstanding`) with a fresh correction link (action needed); it names the date we'll close. A reminder that failed to send is retried the next day. **On day 12** (`AUTO_CLOSE_AFTER - FINAL_WARNING_BEFORE`, 2 days; issue 7.2) `send_final_warnings()` sends **one final warning per silence**: `remind(vendor, final=True)`, the same email and fresh links led by the closing date ("Last reminder", subject "VND-… · Last reminder: we'll close this onboarding on <date>"), kind `final_warning`, audit `vendor.final_warning`; a failed one is retried the next day. A vendor first seen on day 12 or later gets only the final warning. After `settings.AUTO_CLOSE_AFTER` (14 days) `auto_close()` stores a system `Decision(auto_closed)` on the latest version (none before the form) with notes "Silent for N days; auto-closed." (the tracker's reason), audits `decision.made` and the status change, and after the commit `outcomes.auto_closed` sends `email/auto_closed` (kind `auto_closed`, no link) and runs `archive.finalise()`. The daily job runs `auto_close`, then `final_warnings`, then `reminders`, so a vendor already past 14 days gets no last email. A finished vendor's form link (the final warning's is still live on day 14) shows the used page, and `submit_form` raises `FormClosed`.
- **Expiry renewals** (issue 5.4, `onboarding.renewals`, decided with the user): the daily step `renewals.watch()` reads every **approved** vendor's latest version and the pack's `expiry_required` documents (insurance in India only if sent, the TRC elsewhere). **30 days or less** before the expiry date it opens a `Renewal` (vendor, doc type, `expires_on`; unique per date; `renewal.opened`) and emails notice 1 (`email/renewal`, kind `renewal`, `renewal.notified`) with a single-use **renewal link** (`access.Purpose.RENEWAL`, `/v/renew/<token>/`, `vendor_renewal`, `RenewalForm`) for the new expiry date, plus how to email the file; **7 days or less**, notice 2 with a fresh link (first seen that late: one notice). One email per vendor; `notices` counts once sent, so a failed one is retried. While a renewal is open (`expected.renewing(vendor)`), the expected changes are `renewal.<TYPE>` (the date, `renewals.enter_dates()`, `renewal.date_entered` by the vendor) and `documents.<TYPE>` (a usable file of that type after the renewal opened); `documents_received`, the status-page type picker and `_advance` accept input for an approved vendor only then. Once both are in, `_run` stores one **`renewal` version** (the details on record with the new expiry date; changed `[<expiry_field>, documents.<TYPE>]`), closes the renewals (`renewal.renewed`) and runs every check; approved again sends the approval email as **"Renewal accepted"** and archives the new file. **On the expiry date with the renewal still open**, it lapses (`renewal.lapsed`) and `pipeline.expiry_run()` stores a `renewal` version with the details on record (actor system, trigger `expiry`): DOC_EXPIRY fails, the vendor is `action_needed` and gets the pending email; Flow 3, the reminders and the auto-close take over. A file from an approved vendor with no renewal open is stored and changes nothing (`document.after_final`). **While a renewal is open, files from an unknown sender are held** as in edge case 4 (issue 7.3): confirmed → released, they count as the renewal's file; declined or no answer → `pipeline.sender_flagged()` runs every check at once as a `renewal` version (under review); only **complete** renewals (`expected.complete_renewals()`: date and file in) get their new date and close, the rest stay open, so after the reviewer approves `watch()` carries on with notices and the lapse. A lapse while a hold is pending uses the details on record; the held files stay held and the hold still works afterwards.
- `Submission`, `CheckResult`, `Decision` and `AuditEvent` extend `onboarding.models.AppendOnlyModel`. Saving an existing row, deleting one, or calling `.update()` / `.delete()` on their querysets raises `AppendOnlyError`. To change anything, write a new row (for submissions, a new version).
- Write audit events only through `onboarding.audit.record(action, actor=…, target=…, before=…, after=…)`, inside the same `transaction.atomic()` as the action. Actions are dotted lowercase `noun.verb` names (`vendor.invited`). The actor is `"system"` (default), `"vendor"` or a team `User`. Use `snapshot()` and `diff()` to capture before/after values. Admin classes that edit records extend `AuditedAdmin`.
- `Vendor.reference` is set to `VND-{pk:04d}` on first save. `Vendor.invited_email` raises `ValueError` if changed after creation.
- **Documents first** (issue 11.5, `onboarding.prefill`): the invite email and the form page suggest replying with the documents first ("We'll fill in what we can read from them"); form first works exactly as before, and a run still needs both. On GET the form opens with `prefill.suggestions(vendor)`: from the latest usable document of each type that was read and reads as its own type, the GST certificate gives legal and trade name, entity type (a constitution that fits one type only), address, state, postal code, GSTIN, PAN (GSTIN characters 3–12) and country IN; the PAN card the PAN and, only without a GST legal name, the legal name; the bank proof the account number (both boxes; IBAN or a labelled number passing its check), IFSC or SWIFT with its type, bank country and holder; the TRC country and tax ID; the insurance certificate its end of cover. Only values passing their format check (names in English letters); two documents that disagree leave the field blank. Each pre-filled field shows "From your GST certificate" (etc., translated) beside its label (`field.field.prefill_source` in `vendor/_field.html`) and stays editable; a notice says how many were filled. What was shown travels in a signed hidden `prefill` input (salt `onboarding.prefill`; a forged one counts for nothing), and `prefill.sources()` stores **`Submission.field_sources`**: `{field: {"source": "document", "document": "GST"}}` (left as read), `{"source": "edited", "document", "read"}` (pre-filled, then changed) or `{"source": "typed"}`, keyed by Submission field (tax IDs as `tax_ids.<TYPE>`). `pipeline.new_version(sources=)` takes the form's; every other version carries the previous ones forward with each changed field marked typed (`pipeline.carried_sources`). The document checks mark a match on a value pre-filled from a document with `prefilled: <TYPE>` in the row and say in the note that it proves nothing on its own; the review page lists **pre-filled values the vendor changed** (read vs submitted, `team_views.edited_prefills`). While the vendor is invited with documents in, the status page and the reminder say how many fields are filled in and waiting (`prefill.waiting`).
- **The vendor form** (issue 2.3) validates only choices, lengths and dates, plus one script rule (#89): the **legal name, trade name and account holder take English letters A–Z only** (digits, spaces and `. , & ' ( ) / - @ + :` allowed; no accents or other scripts, so "Müller" is typed "Mueller"), with a translated field error (`vendor_forms.ENGLISH_NAME_RE`); a name in Devanagari or Tamil would normalise to nothing and never be matched or screened. A correction checks only the names it unlocks (`VendorForm(names_checked=)`). Completeness and formats are the pipeline's named checks (stages 1–2), so a half-filled form is still stored. Identifiers are trimmed and upper-cased. The contact email is always the invited address, whatever is posted. The form writes the rule pack's tax slots into `tax_ids` (India: PAN, GSTIN unless "not GST-registered"; elsewhere: `TAX_ID`). Document expiry dates are entered on the form (`insurance_expiry`, `trc_expiry`); the files arrive by email. After the form, a `form_received` email lists the documents to send and carries a fresh status link. Mark elements with `data-pack="IN"` / `"GENERIC"` to show them for one pack only.
- **Rules engine** (issue 2.4): write a check as `@engine.check("CODE", Stage.X, title="…", rule="… → fix.", authority="…", kind="Structure", outcomes=("pass", "na", "fix"), packs=("IN",), needs_documents=…)` in `onboarding/rules/checks/stageN.py` (the **catalogue** fields, #93: the plain-language rule with what happens when it fails, the authority or source behind it from design.pdf §7, `kind` from `engine.KINDS` (Structure, List, Document, Own records, Policy; two as "List / Structure"), every outcome it can return, and the rule packs, default both; all required, and **a run raises `TypeError` if a check returns an outcome it didn't declare**), returning `engine.passed()`, `na()` (not applicable, with the reason; #92), `warn()`, `fix()`, `review()` or `reject()`. Checks read only the `Context` (submission, previous version, rule pack, latest usable document per type, unrecognised and held documents, `clock.now()`, and `lists`: the reference list versions pinned when the run started, #88); only stage 5 queries the database, besides lookups in the pinned lists. Vendor messages are translatable and run under the vendor's language; review/reject never store a vendor message. **What a check reads** (#94) is declared on `@check` too: `reads=` (Submission fields, `tax_ids.<TYPE>`, `vendor.invited_email`/`vendor.reference`, `holds`; or a callable `ctx -> names`, as COMPLETE_FIELDS uses for the pack's required fields), `documents=` (types, or `"*"` for every document in use, unrecognised included), `lists=` (`"ifsc"`, `"ofac"`) and `database=` (what stage 5 compares against); `engine.inputs()` snapshots them into `CheckResult.inputs` when the check runs (each document with its file, SHA-256, format and reading: status, source text layer / OCR, engine), never recomputed. Every evidence key and read field needs a label in `onboarding/rules/evidence.py` (`tests/test_check_inputs.py` fails on one that would be humanised). `engine.run(submission, trigger=, source=)` writes a **`RunRecord`** with the results (#95: `trigger` as passed by the pipeline: form, documents, document_types, correction, full_resubmission, sender_declined, sender_expired, renewal_date, expiry; `source` from `pipeline._run`: `emails` (EmailLog pks of the run's documents), `staged` (StagedCorrection pks), `hold` (the SenderHold a declined/expired run answers); `settings.RULES_VERSION`; `engine.RULES[status]` and `engine.deciding(results, status)`, every check with the deciding outcome, also in the `decision.made` audit; `engine.coverage(results)`). Runs from before #95 have none and pages say "Not recorded". It runs every check once per version (a re-run needs a new version), stores one `CheckResult` each (`duration_us`), and decides reject > review > fix > approved (warn and n/a pass). **Until a documents email has arrived, `needs_documents` checks wait and no status is decided** (vendor stays `submitted`). Side effects of a decision (emails, archive) register with `@engine.on_decision(status)` and run after the commit.
- **Inbox intake** (issue 2.5) goes through `onboarding.intake.poll()` only. It fetches new mail, then processes every inbound `EmailLog` with no `processed_at`, oldest first, one transaction each (a Gmail failure leaves it for the next poll). The `VND-####` in the subject picks the vendor; the sender must be the invited address, or the documents are stored `held` (onboarding, or an approved vendor with a renewal open, 7.3; a finished onboarding with no renewal holds nothing) and trigger nothing until the invited address confirms (see **Unknown sender**). A type word anywhere in the file name names the type (`intake.classify`: a whole word, any case, extension ignored, so `PAN_acme.pdf`, `acme-pan.pdf` and `Acme GST certificate.pdf` all work; `PANCARD`, `GSTIN`, two different types or none is `UNKNOWN`). The vendor can also set any document's type on the status page (see below). Each attachment is downloaded once to store its SHA-256, size and **format** (`Document.file_format`, from the first bytes by `onboarding.reader.sniff.file_format()`: `pdf`, `jpeg`, `png`, or `""` for anything else; `None` = never inspected, e.g. a row made outside intake), never the file. `settings.DOCUMENT_MAX_BYTES` (env, default 10 MB) is the size limit (11.1). **Every attachment is read then too** (11.2), held ones included: `reader.read(data, fmt)` reads the PDF text layer with pypdf (first 10 pages) and `intake.save_reading()` stores one `DocumentReading` per document (status read / not_read + reason, source, engine + version, pages, PDF metadata, `fields` = `{"ids": {kind: [values]}, "numbers": [9–18 digit runs]}`, `identifiers` = `"PAN:…"`, `"GSTIN:…"`, `"IFSC:…"`, `"MICR:…"`, `"ACCOUNT:…"` (labelled), `"IBAN:…"`, `"SWIFT:…"`, `"UDYAM:…"` with a GIN index), audited `document.read`. The text is dropped right away; GSTINs and IBANs are kept only with a valid check digit. **Images (JPEG, PNG) and PDFs with no text layer go through OCR** (11.3, `reader.ocr`): the local `tesseract` binary (`settings.TESSERACT_CMD`, default `tesseract` on PATH; on Windows also `C:\Program Files\Tesseract-OCR` or `%LOCALAPPDATA%\Programs\Tesseract-OCR`), LSTM `eng`, `--psm 3`, single-threaded (`OMP_THREAD_LIMIT=1`), fed a greyscale PNG over stdin; PDF pages rendered with pypdfium2 (at most `OCR_MAX_PAGES` = 3), every page downscaled to `OCR_MAX_SIDE` = 2000 px, `OCR_TIMEOUT` = 20 s per file. Source `ocr`, engine = the Tesseract version line. Not installed, timed out, unopenable, or under 3 legible characters → not_read with the reason, never a failure. PAN, GSTIN and IFSC patterns allow a single space inside the token (OCR splits them), removed afterwards. Reading runs inside the request that reads the inbox, so gunicorn's timeout is 120 s. Checks reach a document's reading through `ctx.reading(document)` (None for a row made outside intake). **What a reading holds** (11.4): `fields.labels` ("Label: value" lines, or the value on the next line, from the rule pack's `FIELD_LABELS`: name, legal/trade name, constitution, address, holder, enterprise name/type, insured, policy, period, country, tax ID, valid until, the PAN card's date of incorporation: read, not compared), `fields.derived` (address state + postal code, `cover_to`, `valid_until` and `incorporated_on` as ISO dates, the Udyam number's state) and `fields.markers` ({type: markers found} from `packs.DOCUMENT_MARKERS`); `type_read` is the type with the most markers (a tie reads as none). `reading.label(key)` prefers the derived value. **Re-typing at intake** (`intake.retype`): when the text reads as a known type and carries none of the file-name type's markers (or the name gave none), the document is filed as the type read, `DocumentReading.declared_type` keeps the name's type, audited `document.retyped`; a type picked on the status page is never changed by a reading. Usable documents go to `pipeline.documents_received()`, which stores them and starts a run only once nothing expected is outstanding (see **Expected changes**); under review they re-run every stage at once, and after a final status nothing re-runs (5.4). Triggers: `manage.py process_inbox`, the team's POST `/inbox/check/` (`check_inbox`, 15 s throttle) and the vendor's status-page Refresh (`reference=`, 30 s per vendor); throttles live in the cache. **The Check inbox notice always names the check's time and what it changed** ("Inbox checked at 20:51:03: 1 new email, 3 documents. VND-0003: Submitted → Approved."); a repeat click inside the throttle reports that same check (`intake.last_check()`, cache key `intake:last`) or says one is still running, never a stale "checked recently" (#60). The button disables itself on submit (`static/js/check_inbox.js`).
- **Check codes** (stages 0–5): `INTAKE_SENDER`, `INTAKE_FILE_TYPES`, `INTAKE_FILE_CONTENT` (fix; each typed document in use is PDF, JPEG or PNG by its bytes, not empty and within `DOCUMENT_MAX_BYTES`, flagged `documents.<TYPE>` so a new file answers it; unrecognised files are left to `INTAKE_FILE_TYPES`, never-inspected ones skipped with a note, n/a when none was inspected; 11.1) · `COMPLETE_FIELDS`, `COMPLETE_DOCUMENTS` · `FORMAT_PAN`, `FORMAT_GSTIN`, `FORMAT_TAX_ID`, `FORMAT_BANK_ID` (fix; an IFSC must also be on the RBI IFSC list in use, #88), `FORMAT_ACCOUNT_NUMBER` (an IBAN also needs its country's length from `packs.IBAN_LENGTHS`, SWIFT IBAN Registry; `IBAN_COUNTRIES` is its keys; #89), `FORMAT_ACCOUNT_MATCH`, `FORMAT_EMAIL`, `FORMAT_PHONE` · `CROSS_PAN_GSTIN` (review), `CROSS_GSTIN_STATE`, `CROSS_GSTIN_REGISTRY` (#99, decided with the user: the GSTIN looked up on the simulated GST registry in use, `ctx.lists.gstin()`; not listed → fix (`tax_ids.GSTIN`); Cancelled or Suspended → review; neither the declared legal nor trade name `names_match` the registry's legal or trade name → review, side by side; no registry imported → pass with a note; n/a outside India, blank or malformed (FORMAT_GSTIN asks)), `CROSS_PAN_ENTITY` (every PAN holder letter: C company, P individual / proprietor, F firm, T trust, H HUF, A AOP, B BOI, G government, L local authority, J artificial juridical person; only "other" is n/a; #89), `CROSS_HOLDER_NAME` (review; `names_match`, so the fixed abbreviation list applies, never fuzzy; #89), `CROSS_PAN_NAME` (review; 4.7), `CROSS_BANK_COUNTRY` (fix; IBAN prefix, SWIFT letters 5–6, IFSC → IN, routing → US, sort code → GB vs the bank country; 4.8), `CROSS_BANK_ABROAD` (review; bank country ≠ country of registration; 4.8) · `DOC_EXPIRY` (warn within 30 days), `DOC_REUSED` (fix; one file, by SHA-256, sent as two document types: the first type in the pack's order keeps it; 4.9), `DOC_IDS_MATCH` (review; the PAN card has the declared PAN, the GST certificate the GSTIN (if GST-registered), the bank proof the account number (labelled, IBAN or any 9–18 digit run; leading zeros ignored) and, when it prints any IFSC/SWIFT, the declared one; mismatch or not found → review with evidence `matches` (rows from `reader.compare`) and `not_read` {type: reason}; nothing read → n/a; 11.2; plus a MICR printed on the bank proof must be the declared IFSC branch's MICR from the RBI list in use, 11.4), `DOC_TYPE_MATCH` (fix when a document read carries none of its type's markers: it reads as another type (the vendor's status-page pick) or as nothing, fields `documents.<TYPE>`; a file intake re-typed is a fix asking for the type its name claimed (`documents.<NAMED TYPE>`) unless a usable file of that type is already in, then only noted; never warn (decided with the user); 11.4), `DOC_DETAILS_MATCH` (review on a mismatch: PAN card name, GST legal and trade name, constitution of business vs entity type (`packs.CONSTITUTION_ENTITY`), GST address state vs the form's state, bank holder, Udyam enterprise name and state (`packs.UDYAM_STATES`), insured name, TRC name, country and tax ID; names via `names_match`; a detail not printed is only noted; 11.4), `DOC_EXPIRY_MATCH` (review; insurance end of cover / TRC validity read vs the date on the form; 11.4), `DOC_CROSS_MATCH` (review; the PAN card's PAN vs the PAN inside the GST certificate's GSTIN, documents against each other; 11.4), `DOC_METADATA` (review; a PAN, GST, MSME or TRC PDF whose Producer/Creator names an image or online PDF editor from `packs.EDITORS`; 11.4). The comparison checks skip a document that doesn't read as its own type (DOC_TYPE_MATCH asks for it) and list it under `not_read` with the reason · `RISK_DUPLICATE_BANK` (reject), `RISK_DUPLICATE_TAX_ID` (reject), `RISK_PREVIOUSLY_REJECTED` (review; bank account, PAN, GSTIN or same-country tax ID in any version of a vendor whose rejection came before this vendor was invited, so an original is never flagged by the copycat it got rejected; 4.11), `RISK_DOCUMENT_REUSED` (review; the same file as another vendor's non-held document, any status; 4.9), `RISK_DOCUMENT_IDS_REUSED` (review; a PAN, GSTIN, labelled account number, IBAN or Udyam number read from this vendor's documents also read from another vendor's non-held documents, any status, by `identifiers__overlap`; IFSC, SWIFT and MICR never count; catches a re-saved document SHA-256 misses; 11.4), `RISK_SHARED_CONTACT` (review; the same phone, contact email or address words + postal code as another approved or in-progress vendor's latest version; 4.10. Normalised first (#89): phones to E.164 with `phonenumbers`, read with each vendor's country of registration; emails lower-cased without `+tags`, dots dropped and googlemail.com read as gmail.com for Gmail (`packs.GMAIL_DOMAINS`); addresses with `packs.ADDRESS_ABBREVIATIONS` (Rd, St, Ave, Flr, Opp, Nr, Bldg) written out), `RISK_SANCTIONS` (review; legal name, trade name or account holder on the OFAC SDN list, exact after `normalise()` with word order ignored, names under 5 letters skipped; the evidence names the list version; 4.12, #88; no list imported → pass with a note. Then **near** (#89, decided with the user): word by word, each word of a listed name matches its own word of the vendor's name, as it is or (4+ letters) by rapidfuzz Jaro-Winkler >= 0.92 or one edit; extra vendor words don't matter; a one-word listed name only as it is (`sanctions.near`, an in-memory word index per list version, `reference._near_index`). Evidence `<field>_match` (exact / all words / similar) and `<field>_score` (the weakest word's Jaro-Winkler). Whole-name Jaro-Winkler was rejected: it sent about 1 in 9 ordinary company names to review), `RISK_DETAILS_CHANGED` (review; issue 3.3), `RISK_RESUBMISSIONS` (review). **Duplicates** (4.1) compare against the **latest version** of every other vendor that is submitted, action needed, under review or approved (rejected and auto-closed don't count): the bank account is the same account number (leading zeros ignored) at the same **bank**: identifier type + IFSC characters 1–4, SWIFT 1–6, else the whole identifier (#88), so another branch of the same bank still matches (`RISK_PREVIOUSLY_REJECTED` too); PAN and GSTIN by `tax_ids__contains`, and the generic `TAX_ID` only within the same country. **Resubmissions** count the `correction` and `full_resubmission` versions (documents re-runs don't count); more than 3 → review. Every check always stores a row. **A check that doesn't apply returns `engine.na(reason)`** (outcome `na`, #92: another pack, a blank value, nothing read, a first version), never a pass, so "checked and fine" never looks like "not checked"; a check that tested part of its rule (an IFSC well formed, no IFSC list imported) still passes with a note, and so does `RISK_SANCTIONS` with no OFAC list imported ("Not screened against the OFAC SDN list: no list imported."; decided with the user, so a missing list behaves the same for both; analytics shows it Missing). `na` ranks below pass (`engine.SEVERITY`): a stage with a pass and an n/a shows pass, a stage where every check was n/a shows the `na` node; team pages show a grey "n/a" pill (`.outcome--na`, `{{ outcome|outcome_label }}`), vendors see an all-n/a stage as "Not applicable"; analytics never counts n/a as a signal. A blank value is n/a in the format and cross-field stages (stage 1 already asks for it), so each problem is one fix item. Flagged `fields` use Submission field names, plus `tax_ids.<TYPE>` and `documents.<TYPE>`; Flow 3's correction form unlocks these.
- **Pending email** (issue 3.1, `outcomes.send_pending`): every `action_needed` decision emails the run's fix items (`outcomes.fix_items()`: only `fix` rows, in stage order, each with its vendor message), a fresh correction link (supersedes the last one) as the CTA, and a status link. Review/reject reasons never appear, and an under-review run sends no pending email. Each later run that is still `action_needed` sends the current list again. A correction link whose vendor is no longer `action_needed` gets a status link from "Email me a new link".
- **Correction form** (issue 3.2, `vendor_correction`, `/v/fix/<token>/`): open only while the vendor is `action_needed` (otherwise the used page). It shows the run's fix messages and **only the flagged fields** (`pipeline.flagged_fields()` → `vendor_forms.unlocked_fields()`: `tax_ids.PAN` → `pan`, `tax_ids.GSTIN`/`gst_declaration` → GSTIN + the not-registered choice, `state_region` → the pack's state field; `documents.*` and `contact_email` have no field). The form is bound from `initial_from()` of `pipeline.current_values(vendor)` (a correction already sent and still waiting stays in), and only the unlocked names are read from the POST, so a forged field changes nothing. `pipeline.submit_correction()` spends the link and stages the values as a `StagedCorrection` (`correction.staged`); the run that takes it, once nothing else on the fix list is outstanding, stores one `correction` version with every change since the last run (fields, then `documents.<TYPE>`). The vendor then lands on a fresh status link. A post that changes nothing stores nothing. Document-only fixes show no form: the files come by email.
- **Resubmission request** (issue 3.3, `vendor_resubmit`, `/v/fix/<token>/resubmit/`, reached only from the correction page): the vendor picks sections (`ResubmissionRequest.Section`) and says why. `pipeline.request_resubmission()` grants it at once (`resubmission.requested` by the vendor, `resubmission.granted` by the system, one open grant at a time). While a grant is open (`open_grant()`: granted, no `submission` and nothing staged yet) the same correction link shows the **whole form** (`vendor/form.html`, `resubmission=True`, prefilled from `current_values()`); `submit_resubmission()` spends the link and stages the values like a correction; the run that takes them stores a `full_resubmission` version and links it on the request (`resubmission.used`). The team vendor page lists the requests.
- **Rejection** (issues 4.2, 7.1, `outcomes.rejected`): every `rejected` decision, the system's (a duplicate) or a reviewer's, sends `email/rejection` with **one fixed generic reason** ("Reason: your application doesn't meet our vendor onboarding requirements.", the same for every rejection, translated) and a **status link** ("See your status"), then `archive.finalise()`. `send_rejection()` renders from the vendor and the link only, never the decision, so no check, note or evidence can reach it (invariant 5).
- **Manual review** (issue 4.3, `onboarding.review`, decided with the user): entering `under_review` emails a **team alert** (`outcomes.under_review`, kind `team_alert`, English, internal notes + a link to `/review/<ref>/`) to **active reviewers only**; with none active it goes to active admins (`review.alert_fallback`), with nobody it is skipped (`review.alert_skipped`). Later runs while still under review don't alert again. `/review/` (`review_queue`) lists every vendor under review, longest waiting first, plus the latest reviewer decisions. `/review/<ref>/` (`review_detail`) puts the decision form at the top of the left column (#98; Invited, Run, In review below it; the IFSC and the Status rule in a closed "Details"), and shows each review/reject flag **first** (cards with a red-tint strip "1 of N · stage"), then **Changed since run N** right under them; decisions past the latest 2 fold under "N earlier". It shows with its rule and **evidence side by side**; a "Show all N checks in this run" link (`?checks=all#all-checks`, no JS; "Flagged only" goes back) adds every check of the run by stage (`runs.stages()`: each with its counts per outcome, n/a visible, the flags marked "Flagged above."); the facts show the **Status rule** and the checks that set it (from the run record). Side by side: (`runs.SIDE_BY_SIDE` for declared-vs-found pairs, used when a row has both values; any `<key>_before`/`<key>_after` evidence as Earlier runs | This run; a document check's `matches` evidence as Declared | Read from the document, each row labelled match / mismatch / not found, 11.2), "Changed since run N", the IFSC's bank, branch and MICR (from that run's `FORMAT_BANK_ID` evidence, #88), the sender holds and every decision. POST `decide/` (`review_decide`; needs `onboarding.add_decision`, which the reviewer role has) calls `review.decide()`: a **note is required**; it stores a reviewer `Decision` (`decided_by`, `notes`, `is_override` = approved past the flags), audits `review.decided`, sets the status and runs the same `on_decision` handlers after the commit (`engine.after_decision`): approval or rejection email, then the archive. Only vendors under review can be decided (`ReviewClosed`).
- **Unknown sender** (issue 4.4, `onboarding.holds`, decided with the user): an email with the reference from any other address creates a `SenderHold` (pending; `sender.held`) and its documents stay `held`; `email/sender_confirm` goes **only to the invited address** with a status link. The status page shows a card per pending hold (during a renewal too) with **Yes, they're ours / No, I don't know this sender** (POST `/v/status/<token>/holds/<id>/`, `vendor_sender_hold`). Confirm → `document.released` per file, then `pipeline.documents_received()` (a released file counts as received for the expected list). Decline, or **no answer within `SENDER_CONFIRM_TTL` (5 days)** → declined / expired, then `pipeline.sender_flagged()` runs every check now (skipping the expected-changes gate) once the form and the vendor's own documents are in, else the first run picks it up. `INTAKE_SENDER` reviews on any declined/expired hold and passes (with a note) while holds are pending or confirmed. `holds.expire_overdue()` runs at every inbox poll (and in the daily job later). A finished onboarding holds nothing new, except during a renewal (7.3; see **Expiry renewals**). **Which holds a run weighs** (`engine.holds_for()`): every hold, or, once the vendor has been approved, only those made since the latest approval before the run, so a sender a reviewer already accepted doesn't send every renewal to review.
- **RISK_DETAILS_CHANGED** (stage 5, issue 3.3, decided with the user): bank account, bank identifier, PAN or GSTIN that differs from a value declared in **any** earlier version → review, even when the earlier value was flagged to fix (strict). Blank → filled is not a change. Comparing with every earlier version keeps the flag on later runs (a documents email can't wash a bank swap out). Evidence is `<key>_before` (earlier values) / `<key>_after`.
- **Vendor status page** (issue 2.8, `/v/status/<token>/`): live from the invite, it shows the latest verification run on the **vertical stage rail** (#62): six stages then the decision pill, the line filled as far as the run has got. Nodes are passed, fix (each vendor message under it), a neutral "Checked" for review/reject (never a red node), waiting or none; after a rejection every node is "Checked" with no message (the rejection email links here). Above the rail, **"What we're waiting for"** lists `expected.expected_changes()` (each item Received with its time, or Waiting; "N of M in"), hidden when nothing is expected; the run label shows only once the version has run. Below the rail: the documents received (never held ones). Refresh is a POST that runs `intake.poll(reference=)` for that vendor (30 s throttle) and redirects back; no polling, no script. Build vendor-facing rail steps with `views.vendor_stages()` so disclosure rules stay in one place.
- **Document types on the status page**: while the onboarding isn't finished, each received (not held) document has a type picker (the rule pack's types; every type before the form), saved with POST `/v/status/<token>/documents/` (`vendor_document_types`). `pipeline.assign_document_types()` audits each change (`document.type_assigned`, actor vendor); a picked type counts as that document received, as a new file would, so it can complete the expected list and start a run (under review it re-runs at once). Only this vendor's usable documents and listed types are taken. The stage 0 fix for an unrecognised file points the vendor there.
- **Stage step-through** (issue 2.10, redesigned in #62; `step_through`, `/tracker/<ref>/v<version>/`, team only), laid out as the design study's step accordion: run facts and the run switcher (left, sticky) · the vertical stage rail (middle) · a detail card for the selected step (right, sticky) with every check's rule, outcome, internal note, vendor message, evidence (side by side where it compares, else labelled pairs), what it read (a closed "What it read" disclosure), flagged fields and duration, plus "Changed since run N" (the actual previous run; `runs.changes()`, labelled fields, tax IDs as "PAN …, GSTIN …"). The facts column shows the run record: **Started by** (the trigger, each email linked to the vendor page's `#email-<pk>`, the corrections or the sender hold) and the **Rules version**; the decision panel shows **How the run was decided** (the rule line and the checks that set it, linked to the catalogue) and a **Coverage** table (stages × outcomes, an all-n/a stage marked "All n/a"); each stage panel lists its counts per outcome. Both the step-through and the review page build each check with `runs.check_view(result)` and render it with `components/check_detail.html` (team pages only), in lists through `components/check_row.html`. **Less to read at once** (#98): in each stage panel the checks that need a look (warn, fix, review, reject) show in full first; passed and n/a checks fold into one row each (title · code · outcome chip, `team_views.QUIET`) that opens to the same detail. Each check reads rule → note → evidence → "Vendor sees" (a Zamp-blue rule) → "What it read". The facts column shows the result, the outcome counts as chips and the trigger (its emails, corrections or hold folded under "From"); the rules version and time sit in a closed "Run details". The decision panel opens with a block tinted in the status pill's colour (`.result--<status>`, the rule line inside); the ordering sentence stays and **Coverage** is a closed disclosure. `?stage=N` (6 = the decision) selects a step and moves the progress line there; with no `?stage` the whole run shows and the first stage that didn't pass is selected. Every stage and Prev/Next is a link, so it works without JS; `static/js/step_through.js` switches in place, adds Play/Pause, ←/→ and Space, and keeps the URL in step (reduced motion: Play jumps to the decision).
- **The stage rail** (`components/stage_rail.html` + `onboarding/rail.py`, #62) is the one way to draw a run's progress. Build steps as dicts (index, counter, name, node, label, note, messages, href, status), then `rail.finish(steps, cursor=, selected=)` marks reached/linked/ahead/current. Nodes: pass (olive) · na (every check at the stage n/a; dashed) · warn (olive ring) · fix (Zamp blue) · review (the only red node) · reject (ink square) · checked · waiting · none · decided; the line is olive as far as the run passed (#98). Never name a step key `items` (Django resolves a missing key to `dict.items`).
- **Archive summary** (issue 11.6, `archive.summarise`): every run (`engine.run`, once a status is decided) writes one `ArchiveEntry` (append-only, unique per document and run) for each document in use: `file` (type, name, format, sender, subject, received, size, SHA-256), `declared` (`archive.declared_for`: the PAN card → PAN + legal name; GST certificate → GSTIN, names, entity type, state, or the declaration; bank proof → holder, account, bank identifier, bank country; MSME → legal name + state; insurance / TRC → the expiry date entered, plus the TRC's country and tax ID), `reading` (status and reason, source, engine, read at, pages, PDF metadata, type read vs filed vs named, identifiers), `matches` (the `reader.compare` rows: identifiers, details, expiry, MICR) and `cross` (PAN card vs GSTIN from `DOC_CROSS_MATCH`; identifiers also on other vendors from `RISK_DOCUMENT_IDS_REUSED`). It is built from what intake stored, so it stays complete if the email is deleted; earlier runs' entries are never rewritten. Every fetch from Gmail (`finalise`, `record_pack`) stamps `Document.verified_at`; a file Gmail no longer returns gets `missing_since` once (audited `document.missing`), cleared when it is fetched again. The vendor page shows an **Archive** section (`team_views.archive_cards`: each document's latest entry as a card with file details, Gmail state, what it proves, how it was read, and a Declared / Read / Result table), and the record pack's `manifest.json` has `"archive"`. **Run export** (#97): `runs.export(submission)` is one verification run as JSON (vendor; run: version, kind, trigger and its label, actor, source, rules version, changes; decision: status, rule, deciding checks; every decision on the run; coverage; every check with its stage, title, rule, authority, kind, outcome, vendor message, internal note, inputs, evidence raw and labelled, fields, duration). Team only: `run_export` (`/tracker/<ref>/v<n>/run.json`, attachment, `no-store`, audited `run.exported`), linked from the step-through as "Download run (.json)"; the record pack has `manifest["runs"]` and one `runs/run-N.json` per run.
- **Onboarding tracker** (issue 2.11) is the team home (`tracker`): KPI strip (In pipeline · Auto-approved % · Needs judgement in red · Median time to decision), then one row per vendor with Stage (the worst check's stage, e.g. `4/6 CROSS-FIELD`, or `6/6 RISK` when all pass; links to the step-through), status pill, Reason (the worst check's internal note, a sentence) and Last action; filter by status and invite date. The vendor page (`vendor_detail`) has the expected changes (while any), the version history, documents (hash, held, archived), emails, audit events, the record pack and (admins, while invited) Resend invite. `/audit/` (`audit_trail`) filters by vendor, action prefix, actor and date, 20 per page; "Download .log" (`audit_trail_log`, `/audit/audit-trail.log`, #57) streams every event matching the same filters, oldest first, one line each (time, vendor, actor, action, before/after JSON), and is itself audited as `audit.exported`. **Team** (`team`, admins only, 7.5): the members table (add, edit, email a set-password link) and every **vendor link** (vendor, purpose, issued, expires, state live/used/expired from `access.state()`; filter by vendor, state, purpose; 20 a page; never the token). **Expire** (`team_link_expire`) calls `access.expire()` (audited `access_token.revoked`); **Email a new link** (`team_link_send`) sends `views.send_new_link(vendor, new_link_purpose(token), actor=admin)` to the invited address only, with no throttle (audited `access_token.issued` by the admin and `access_token.resent`). The Django admin stays available to admins as the raw data view (#98).
- **Expected changes** (`onboarding/expected.py`, decided with the user): every check runs again only when **everything we asked for is in**, not on every input. Before the first decision the list is the form and the first documents email (one run on version 1, whichever comes last; nothing runs on the form alone, and a missing document still comes back as a fix, so edge 3 holds). While `action_needed` it is the pending email's fix list: one item per `fix` row, a missing document one item per type (in once a usable file of that type arrives after the decision, new, retyped or released; the file on record is why it was asked for), a correction or full resubmission answers every field item (the run judges whether each is fixed), `DOC_EXPIRY` is answered by either, and an unrecognised file is in once it has a type or a recognised file arrives. Inputs that complete nothing are stored and logged as `pipeline.waiting` (with the keys still awaited) and go into the next run; corrections wait as `StagedCorrection` rows, so a version is still always a run. Under review there is no list: a new or retyped document re-runs at once (decided with the user). `pipeline._advance()` is the one gate; every input calls it.
- Submission kinds: `initial`, `correction`, `full_resubmission`, `documents` (same fields, new documents arrived: a re-run), `renewal`.
- **In the UI a submission version is a "verification run"** (#61): every check runs on everything received so far, once the expected changes are in. Show "Verification run 2 · Documents received" / "Run 2", captioned with `{{ submission.kind|run_label }}` (Form submitted, Documents received, Correction, Full resubmission, Document renewal). Never say "version" or "v2" on a page; the model and code keep `Submission.version`.
- Submission fields are typed columns. Tax IDs are a JSON list of `{"type", "value"}` pairs with a GIN index; look them up with `tax_ids__contains=[{"type": "PAN", "value": ...}]`.
- **UI building blocks** (issue 0.6). Check `/ui/` (team only) to see every component before building a screen.
  - Team pages extend `team/base.html` (always English, no `{% trans %}`). Vendor pages extend `vendor/base.html` (every string translatable; pass `vendor` to show its reference). Use the classes in `static/css/theme.css`, not new one-off styles.
  - **One global header and footer** (`components/site_header.html`, `site_footer.html`) on every page, the Django admin included; pages pick `audience="team"` or `"vendor"`, never their own chrome. Vendors never see team links. The footer credit is its own row, **"Built by Devaj Rathore 👾"** in Geist 22px with GitHub ↗ and LinkedIn ↗ as hairline pills (#98; vendor pages translate "Built by %(name)s"); keep it. The name is a button (easter egg): a click plays `static/audio/meow.mp3` and a cat peeks in from a random screen edge (`static/js/cat.js`, `.peek-cat` in `chrome.css`). Team pages and the admin only; vendor pages keep the plain name and no script. It shows no clock (#58): only the year and the product name. The footer's "Records" column (admin changelists) shows to admins only; its "System" column (Style guide, Health check) shows on every team-side page, signed in or not (never on vendor pages). The footer is kept compact (tight padding, one row of columns). The header's mark links to the home page; signed out, the header shows the mark and "Log in". The current nav link has a 2px Zamp-blue rule. The header shows the member's **full email** over their role, never truncated or upper-cased; `{{ user.email|meta_size }}` steps the font from 12 to 11 to 10px as the address grows (#59), and the end column is never narrower than its content.
  - The team nav (`TEAM_NAV` in `onboarding/templatetags/ui.py`) resolves by URL name, else shows "soon". Tracker (`/tracker/`) and Audit trail (`/audit/`) are real pages since 2.11, Review queue (`/review/`) since 4.3, Analytics (`/analytics/`) since 4.6, Checks (`/checks/`, the check catalogue, both roles; every check by stage with its rule, authority, kind, outcomes and packs, anchored `#CODE`; the step-through and review page show each check's rule and link its code there) since 8.2, so nothing shows "soon" now. **Team** (`/team/`, 7.5) and **Admin** (`/admin/`, #98) are admin-only items: an entry's third element `"admin"` hides it from reviewers (header, footer and home page). Register these names: `tracker`, `review_queue`, `analytics`, `check_catalogue`, `audit_trail`, `team`, `invite_vendor`, `logout`. "Invite vendor" shows only to `user.is_admin_role` and opens `/invite/`.
  - **Vendors are created only by the invite** (`onboarding.invites.invite`, issue 2.2): the admin's Vendor add form is off, and an address that is already onboarding can't be invited again. The invite email carries a single-use form link and a reusable status link (the status page is live from the invite). Resend (invite page or admin action) issues new links and works only while the status is `invited`. `settings.LANGUAGES` lists the invite languages (English, Hindi, Tamil, German; 6.1).
  - The admin index shows its app modules side by side in a grid (vendor onboarding first), with recent actions on the right.
  - Show a status with `{% load ui %}{% status_pill vendor.status %}`; never pick pill colours by hand.
  - **Colour as a signal** (#98, decided with the user: more colour, still the study's palette, one accent per component). Outcomes are tinted mono chips (`.outcome--pass` olive tint, `--fix` pale blue + Zamp blue, `--review` red tint, `--reject` ink, `--warn` cream, `--na` grey; a count row is `.outcomes`), the same colours as the rail nodes. KPI strips are `kpis kpis--toned` with `tone=` per cell on `components/kpi.html` (tracker: In pipeline blue · Auto-approved olive · Needs judgement red tint (alert) · Median indigo; analytics: approval olive, first-time-right blue, median indigo, fraud signals pink, speed cream). Bars fill indigo; status bars take their pill's colour (`.bar--<status>`); `.bar--alert` stays red for fraud signals. The tracker's Stage cell is an outcome chip in the worst check's colour (`tracker.Row.outcome`; the review queue's in red); audit actors are `.actor` tags (vendor blue, team member indigo, system grey); Waiting chips are `.chip--blue`, document matches `.chip--pass`; a changed value (`.diff__after` after a before) sits on pale blue; finished rows grey their chips; analytics sections carry a `.mark-dot` in their KPI tone. The vendor status page's headline sits in a block tinted by status (`.result--<status>`) and "What we're waiting for" is a `card--blue-panel`. Login and password pages float their form card on the atmosphere art (`.auth-art`). Tints live in `tokens.css`'s second `:root` (`--olive-tint`, `--indigo-tint`, `--pink-tint`); the study's verbatim `:root` line stays untouched.
  - Emails: write `email/<name>.txt` + `.html` extending `email/base.txt` / `email/base.html` (inline styles only, and optionally `<name>_subject.txt`), render with `onboarding.emails.render_email()`, then send through the Gmail service.
  - `tests/test_ui.py` fails on any `box-shadow` other than `none` or any `font-weight` above 500 in the stylesheets.

## What the submission must do

From `Zamp Case Study.md`:

1. **A link to the working process, live and runnable.** It must accept a real input, run it through the logic and produce a real output.
2. **A simple UI that shows each stage as it runs.**
3. **A dashboard of past runs.**
4. **A demo video of 5 minutes or less**, screen-recorded with a real voice (no AI voice). It covers the happy path and at least one edge case, narrated, with no slides or editing.

If the submission moves forward, it is demoed live in a follow-up interview.

## Stack and platform

- **Django + Postgres, hosted on Render** (free tier) **as a Docker image** (`Dockerfile`, issue 11.3: native Python on Render can't install Tesseract). Django provides the admin, auth, ORM and i18n.
- **Documents are read locally, never by an API or LLM** (epic #84): the PDF text layer with **pypdf**, scans and photos with a pinned local **Tesseract** (Pillow + pypdfium2 prepare the pages; 11.3). No vision model or local LLM: too heavy for 512 MB and not traceable to a rule.
- **The Gmail API handles all email**, both sending and reading the inbox, over HTTPS. Render's free tier blocks SMTP ports, so **never use SMTP** or Django's SMTP email backend.
- **The logic is purely rule-based, with no LLM anywhere.** Every decision must be deterministic and auditable.
- **Django i18n** translates everything the vendor sees (English, Hindi, Tamil, German; `locale/`).
- **The team UI** (tracker, review queue, analytics, audit trail, Team) is the onboarding tracker; **Django admin** is the raw data view, **for admins only** (#98).
- **pytest** runs the tests.

| Platform limit | What to do |
|---|---|
| Render's free Postgres expires 30 days after creation (with 14 days' grace to upgrade) and holds 1 GB | Keep it in mind for timing and archive size |
| Render's free web service spins down when idle and takes about a minute to wake | Open the site about 2 minutes before recording or demoing |
| Render's native Python can't install system packages (Tesseract) | Deploy the `Dockerfile` (Render service type Docker, `render.yaml`; #16); Tesseract 5.3.0 from Debian bookworm is pinned there. The image is built locally with Docker Desktop (`docker compose up --build`) and in CI (`.github/workflows/docker.yml`) |
| Render's free Postgres is re-created by hand every month | Every start runs `migrate`, then gunicorn with `seed` in the background (admin, lists, fixture vendors), each step idempotent, so a new empty database fills in within minutes of the deploy (#16). `LOGGING` sends warnings and errors, request tracebacks included, to the console for Render's log |
| One free web service, 512 MB | gunicorn runs **one worker with 4 threads**: the daily lock and inbox throttles live in the process's LocMem cache, so they must stay in one process (#16) |
| 512 MB RAM on the free tier | OCR downscales pages to 2000 px, reads at most 3 pages, one thread, 20 s a file |
| A Google OAuth app in "Testing" mode has refresh tokens that expire after 7 days | Publish the OAuth app to "In production" |

### Architecture

One Django app on Render, in four parts:

- **Web UI + forms**: the vendor form, the vendor status page and the team UI (tracker, review queue, analytics, audit trail, Team), with Django admin as the raw data view.
- **Rules engine**: stages 0–5, then the status decision.
- **Gmail service**: sends email, reads the inbox and fetches attachments.
- **Daily job**: reference list refreshes, reminders, final warnings, auto-close and expiry renewals.

External services: the **Gmail API**, **Postgres** (vendors, versioned submissions, check results, decisions, the audit log, document hashes and the reference lists) and the list sources the daily job reads (US Treasury for OFAC, Razorpay's IFSC releases on GitHub for the RBI list).

## Non-negotiable invariants

1. **Every outcome traces to a named check.** Each check has a code and returns `pass`, `na` (not applicable), `warn`, `fix`, `review` or `reject`, with a reason. There is no LLM and no unnamed heuristic.
2. **Submissions are versioned, never edited.** Each submission is stored as a new version. That includes the initial one, a correction, a full resubmission and a renewed document. Each version records its kind and the fields that changed.
3. **The whole pipeline runs every time.** All six stages run on the complete merged submission, and the risk checks run against the database as it is now. Never validate only the changed fields.
4. **Corrections unlock only the flagged fields.** To change anything else, the vendor sends a resubmission request saying what and why. It is auto-granted and logged, and opens the full form. **Any change to bank details, PAN or GSTIN goes to review.**
5. **Disclosure:** fix items are explained to the vendor, with the reason and a correction link. **Review and reject reasons stay internal**, and rejection emails give one fixed generic reason (plus a status link that shows no detail), so a fraudster never learns which check caught them. Keep the `vendor message` and the `internal note` separate on every check result.
6. **Everything is audited.** Every action by the system, a reviewer or a vendor writes an `AuditEvent` with before and after values. **Always use the helper `onboarding.audit.record()`**. Never call `AuditEvent.objects.create()` directly. Any new view, service, job or admin that changes data must call `record()` inside the same transaction as the change, and every new admin that edits records must extend `AuditedAdmin`.
7. **Vendors have no accounts.** They get signed, expiring links, stored hashed and scoped to a purpose (`form`, `correction` or `status`) and to the vendor's own record. An expired link shows a page where the vendor can request a new one, which is sent **only to the invited address**. The invited email cannot be edited.
8. **Team members use Django logins** with an `admin` or `reviewer` role. Every team view is limited to what the role may see.
9. **Documents arrive as email attachments**, and their type comes from a type word anywhere in the file name, or the vendor picks it on the status page (changed from design.pdf's "file name prefix" at the user's request): `PAN`, `GST`, `BANK`, `MSME` or `INSURANCE` (India), or `TRC` (tax residency certificate, generic pack). Store the Gmail message and attachment IDs (plus a file hash), not the files. Once the onboarding is finalised (approved or rejected), download each file once to verify its hash and stamp it archived. **The archive keeps hashes only, never file bytes** (decided in issue 2.7), plus a stored **archive summary** of what each file proves and says (`ArchiveEntry`, 11.6): the record pack (a zip of `manifest.json` with every version, check, decision, the archive summary, email and audit event, plus the files) is built on demand, fetching each file from Gmail again and checking it against its SHA-256. **Every attachment is read at intake** (epic #84): only the identifiers, fields and metadata read are stored (`DocumentReading`), never the image or the full text; a read mismatch goes to review, never reject.
10. **Duplicates reject without review.** A bank account, PAN or GSTIN that belongs to another vendor is a duplicate. Compare only against approved or in-progress vendors.
11. **Identifiers are entered in English letters**, as bank and tax records are, and the legal name, trade name and account holder in **A–Z only** (enforced by the form, #89). The form explains this in the vendor's language. The rules are language-neutral, and **the team UI is always English**.
12. **All email goes through one Gmail service**, and every message in or out is logged in `EmailLog`. The service must be replaceable by a fake inbox and outbox for tests.
13. **Time is injectable.** The daily job reads the time from a controllable clock, so reminders, auto-close and renewals can be tested by moving the clock.
14. **The vendor status page has no polling and no WebSockets.** The vendor clicks Refresh to see each stage's result.

## Rules engine

Every submission, whether the first or the fifth, runs through all six stages on the **complete** submission.

| Stage | Check | If it fails |
|---|---|---|
| **0 · Intake** | Email matched to the onboarding by reference (`VND-0042`) and sender | Unknown sender → **review** (documents held, confirmation sent to the invited address) |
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
| | Expires within 30 days | **pass**, renewal reminder scheduled |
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
| | Bank, PAN or GSTIN changed from the previous version | **review** |
| | More than 3 resubmissions | **review** |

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
| `Submission` | Vendor, version number, kind (initial / correction / full resubmission), all field values, each field's source (pre-filled from a document, edited after pre-fill, typed), changed fields |
| `CheckResult` | Submission, stage, check code, outcome (pass / n/a / warn / fix / review / reject), vendor message, internal note, evidence, inputs read (fields, documents and how each was read, list versions, database), flagged fields, duration (µs) |
| `Decision` | Submission, status, decided by (system or reviewer), notes, override flag |
| `RunRecord` | One per verification run (#95), written with its results: trigger, actor, source (the emails that brought its documents, the staged corrections it took, the sender hold it answers), rules version, the status rule that applied, the checks that set it, coverage {stage: {outcome: count}} |
| `DocumentReading` | One per document, written at intake: read / not read + reason, source (text layer / OCR), engine version, pages, PDF metadata, identifiers and fields read, type read, the file name's type when re-typed; never the image or the text |
| `Document` | Type, Gmail message + attachment IDs, file hash, size and format (from its bytes), held flag, version it fed into, archived (hash verified) at, last verified in Gmail / missing since; never the file |
| `ArchiveEntry` | The archive summary of one document for one run (append-only): file details, what the vendor declared it proves, how it was read, each field read vs declared, checks across documents and other vendors |
| `EmailLog` | Direction, kind, Gmail message / thread ID, sender, time, delivery status or error |
| `AccessToken` | Vendor, purpose (form / correction / status), hashed token, expiry, used at |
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

## UI/UX: follow `docs/Zamp_Design_Study.pdf`

Every screen should feel native to zamp.ai. This section is the full UI spec, taken from the study; page numbers refer to the PDF.

### The six rules (p.02)

1. **Monochrome first, colour as a signal.** Ink on white, with greys doing the hierarchy. Saturated colour appears only to point at something.
2. **Geist, tight and medium.** Every heading is Geist at weight 500, tracked −3% to −3.5%. Labels, axes, buttons and footers are Geist Mono, uppercase and slightly tracked.
3. **Pills and soft cards.** Buttons and chips are full pills (999px). Containers are 16px cards with a 0.8px border at 10% black. Never use drop shadows.
4. **Hairlines as structure.** Lists, accordions and footer links are separated by thin rules, not boxes. Leave plenty of white space between sections.
5. **Scroll is the storyteller** on the marketing site. In product UI, keep only the calm parts (see [Motion](#motion)).
6. **Prove it with numbers.** Copy is short and declarative, and claims are numbers.
   - **In this app, numbers must be real data** (KPIs, counts, stage counters, expiry dates). **No taglines, mission lines or filler stats** about what the product does ("6 stages · 5 outcomes · 100% audited", "Team · 2 roles"), in the header, footer, page labels or anywhere else. Chrome shows marks, links and facts only.

### Colour tokens (p.04)

| Token | Value | Use |
|---|---|---|
| Ink | `#171717` | H1, nav |
| Graphite | `#2D2D2D` | H2–H4 |
| Body | `#3A3A3A` | Body text |
| Mid grey | `#858585` | Secondary text |
| Muted | `#B8B8B8` | Inactive rows (how inactive content recedes) |
| Neutral 50 | `#F5F5F5` / `#F2F2F2` | Chips |
| Cream | `#F3F2EF` | Warm surface |
| Zamp blue | `#005EFF` | Accent |
| Indigo | ≈`#155DFC` | Accent card |
| Sky | `#0190FF` | Active chip |
| Signal red | `#EF4A4A` | Alert accent |
| Pink | `#FF98D9` | Accent card |
| Olive | `#5C6A4A` | Accent card, approved |

- **Tints and alpha:**
  - Red tint chip: background `rgba(239,74,74,.10)`, text `#A32D2D`.
  - Pale blue panel: `#EDF2FF`.
  - Nav links: `rgba(0,0,0,.7)`.
  - Secondary graphite: 62%, 72% or 82% alpha.
  - Card border: `rgba(0,0,0,.10)` at 0.8px.
  - Browser theme colour: `#F4F4F4`.
- **Gradient atmosphere:** a soft sky-to-coral wash. Use it only as a backdrop, and never behind body text without a white card.
- **Accents are used only to point at something, with at most one per component.**
- **In this app (#98)**, colour carries meaning wherever a state is shown: olive passed / approved, Zamp blue the vendor's turn (a fix), red a person's turn (review), ink rejected, with toned KPI cells and status-coloured bars (see **UI building blocks**).

### Typography (p.05)

| Role | Size / line height | Weight | Tracking |
|---|---|---|---|
| Display H1 | clamp, ~180px on the marketing site | 500 | −3.5% |
| Section H2 | 40/39px | 500 | −1.4px |
| Section H2 (alt) | 32/33px | 500 | −0.96px |
| Step H4 | 38/40px | 500 | −1.14px |
| Card H3 | 22/26px | 500 | −0.22px |
| Industry label | 20/23px | 400 | −1px |
| Body | 16/24px | 400 | normal |
| Nav link | 15px | 500 | −0.3px |
| Chip (small) | 13px | 400 | normal |
| Button | Mono 15px | 500 | −2% |
| Mono label | Mono ~16px | 400 | +0.06em, uppercase |

The fonts are **Geist** and **Geist Mono**: variable (100–900) and free; the `geist` npm package ships them. **Headings are never bold, and 500 is the ceiling.**

### Components (p.06)

- **Nav bar:** fixed, white, no border. The mark is on the left, text links are centred, and one black pill sits on the right.
- **Buttons:** the primary button is a black pill in Geist Mono 15/500, with 24px side padding and a 40px height. The secondary is an underlined text link with a trailing arrow (→).
- **Chips:** pills. Inactive chips are grey on grey, and the active one fills with colour. Alerts use the red tint chip.
- **Lists and tables:** rows are separated by hairlines. Inactive rows recede to `#B8B8B8`.
- **Step accordion:** a sticky title on the left, large step names in the middle (inactive ones muted), and an artwork card on the right that swaps per step.
- **Bento cards:** either a white card (16px radius, hairline border) or a solid accent fill (pink, olive or indigo), with one accent per card.

### Layout and spacing (p.07)

- Desktop reference width is 1440px. The side inset is `calc(18px + clamp(20px, (100vw - 36px) * .0375, 52px) + 9px)`, about 79px at 1440. Content is about 1280px wide.
- Two-column splits are **25/75** (sticky label | content) or **50/50** (art | copy).
- Leave big vertical space between sections.
- **Radius scale:** 999px (pills), 16px (cards), 12px, 10px (base `--radius`), 8px, 5px.
- **Padding:** cards 24–32px; chips 5×11px (small) or 8×12px (large).
- **No shadows on UI.** Depth comes from imagery and colour fields.

### Imagery (p.07)

- Blurred warm or cool colour fields (oxblood, lilac, moss) with white dot-matrix or line overlays. Product UI can float on this art as a white card.
- Icons are isometric line drawings with a black 1.5px stroke and no fill.
- Never use stock 3D renders.

### Motion

The product UI (all of this app) keeps only the calm parts: **150–250ms fades, no scroll-jacking**. Honour `prefers-reduced-motion` and show the final state. The one exception is the footer cat easter egg, which slides in (250ms) and just appears under reduced motion. The marketing patterns (typed headlines, pinned scroll scenes, scroll-driven tickers) are not for product screens.

### Voice (p.08)

- Use short, declarative sentences. **Reasons are plain sentences**, for example "Bank account changed on resubmission".
- Outcomes are written as verb + who + before → after.
- Call agents "digital employees", never "bot".
- Trust is concrete: audit trails and named checks, not adjectives.

### Product surface: the reviewer view (p.11)

Use this as the reference layout for the team dashboard.

- **Nav:** Tracker · Review queue · Analytics · Audit trail, with a black **Invite vendor** pill on the right.
- **KPI strip:** In pipeline · Auto-approved (%) · Needs judgement (in red ink) · Median time to decision. The labels are in Geist Mono caps.
- **Table columns:** Vendor · Stage (mono, e.g. `6/6 RISK`, `3/6 FORMAT`) · Status pill · Reason (a sentence) · Last action.
- **Use mono for machine facts** (stage counters, timestamps, KPI labels). Vendor names and reasons stay in Geist.
- **Status pills, one accent each:**

| Status | Pill |
|---|---|
| Approved | Olive fill `#5C6A4A`, white text |
| Under review | Red tint: background `rgba(239,74,74,.10)`, text `#A32D2D` |
| Pending / action needed | Grey: Neutral 50 background, grey text |
| Rejected | Ink fill `#171717`, white text |

The study has no separate auto-closed pill; its mock-up shows an auto-closed vendor with the Rejected pill and the reason "Silent for 14 days; auto-closed".

### Drop-in tokens (p.08, verbatim)

```css
:root{ --font-sans:"Geist",system-ui,sans-serif; --font-mono:"Geist Mono",ui-monospace,monospace;
  --ink:#171717; --graphite:#2d2d2d; --muted:#b8b8b8; --mid:#858585; --surface:#fff; --n50:#f5f5f5; --cream:#f3f2ef;
  --line:rgba(0,0,0,.10); --zamp-blue:#005eff; --signal-red:#ef4a4a; --red-ink:#a32d2d; --pink:#ff98d9; --olive:#5c6a4a;
  --radius-pill:999px; --radius-card:16px; --radius:10px; --track-display:-0.035em; --track-mono:0.06em; }
h1,h2,h3,h4{font-family:var(--font-sans);font-weight:500;letter-spacing:var(--track-display);color:var(--graphite)}
.label{font-family:var(--font-mono);text-transform:uppercase;letter-spacing:var(--track-mono);color:rgb(45 45 45/.62)}
.btn{border-radius:var(--radius-pill);background:#000;color:#f5f5f5;font:500 15px/1 var(--font-mono);padding:0 24px;height:40px}
.card{border:.8px solid var(--line);border-radius:var(--radius-card);padding:24px 32px;background:#fff}
```

### Brief for coding agents (p.12, verbatim)

```
You are building UI that must feel native to zamp.ai.
TYPE   Geist (sans) + Geist Mono. Headings weight 500, letter-spacing -0.03 to -0.035em, colour #2D2D2D (H1 #171717).
       Body 16/24 #3a3a3a. Metadata, axes, buttons, footers: Geist Mono, uppercase, +0.06em, rgb(45 45 45 / .62).
COLOUR White page. Neutrals do hierarchy: #171717, #2D2D2D, #858585, #B8B8B8, #F5F5F5, cream #F3F2EF.
       Accents ONLY to point at something: #005EFF blue, #EF4A4A red (tint rgba(239,74,74,.1) + text #A32D2D),
       #FF98D9 pink, #5C6A4A olive, #155DFC indigo. Max one accent per component.
SHAPE  Pills (999px) for buttons and chips. Cards 16px radius, 0.8px border rgba(0,0,0,.1), no shadows.
       Lists and accordions separated by hairlines, not boxes.
LAYOUT 1440 reference, ~80px side inset, ~1280 content. Splits 25/75 (sticky label | content) or 50/50 (art | copy).
       Big vertical space between sections.
MOTION Marketing: pinned scroll scenes, typed headline with caret, rows that activate one at a time.
       Product UI: 150-250ms fades only. Honour prefers-reduced-motion.
IMAGES Blurred warm/cool colour fields with white dot-matrix or line overlays; isometric line icons (black stroke,
       no fill); greyscale people on pastel gradients. Never stock 3D renders.
COPY   Short, declarative. Outcomes as verb + who + before -> after. Call agents "digital employees".
       Trust = named certifications and audit trails.
CTA    Black pill, Geist Mono 15/500, text "Book Demo"; secondary = underlined link + arrow.
```

In this app, the primary CTA text names the action, as in the reviewer view ("Invite vendor"), not "Book Demo".

### Do / don't (p.08)

| Do | Don't |
|---|---|
| White pages, ink text, grey hierarchy | Bold (700) headings |
| One accent per view, used to point | Drop shadows, glassy UI chrome |
| Pills for actions and tags | Rainbow status colours everywhere |
| Mono caps for metadata | Icon-heavy feature grids |
| Hairline-separated lists | Square buttons |
| Metrics in every headline area | Vague claims without a number |

### Check before shipping any UI (p.12)

- [ ] Is any heading weight above 500? Remove it.
- [ ] Is there more than one accent colour in a card? Drop to one.
- [ ] Is there any `box-shadow`? Replace it with a hairline border.
- [ ] Does each data section state a real number? (Never invent a stat or tagline to fill space.)

### Brand assets

Zamp's logo, photos and customer marks belong to Zamp and its customers; the study shows them for reference only. **Don't copy them into the app.** Use the tokens and the idiom with this project's own name and mark.

## Testing

The design document marks the testing plan as proposed, to be finalised.

- **Unit tests** (pytest) for every check, with valid and invalid examples: PAN, GSTIN check digit, IFSC, IBAN and name normalisation.
- **Fixture vendors:** one clean vendor plus one per edge case 1–4, loadable with a single command (edge 5 has none; `tests/test_e2e.py` covers it, as design.pdf §12 says). Use fictional data with valid-format IDs.
- **End-to-end** tests run locally, with Gmail replaced by a fake inbox and outbox.
- **Time travel:** the daily job runs against a controllable clock to test reminders, auto-close and renewals.
- **Reference lists** in tests are fixed small versions (`tests/lists.py`, installed by `conftest` for every db test; the sample IFSCs are real branches in `samples.IFSC_BRANCHES`); list sources never touch the network. **The GST registry is not installed by default** (so ad-hoc GSTINs aren't asked to be fixed): `install_gst()` / `registry_entries()` in the tests that need it; the fixture vendors and the sample-pack test run with their rows from the committed CSV, and `tests/test_gst_registry.py` fails if the CSV drifts from `manage.py gst_registry`.
- **Live smoke test** on Render with real Gmail before submission (12.3, #53; **passed 3 December 2026**). The vendor's mail must come from an address other than `GMAIL_SENDER`: the inbox query has `-from:me`, so replies from the app's own mailbox are never read. Every vendor needs its own IDs, phone and address (e.g. `samples.india_ids(n)` with an n the fixture vendors don't use, 1–16), or stage 5 rejects them as duplicates of the seeded fixtures. The run:
  1. **Pre-flight**: `/health/` signed in (every check ok; Gmail connected, OCR reads, lists not overdue), the seeded fixture vendors on the tracker, and `/analytics/` telemetry.
  2. **Happy path**: invite a real second address, fill the form from the invite's link, reply to the email with `PAN_`, `GST_` and `BANK_` PDFs (`samples.document_files(values, names, tag=<VND ref>)`), Check inbox or Refresh. Every check passes and the documents read from the text layer. The approval email arrives, the three documents are archived (fetched from Gmail again, SHA-256 checked), and the record pack holds the same bytes.
  3. **Edge 1 + edge 4**: invite a `+alias` of that address with a PAN that isn't the one inside the GSTIN, and reply from the plain address. The files are held and the sender confirmation goes to the alias. Confirm on the status page: under review (`CROSS_PAN_GSTIN`, `DOC_CROSS_MATCH`, declared vs embedded PAN side by side) and the team alert sent. The reviewer rejects with a note, and the generic rejection email goes out. The alias also trips `RISK_SHARED_CONTACT` on both vendors (+tags ignored, #89): expected, so the happy-path vendor is approved by a reviewer with a note.
  4. **Daily job**: `gh workflow run daily-job.yml` ends `status: ok`, and a second run the same day sends nothing again.
- **Speed** (decided with the user): the suite runs in parallel by default (pytest-xdist, `-n auto --dist loadfile --reuse-db` in `pyproject.toml`; about 25–50 s, down from 8½ min on one process). Each worker keeps its own `test_vendor_onboarding_gwN` database between runs, and new migrations still apply. Tests hash passwords with MD5 (`conftest._fast_password_hasher`). Tests on the 11 fixture vendors share **one load per module**: `fixture_vendor_rows` (module scope) holds a transaction open, each test's `db` savepoint sits inside it, and `fixture_vendors_loaded` / `fixture_vendors_by_key` re-read the vendors for each test. `pytest_collection_modifyitems` runs those tests last in their module, so the module's other tests still see an empty database. A new test on the fixture vendors requests one of those two fixtures; it never calls `fixture_vendors.load()` itself.
- **What to run when** (decided with the user):
  - **While working** on an issue or an epic, run `uv run pytest --testmon`: pytest-testmon re-runs only the tests whose Python code changed. It doesn't follow templates, CSS, JS, `.po`/`.mo` or migrations, so for a change there also name the related test files (e.g. `tests/test_ui.py`, `tests/test_i18n.py`, the page's tests). `--lf` re-runs the last failures. A commit inside an epic needs these to pass, not the full suite.
  - Run the **full suite** (`uv run pytest`) once **before a push**, or before telling the user the work is ready to push, and report its result.
  - Never run two test sessions at once: they share the test database names and both fail at setup.

## Demo

The design document also marks the demo plan as proposed, to be finalised. It runs under 5 minutes, narrated, with no slides:

1. Log in and invite a vendor (~30 s).
2. Fill in the form and send the documents on the happy path (~1 min).
3. Step through each stage on the dashboard, ending in Approved, with the email and archive.
4. Show the bank-swap edge case (~1.5 min), then the manual review with its side-by-side diff.
5. Show the dashboard's analytics and audit trail (~1 min).

Open the site 2 minutes before recording, because Render's free tier takes about a minute to wake.

## Commands

Run everything through uv. Local setup: copy `.env.example` to `.env`, fill it in, then run `createdb vendor_onboarding`.

- Install dependencies: `uv sync`
- Run the dev server: `uv run python manage.py runserver`
- Seed an empty database (the Docker start does it after `migrate`; idempotent): `uv run python manage.py seed` (set `ADMIN_EMAIL` and `ADMIN_PASSWORD` for the admin step, and optionally `REVIEWER_EMAIL` and `REVIEWER_PASSWORD` for a reviewer)
- Docker (#16; install once with `winget install -e --id Docker.DockerDesktop`, WSL2 backend, then start Docker Desktop): `docker compose up --build` runs the Render image on http://localhost:10000 with its own Postgres (the admin from `.env`'s `ADMIN_EMAIL` / `ADMIN_PASSWORD`); `docker compose down -v` drops its database, so the next start seeds it again
- Make migrations: `uv run python manage.py makemigrations`
- Apply migrations: `uv run python manage.py migrate`
- Create the first (break-glass) admin: `uv run python manage.py createsuperuser` (asks for email + password). Add everyone else from the Team page (`/team/`).
- Translations (needs GNU gettext: `winget install mlocati.GetText` on Windows): `uv run python manage.py makemessages -l hi -l ta -l de --ignore=.venv --ignore=tests --no-obsolete`, translate the new entries, then `uv run python manage.py compilemessages --ignore=.venv`. Commit the `.po` and `.mo` files.
- Install Tesseract for OCR locally (11.3): `winget install UB-Mannheim.TesseractOCR` (Windows; needs an admin prompt; or run its installer with `/S /D=%LOCALAPPDATA%\Programs\Tesseract-OCR`), `apt install tesseract-ocr` elsewhere. Without it, OCR tests skip and scans/photos are "not read".
- Run the tests: `uv run pytest` (the full suite, in parallel: each pytest-xdist worker creates a `test_vendor_onboarding_gwN` database once and keeps it, so the DB user needs `CREATEDB`). Add `--create-db` once after editing a migration in place or switching branches. `-n0` runs in one process (quicker for a single test). `uv run pytest --testmon` runs only the tests affected by your edits (see **Testing**).
- Authorise Gmail (a person runs this once, locally; it opens a browser): `uv run python manage.py gmail_authorize` (the OAuth client is a **Web application** with the redirect URI `http://localhost:8080/`, the command's default port; writes `GMAIL_REFRESH_TOKEN` to `.env`; add `--print` to copy it to Render)
- Check Gmail live: `uv run python manage.py gmail_check [--send-to ADDRESS] [--fetch]`
- Read the inbox now (matches replies, stores documents, runs the pipeline once the expected changes are in): `uv run python manage.py process_inbox [--reference VND-0042]`
- Load the fixture vendors: `uv run python manage.py load_fixtures [KEY ...]` (11 vendors: a clean one per pack, one per edge case, edge 4 declined, a duplicate bank account (`dup_bank`, rejected; load it with `clean`) and `expiring` (approved, insurance expiring in 20 days: run `daily_job` for the renewal notice), run through the real pipeline with fake Gmail, so no email leaves the machine; their documents are fictional PDFs with a real text layer printing the vendor's details, from `samples.document_files()`; prints each status-page link). Existing ones are kept, because records are append-only; for a clean slate run `uv run python manage.py flush` first. Edge 3 runs the whole Flow 3 path: pending for the GST certificate, a full resubmission that swaps the bank account (kept until the certificate comes), then the certificate and the new account's bank letter by email, and one run ends under review.
- Translate country names (after upgrading django-countries or Babel): `uv run python manage.py country_names` (rewrites `onboarding/countries.py`, runs `makemessages`, fills hi/ta/de from CLDR, compiles; commit `onboarding/countries.py` and `locale/`).
- Reset the demo data: `uv run python manage.py reset_demo` (asks you to type the database name; `--yes` skips it). `onboarding.demo_reset.run()` TRUNCATEs every onboarding table except the reference lists (vendors, submissions, checks, decisions, runs, emails, documents, readings, archive, links, holds, renewals, the audit trail; numbering restarts at VND-0001), keeps team members, records `demo.reset` and loads the 11 fixture vendors (fake Gmail). For Render, point `DATABASE_URL` at its External Database URL for that one command (`DATABASE_URL='<external url>' uv run python manage.py reset_demo`); a restart never empties the database. A full wipe (team and lists too) is still `flush`, then restart Render so its own seed runs with its env.
- Refresh the reference lists in the database (OFAC SDN, RBI IFSC; each imported only if its source changed; the daily job does this too): `uv run python manage.py refresh_lists [ofac|ifsc ...]`. On a fresh database run `refresh_lists --seed` (imports only missing lists; OFAC falls back to the repo file). Run it before the demo.
- Write the simulated GST registry (after changing the fixture vendors, the sample data or `gst_registry.DEMO`; bump `COMPILED`, commit the CSV): `uv run python manage.py gst_registry`. It prints the demo GSTINs (Cancelled, Suspended, and one Active for a name mismatch). The daily job and the seed import it once its SHA-256 changes.
- Refresh the repo's OFAC fallback file (commit it): `uv run python manage.py update_sanctions`. India's MHA banned organisations list is not screened (decided with the user in #88: no machine-readable source).
- Run the daily job: `uv run python manage.py daily_job [--at 2026-12-20T09:00]` (`--at` runs it as of that time, for local checks and the demo; never on the live site). On Render, `.github/workflows/daily-job.yml` calls `POST /jobs/daily/` daily with `Authorization: Bearer $DAILY_JOB_TOKEN` (repo secrets `DAILY_JOB_URL`, `DAILY_JOB_TOKEN`; the same token in Render's env).

## Open items

These are undecided. **Ask the user before settling any of them**, then record the answer here.

| Item | Status |
|---|---|
| Testing and demo workflows | Proposed above; to finalise |
| Languages to support | **Decided (6.1):** English, Hindi, Tamil and German (`settings.LANGUAGES`). |
| Where finalised documents live | **Decided (2.7): hashes only.** No file bytes are stored anywhere (Render's free tier has no persistent disk). `archive.finalise()` re-downloads each file at finalisation to verify its SHA-256 and stamps `Document.archived_at`; `archive.record_pack()` builds the zip on demand at `/vendors/<ref>/record-pack.zip`, fetching files from Gmail and listing any it can't retrieve. |
| Reminder timings | **Decided (5.3, 7.2):** one reminder after **5 days** of silence (`REMINDER_AFTER`; the vendor's links expire then, so it brings fresh ones), a **final warning on day 12** (`FINAL_WARNING_BEFORE` = 2 days before the close), **auto-close after 14 days** (`AUTO_CLOSE_AFTER`). |
| Daily job trigger on the free tier | **Decided (5.2): GitHub Actions cron** (`.github/workflows/daily-job.yml`, 09:00 IST, retries while Render wakes) POSTs to `/jobs/daily/` with a bearer token (`DAILY_JOB_TOKEN`; empty turns the endpoint off). |

## Secrets and git

- `.env` is gitignored. Never commit or print its contents, including OAuth client secrets, refresh tokens, `SECRET_KEY` and database URLs.
- Never commit archived vendor documents or real vendor data.
- Commit only when the user asks.
