# Platform and architecture

Moved from [AGENTS.md](../AGENTS.md), which is the entry point. If this file and the PDFs disagree, the PDFs win.

## Platform limits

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
