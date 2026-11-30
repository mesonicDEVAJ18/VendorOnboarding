from types import SimpleNamespace

from django.contrib.admin.views.decorators import staff_member_required
from django.db import connection
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET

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


# --- Style guide (staff only) ----------------------------------------------------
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
    ("Cream", "--cream", "#F3F2EF"), ("Zamp blue", "--zamp-blue", "#005EFF"), ("Indigo", "--indigo", "#155DFC"),
    ("Sky", "--sky", "#0190FF"), ("Signal red", "--signal-red", "#EF4A4A"), ("Pink", "--pink", "#FF98D9"),
    ("Olive", "--olive", "#5C6A4A"),
]


def _sample_email():
    return render_email("ui/email_sample", {
        "vendor": SAMPLE_VENDOR,
        "fix_items": SAMPLE_FIX_ITEMS,
        "cta_url": "https://example.com/v/correction/sample",
        "cta_label": "Fix 3 fields",
    })


@staff_member_required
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


@staff_member_required
@require_GET
@xframe_options_sameorigin
def styleguide_email(request):
    """The sample email's HTML on its own, for the style guide's iframe."""
    return HttpResponse(_sample_email().html)
