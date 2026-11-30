"""A bare @vendor_link page, to test the decorator apart from any real vendor page.

The form (2.3), correction (3.2) and status (2.8) pages are real; project routes come first."""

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
    path("v/test/correction/<str:token>/", _page(Purpose.CORRECTION)),
]
