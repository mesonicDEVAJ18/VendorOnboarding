# Vendor Onboarding

Automated vendor onboarding, from submission to approval. A vendor's details and documents go through a rule-based pipeline, and every onboarding ends with a clear status and visible reasons. Vendors are told exactly what to fix, and every step is recorded in an audit trail.

Built for the Zamp take-home case study (PS-2, Operations).

## What it does

- **Invites vendors by email** with a secure, expiring link to an onboarding form
- **Collects documents as email attachments**, read through the Gmail API
- **Runs every submission through a 6-stage rules pipeline**: intake, completeness, format, cross-field, documents, risk
- **Decides a status** (approved, pending or rejected) and emails the vendor the result and anything they need to fix
- **Catches subtle fraud signals**: duplicate bank accounts or tax IDs, a PAN/GSTIN mismatch, bank details swapped on resubmission, and documents sent from an unknown address
- **Sends people only what needs judgement**: flagged cases go to a reviewer, with notes and an override
- **Follows up automatically**: reminders, auto-close for silent vendors, renewal emails before documents expire
- **Includes a team dashboard** with the onboarding tracker, analytics and telemetry

## Stack

- Django + Postgres, hosted on Render
- Gmail API for sending and receiving email
- Purely rule-based: every decision traces back to a named check

## Run locally

Requires [uv](https://docs.astral.sh/uv/) and a local Postgres.

```sh
cp .env.example .env          # fill in SECRET_KEY and DATABASE_URL
createdb vendor_onboarding
uv sync
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver   # admin at /admin/, health check at /healthz/
uv run pytest
```

## Docs

The full design (key decisions, workflows with diagrams, rules, edge cases, data model, and the testing and demo plan) is in [`docs/design.pdf`](docs/design.pdf).

## Status

🚧 Design complete; implementation in progress.

## Credits

Devaj Rathore 