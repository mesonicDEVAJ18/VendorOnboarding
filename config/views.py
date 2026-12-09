import hmac
from types import SimpleNamespace

from django.conf import settings
from django.db import connection
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from accounts.access import is_team_member, team_required
from onboarding.emails import render_email
from onboarding.models import Outcome, Vendor


@require_GET
def healthz(request):
    """Liveness check for Render: the app is up and the database answers."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        return JsonResponse({"status": "error", "database": "unreachable"}, status=503)
    return JsonResponse({"status": "ok"})


def _wants_json(request) -> bool:
    if request.GET.get("format") == "json":
        return True
    accept = request.headers.get("Accept", "")
    return "application/json" in accept and "text/html" not in accept


@require_GET
@never_cache
def health(request):
    """The full health check: every dependency (config/health.py). Anyone sees each state;
    team members also see what each check found. 503 when a critical check is down."""
    from . import health as checks

    team = is_team_member(request.user)
    report = checks.report(fresh=team and request.GET.get("fresh") == "1")
    status = 503 if report.state == checks.DOWN else 200
    if _wants_json(request):
        return JsonResponse(report.full() if team else report.public(), status=status)
    return render(request, "health.html", {"report": report, "team": team}, status=status)


@csrf_exempt
@require_POST
@never_cache
def daily_job(request):
    """The daily job's trigger for an outside cron (issue 5.2; a GitHub Actions schedule).

    Needs ``Authorization: Bearer <DAILY_JOB_TOKEN>``. Off (404) while the token isn't set.
    """
    from onboarding import daily

    expected = settings.DAILY_JOB_TOKEN
    if not expected:
        raise Http404
    sent = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(sent.encode(), expected.encode()):
        return JsonResponse({"status": "forbidden"}, status=403)
    result = daily.run()
    status = "skipped" if result.skipped else ("ok" if result.ok else "error")
    return JsonResponse({"status": status, **result.summary()}, status=500 if result.errors else 200)


# --- Style guide (team only) ----------------------------------------------------
# Renders every theme component with sample data, so issue 0.6 can be checked before
# any real screen exists and later issues have a reference. Sample data only: no queries.

SAMPLE_VENDOR = SimpleNamespace(reference="VND-0042", name="Acme Technologies Pvt Ltd")

SAMPLE_ROWS = [  # design study p.11
    {"vendor": "Acme Trading Co", "stage": "6/6 Risk", "status": Vendor.Status.UNDER_REVIEW,
     "reason": "Bank account changed on resubmission", "last": "2h ago"},
    {"vendor": "Northwind Foods", "stage": "3/6 Format", "status": Vendor.Status.ACTION_NEEDED,
     "reason": "IFSC code malformed; vendor emailed", "last": "Reminder 1 sent"},
    {"vendor": "Kestrel Logistics", "stage": "6/6 Done", "status": Vendor.Status.APPROVED,
     "reason": "All checks passed", "last": "Yesterday"},
    {"vendor": "Orbit Components", "stage": "5/6 Docs", "status": Vendor.Status.UNDER_REVIEW,
     "reason": "Documents sent from an unknown address", "last": "4h ago"},
    {"vendor": "Halcyon Print", "stage": "2/6 Complete", "status": Vendor.Status.AUTO_CLOSED,
     "reason": "Silent for 14 days; auto-closed", "last": "3d ago", "inactive": True},
]

SAMPLE_STAGES = [
    {"counter": "0/6 Intake", "name": "Intake", "outcome": Outcome.PASS,
     "reason": "Email matched to VND-0042 from the invited address; 3 documents identified."},
    {"counter": "1/6 Complete", "name": "Completeness", "outcome": Outcome.PASS,
     "reason": "All 14 required fields and 3 required documents present."},
    {"counter": "2/6 Format", "name": "Format", "outcome": Outcome.FIX,
     "reason": "IFSC code should be 11 characters, like HDFC0001234."},
    {"counter": "3/6 Cross", "name": "Cross-field", "outcome": Outcome.REVIEW,
     "reason": "PAN inside the GSTIN differs from the declared PAN."},
    {"counter": "4/6 Docs", "name": "Documents", "outcome": Outcome.WARN,
     "reason": "Insurance certificate expires in 21 days; renewal reminder scheduled."},
    {"counter": "5/6 Risk", "name": "Risk", "outcome": None, "reason": "Not run yet.", "inactive": True},
]

SAMPLE_FIX_ITEMS = [
    {"field": "IFSC", "reason": "IFSC code should be 11 characters, like HDFC0001234."},
    {"field": "GST certificate", "reason": "The GST certificate is missing. Reply with GST_certificate.pdf attached."},
    {"field": "Account number", "reason": "The two account number entries do not match."},
]

SWATCHES = [
    ("Ink", "--ink", "#171717"), ("Graphite", "--graphite", "#2D2D2D"), ("Body", "--body", "#3A3A3A"),
    ("Mid grey", "--mid", "#858585"), ("Muted", "--muted", "#B8B8B8"), ("Neutral 50", "--n50", "#F5F5F5"),
    ("Cream", "--cream", "#F3F2EF"), ("Accent blue", "--accent-blue", "#005EFF"), ("Indigo", "--indigo", "#155DFC"),
    ("Sky", "--sky", "#0190FF"), ("Signal red", "--signal-red", "#EF4A4A"), ("Pink", "--pink", "#FF98D9"),
    ("Olive", "--olive", "#5C6A4A"), ("Pale blue", "--blue-panel", "#EDF2FF"),
    ("Olive tint", "--olive-tint", "olive 12%"), ("Red tint", "--red-tint", "red 10%"),
]


def _sample_email():
    return render_email("ui/email_sample", {
        "vendor": SAMPLE_VENDOR,
        "fix_items": SAMPLE_FIX_ITEMS,
        "cta_url": "https://example.com/v/correction/sample",
        "cta_label": "Fix 3 fields",
    })


@team_required
@require_GET
def styleguide(request):
    return render(request, "ui/styleguide.html", {
        "statuses": Vendor.Status.choices,
        "outcomes": Outcome.choices,
        "rows": SAMPLE_ROWS,
        "stages": SAMPLE_STAGES,
        "swatches": SWATCHES,
        "vendor": SAMPLE_VENDOR,
        "email": _sample_email(),
    })


@team_required
@require_GET
@xframe_options_sameorigin
def styleguide_email(request):
    """The sample email's HTML on its own, for the style guide's iframe."""
    return HttpResponse(_sample_email().html)
