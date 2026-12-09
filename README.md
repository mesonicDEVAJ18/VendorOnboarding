# Vendor Onboarding

Automated vendor onboarding, from invite to approval. A vendor's details and documents go through a rule-based pipeline; every onboarding ends with a clear status and the checks behind it, vendors are told exactly what to fix, and every step is in an audit trail.

**Live:** [vendor-onboarding-5hro.onrender.com](https://vendor-onboarding-5hro.onrender.com) (Render's free tier: if it has been idle, the first load shows Render's "waking up" screen for about a minute)

**Pitch:** [`docs/pitch.pdf`](docs/pitch.pdf) · **In two pages:** [`docs/highlights.pdf`](docs/highlights.pdf) · **In full:** [`docs/design.pdf`](docs/design.pdf) · **Demo video:** [`docs/video.mp4`](docs/video.mp4)

## Domain

FinTech and business operations: vendor (supplier) onboarding, KYC and payment-fraud prevention for finance and accounts-payable teams.

Who it helps:

- **Small suppliers and MSMEs:** no portal or account to learn. They reply to an email and confirm a pre-filled form in English, Hindi, Tamil or German. If something is wrong, they get a plain list of exactly what to fix.
- **Finance teams:** chasing, retyping and checking by hand are automated. Duplicate PANs, GSTINs and bank accounts, swapped bank details and sanctioned names are caught before money moves.
- **Auditors:** every decision traces to named checks, with an append-only audit trail.

## Try it (for judges)

1. Open [vendor-onboarding-5hro.onrender.com](https://vendor-onboarding-5hro.onrender.com) and wait for it to wake up.
2. Log in with a test account:

| Role | Email | Password |
|---|---|---|
| Admin | `demo-admin@example.com` | `demo-mcbkfoqodbhn` |
| Reviewer | `demo-reviewer@example.com` | `demo-yotkobjhb4pm` |

The admin invites vendors and manages the team; the reviewer decides flagged onboardings. The same logins are on the home page.

3. On the home page, download the sample data: fictional vendors with real-text PDFs, plus a `README.txt` that lists the values to type.
4. Follow the five steps on the home page:
   - Invite a vendor at an email address you can send from, reply with the `happy/` PDFs, and fill the form. It ends **Approved**.
   - Then invite a second address with `edge1_pan_mismatch/`. It goes to **Under review**, and the reviewer decides with a note.

Invites send real email through the Gmail API. Signed-in users can see every stage, run and check from the tracker, analytics, review queue and health check.

## What it does

- Invites vendors by email with signed, expiring links to a form and a live status page (English, Hindi, Tamil, German)
- Reads documents from email attachments through the Gmail API, including OCR for scans
- Runs every submission through 6 stages (intake, completeness, format, cross-field, documents, risk) and decides approved, action needed, under review or rejected
- Emails fix lists with a correction link; sends duplicates, bank swaps, unknown senders and sanctions hits to a reviewer, with the evidence side by side
- Follows up daily: reminders, auto-close after 14 silent days, renewals before documents expire
- Team UI: tracker, step-through of each run, review queue, analytics, audit trail, check catalogue

No LLM anywhere: every decision traces to a named check.

## Docs

| Read | For |
|---|---|
| [`docs/highlights.pdf`](docs/highlights.pdf) | Two pages: the best parts, the verification run, health monitoring and the numbers |
| [`docs/design.pdf`](docs/design.pdf) | The system: decisions, workflows, rules, edge cases, data model, testing and demo |
| [`docs/Zamp_Design_Study.pdf`](docs/Zamp_Design_Study.pdf) | Every screen, colour, font and component |
| [`AGENTS.md`](AGENTS.md) | What's built, where it lives, and every command |
| [`PRIVACY.md`](PRIVACY.md) | What data the app keeps, why, and how to have it deleted |

## Run locally

Needs [uv](https://docs.astral.sh/uv/) and Postgres.

```sh
cp .env.example .env                         # fill in SECRET_KEY, DATABASE_URL, Gmail
createdb vendor_onboarding
uv sync
uv run python manage.py migrate
uv run python manage.py seed                 # admin from ADMIN_EMAIL/ADMIN_PASSWORD, reference lists, demo vendors
uv run python manage.py runserver            # team UI at /login/
```

Or run the production image with its own database (needs Docker):

```sh
docker compose up --build                    # http://localhost:10000/login/
docker compose down -v                       # drop its database; the next start seeds it again
```

## Tests

The suite has 756 test functions across 66 files in [`tests/`](tests). It runs in parallel in about 25–50 seconds.

```sh
uv run pytest                    # full suite (needs Postgres; the DB user needs CREATEDB)
uv run pytest -n0 tests/test_e2e.py   # one file, in one process
uv run pytest --create-db        # once, after editing a migration or switching branches
```

Nothing touches the network: Gmail is replaced by a fake inbox and outbox, and the reference lists are small fixed versions. OCR tests skip if Tesseract isn't installed.

What's covered:

- **Unit tests for every check**, with valid and invalid examples: PAN, GSTIN check digit, IFSC on the RBI list, IBAN mod-97, SWIFT/ABA, phone numbers and name normalisation (`test_validators.py`, `test_checks.py`, `test_document_checks.py`).
- **Attacks and evasions:** sanctions near matches, contact tricks such as Gmail dots and `+tags`, holder-name abbreviations, duplicate IDs and bank swaps (`test_evasions.py`, `test_risk.py`, `test_sanctions.py`).
- **End to end over HTTP:** the happy path plus edge cases 1–5, with real-text PDFs, the fake Gmail and the review page (`test_e2e.py`, `test_flow3.py`–`test_flow6.py`).
- **Time travel:** reminders, auto-close after 14 silent days, and renewals before documents expire, all run on a controllable clock (`test_followup.py`, `test_renewals.py`, `test_daily_job.py`).
- **Roles, links and languages:** team roles, signed expiring vendor links, and Hindi, Tamil and German text (`test_roles.py`, `test_vendor_links.py`, `test_i18n.py`, `test_multilingual.py`).

**Live test with real email:** on 3 December 2026 the full run passed on the deployed app with real Gmail. It covered the happy path (invite, PDF reply, form, approval email, archived documents), edge cases 1 and 4 (PAN mismatch from an unknown sender, then held, reviewed and rejected), and the daily job. The steps are in [`agent-docs/commands.md`](agent-docs/commands.md).

## Deploy

Render's free tier, as a Docker image ([`Dockerfile`](Dockerfile), [`render.yaml`](render.yaml)). Every start migrates and seeds whatever the database lacks, so a new database comes up ready. A GitHub Actions schedule ([`daily-job.yml`](.github/workflows/daily-job.yml)) triggers the daily job. Steps and env vars: [`AGENTS.md`](AGENTS.md#commands).

## Team

A team of one:

| Member | GitHub | LinkedIn |
|---|---|---|
| Devaj Rathore | [mesonicDEVAJ18](https://github.com/mesonicDEVAJ18) | [linkedin.com/in/devajrathore](https://www.linkedin.com/in/devajrathore) |

## AI tools used

- **In the product: none.** Every decision is made by deterministic, named rules, with no LLM and no ML model, so any decision can be replayed and explained. The "reading" of scanned documents is classic OCR ([Tesseract](https://github.com/tesseract-ocr/tesseract)), not AI.
- **While building:** [Claude Code](https://www.anthropic.com/claude-code) (Anthropic) as the AI coding assistant. [`AGENTS.md`](AGENTS.md) and [`agent-docs/`](agent-docs) are the project guidance it worked from.

## Libraries and APIs

Django 5.2, PostgreSQL, the Gmail API (google-api-python-client), pypdf and pypdfium2, Tesseract OCR, rapidfuzz (sanctions near matches), phonenumbers, django-countries, Pillow, gunicorn and whitenoise. It's hosted on Render (Docker), with a GitHub Actions schedule for the daily job. The full list is in [`pyproject.toml`](pyproject.toml).

## Declaration

This project was started before the hackathon, as my own submission to the Zamp take-home case study (PS-2, Operations), a hiring assignment: see [`Zamp Case Study.md`](Zamp%20Case%20Study.md). It has not been entered in any other competition. All the code is my own work, written with the AI assistant listed above.

## Credits

<h3>Built by Devaj Rathore 👾</h3>

Built on open data and software:
- [OFAC SDN list](https://sanctionslist.ofac.treas.gov/) (US Treasury) for sanctions screening
- [Razorpay IFSC](https://github.com/razorpay/ifsc) releases for the RBI bank branch list
- [Tesseract](https://github.com/tesseract-ocr/tesseract) for OCR, [pypdf](https://github.com/py-pdf/pypdf) for PDF text
- [Unicode CLDR](https://cldr.unicode.org/) for country names in Hindi, Tamil and German
- [Geist](https://vercel.com/font) fonts (SIL Open Font License)

The UI follows the idiom of [zamp.ai](https://zamp.ai) for the case study; Zamp's name, logo and marks belong to Zamp.

## License

[Apache License 2.0](LICENSE), chosen so that credit is a condition of use, not a courtesy.

You may use, change and share this code, commercially or not, as long as every copy and every derivative:

- keeps the copyright notice: Copyright 2026 Devaj Rathore
- carries the [`NOTICE`](NOTICE) file, which credits Devaj Rathore with links to [GitHub](https://github.com/mesonicDEVAJ18) and [LinkedIn](https://www.linkedin.com/in/devajrathore)
- marks the files that were changed
- includes a copy of the [license](LICENSE)

Redistributing without the credit isn't covered by the license, so it infringes the copyright. Unlike MIT, which asks only that the notice stay in the source, Apache 2.0 requires the NOTICE to travel with every redistribution.

Third-party material keeps its own terms: the Geist fonts are under the SIL Open Font License ([`static/fonts/OFL.txt`](static/fonts/OFL.txt)), and the OFAC, RBI IFSC and Unicode CLDR data under their publishers' terms. Zamp's name, logo and marks belong to Zamp; this project was built for Zamp's take-home case study and is not affiliated with or endorsed by Zamp.
