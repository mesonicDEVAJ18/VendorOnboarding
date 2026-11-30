"""Test-only route for @vendor_link until the real correction page exists (3.2).

The form (2.3) and status (2.8) pages are real; project routes come first."""

from django.http import HttpResponse
from django.urls import path

from config.urls import urlpatterns as project_urlpatterns
from onboarding.access import Purpose, vendor_link


def _page(purpose):
    @vendor_link(purpose)
    def view(request):
        return HttpResponse(f"{purpose}:{request.vendor.reference}:{request.access_token.pk}")

    return view


urlpatterns = [
    *project_urlpatterns,
    path("v/fix/<str:token>/", _page(Purpose.CORRECTION)),
]
