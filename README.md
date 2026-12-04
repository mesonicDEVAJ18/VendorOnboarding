# Vendor Onboarding

Automated vendor onboarding, from invite to approval. A vendor's details and documents go through a rule-based pipeline; every onboarding ends with a clear status and the checks behind it, vendors are told exactly what to fix, and every step is in an audit trail.

Built for the Zamp take-home case study (PS-2, Operations): see [`Zamp Case Study.md`](Zamp%20Case%20Study.md).

**Live:** [vendor-onboarding-5hro.onrender.com](https://vendor-onboarding-5hro.onrender.com) (Render's free tier: allow about a minute for it to wake up)

**In two pages:** [`docs/highlights.pdf`](docs/highlights.pdf) · **In full:** [`docs/design.pdf`](docs/design.pdf)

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
uv run pytest
```

Or run the production image with its own database (needs Docker):

```sh
docker compose up --build                    # http://localhost:10000/login/
docker compose down -v                       # drop its database; the next start seeds it again
```

## Deploy

Render's free tier, as a Docker image ([`Dockerfile`](Dockerfile), [`render.yaml`](render.yaml)). Every start migrates and seeds whatever the database lacks, so a new database comes up ready. A GitHub Actions schedule ([`daily-job.yml`](.github/workflows/daily-job.yml)) triggers the daily job. Steps and env vars: [`AGENTS.md`](AGENTS.md#commands).

## Credits

<h3>Built by Devaj Rathore 👾</h3>

[GitHub ↗](https://github.com/mesonicDEVAJ18) &nbsp;·&nbsp; [LinkedIn ↗](https://www.linkedin.com/in/devajrathore)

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
