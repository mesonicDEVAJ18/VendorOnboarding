"""Test-only routes for @vendor_link until the real vendor pages exist (2.3, 2.8, 3.2)."""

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
    path("v/form/<str:token>/", _page(Purpose.FORM)),
    path("v/fix/<str:token>/", _page(Purpose.CORRECTION)),
    path("v/status/<str:token>/", _page(Purpose.STATUS)),
]
