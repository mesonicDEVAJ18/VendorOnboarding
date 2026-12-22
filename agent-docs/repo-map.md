# Repo map

Moved from [AGENTS.md](../AGENTS.md), which is the entry point. If this file and the PDFs disagree, the PDFs win.


```
AGENTS.md                    This file
README.md                    Project summary
PRIVACY.md                   Privacy policy (public; linked from the README)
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
.github/workflows/daily-job.yml  GitHub Actions schedule (09:00 IST, backup 15:00 IST; same-day re-runs send nothing):
                             wakes the site with GET /healthz/ (retried for ~10 min), then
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
